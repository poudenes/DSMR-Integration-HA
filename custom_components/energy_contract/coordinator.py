"""Coordinator: listens to the source meters and keeps the running totals."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_END_DATE,
    CONF_SOURCE_ELEC_LOW,
    CONF_SOURCE_ELEC_NORMAL,
    CONF_SOURCE_GAS,
    DOMAIN,
    MAX_DELTA_KWH,
    MAX_DELTA_M3,
    TARIFF_KEYS,
)
from .model import (
    METER_ELEC_LOW,
    METER_ELEC_NORMAL,
    METER_GAS,
    ContractState,
    DeltaResult,
    Prices,
    evaluate_delta,
    fixed_day,
    prices,
)

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
SAVE_DELAY = 30  # seconds

# Source option key -> meter key, and the plausibility limit per meter.
_SOURCE_TO_METER: dict[str, str] = {
    CONF_SOURCE_ELEC_NORMAL: METER_ELEC_NORMAL,
    CONF_SOURCE_ELEC_LOW: METER_ELEC_LOW,
    CONF_SOURCE_GAS: METER_GAS,
}
_MAX_DELTA: dict[str, float] = {
    METER_ELEC_NORMAL: MAX_DELTA_KWH,
    METER_ELEC_LOW: MAX_DELTA_KWH,
    METER_GAS: MAX_DELTA_M3,
}


def storage_key(entry_id: str) -> str:
    """Storage key for an entry (``.storage/energy_contract.<entry_id>``)."""
    return f"{DOMAIN}.{entry_id}"


class EnergyContractCoordinator:
    """Keeps the contract state for one config entry.

    Push-based (no polling): state changes of the source sensors book
    consumption, a 00:00 timer rolls the periods and books the fixed costs.
    All state lives in one Store so meter readings and totals never diverge.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        self.hass = hass
        self.entry = entry
        self.state = ContractState()
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, storage_key(entry.entry_id)
        )
        self._listeners: list[CALLBACK_TYPE] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        # entity_id -> meter key, built from the current options.
        self._entity_to_meter: dict[str, str] = {
            entry.options[source]: meter for source, meter in _SOURCE_TO_METER.items()
        }

    # -- Derived values -----------------------------------------------------

    @property
    def tariffs(self) -> dict[str, float]:
        """Current tariffs from the entry options."""
        return {key: float(self.entry.options[key]) for key in TARIFF_KEYS}

    @property
    def prices(self) -> Prices:
        """Current unit prices."""
        return prices(self.tariffs)

    def fixed_day(self, day: date | None = None) -> float:
        """Fixed costs for ``day`` (default: today)."""
        return fixed_day(self.tariffs, day or dt_util.now().date())

    @property
    def end_date(self) -> date | None:
        """Contract end date, if set."""
        end = self.entry.options.get(CONF_END_DATE)
        return date.fromisoformat(end) if end else None

    @property
    def days_remaining(self) -> int | None:
        """Days until the contract end date (negative once expired)."""
        if (end := self.end_date) is None:
            return None
        return (end - dt_util.now().date()).days

    # -- Lifecycle ----------------------------------------------------------

    async def async_start(self) -> None:
        """Load stored state, catch up on missed days and start listening."""
        if (stored := await self._store.async_load()) is not None:
            self.state = ContractState.from_dict(stored)

        self._ensure_today()

        # Book anything the meters counted while HA was down (delta vs. stored reading).
        for entity_id in self._entity_to_meter:
            self._process_state(entity_id, self.hass.states.get(entity_id))

        self._unsubs.append(
            async_track_state_change_event(
                self.hass, list(self._entity_to_meter), self._handle_state_change
            )
        )
        # Local time; fires at 00:00:00.
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._handle_midnight, hour=0, minute=0, second=0
            )
        )
        self._save()

    async def async_stop(self) -> None:
        """Stop listening and write the state immediately."""
        while self._unsubs:
            self._unsubs.pop()()
        await self._store.async_save(self.state.to_dict())

    # -- Listeners for entities --------------------------------------------

    @callback
    def async_add_listener(self, update_callback: CALLBACK_TYPE) -> Callable[[], None]:
        """Register a callback that runs whenever the totals change."""
        self._listeners.append(update_callback)

        @callback
        def remove() -> None:
            self._listeners.remove(update_callback)

        return remove

    @callback
    def _notify(self) -> None:
        for update_callback in list(self._listeners):
            update_callback()

    # -- Event handling -----------------------------------------------------

    @callback
    def _handle_state_change(self, event: Event[EventStateChangedData]) -> None:
        # Also roll the day here, in case the midnight timer was missed.
        self._ensure_today()
        if self._process_state(event.data["entity_id"], event.data["new_state"]):
            self._save()
            self._notify()

    @callback
    def _handle_midnight(self, now: datetime) -> None:
        if self._ensure_today():
            self._save()
            self._notify()

    @callback
    def _ensure_today(self) -> bool:
        """Roll periods / book fixed costs up to today. True if anything changed."""
        processed = self.state.ensure_day(dt_util.now().date(), self.tariffs)
        if len(processed) > 1:
            _LOGGER.info(
                "%s: caught up %d day(s) (%s – %s)",
                self.entry.title,
                len(processed),
                processed[0],
                processed[-1],
            )
        return bool(processed)

    @callback
    def _process_state(self, entity_id: str, new_state: State | None) -> bool:
        """Evaluate one source update. True if the state changed."""
        meter = self._entity_to_meter.get(entity_id)
        if meter is None or new_state is None:
            return False

        previous = self.state.readings.get(meter)
        evaluation = evaluate_delta(previous, new_state.state, _MAX_DELTA[meter])

        match evaluation.result:
            case DeltaResult.SKIP:
                return False
            case DeltaResult.BASELINE:
                _LOGGER.debug("%s: baseline %s = %s", self.entry.title, entity_id, evaluation.reading)
            case DeltaResult.NEGATIVE:
                _LOGGER.warning(
                    "%s: %s went down (%s -> %s), meter reset or replacement? "
                    "Using %s as new baseline",
                    self.entry.title, entity_id, previous, evaluation.reading, evaluation.reading,
                )
            case DeltaResult.ABSURD:
                # TODO(step 5): raise a repair issue.
                _LOGGER.warning(
                    "%s: ignoring implausible jump on %s (%s -> %s, max %s per update). "
                    "Using %s as new baseline",
                    self.entry.title, entity_id, previous, evaluation.reading,
                    _MAX_DELTA[meter], evaluation.reading,
                )
            case DeltaResult.COUNT:
                if evaluation.delta > 0:
                    self.state.book_consumption(
                        meter, evaluation.delta, self.prices.for_meter(meter)
                    )

        changed = evaluation.reading != previous
        self.state.readings[meter] = evaluation.reading
        return changed

    # -- Persistence --------------------------------------------------------

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(self.state.to_dict, SAVE_DELAY)


async def async_remove_storage(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the stored state of a removed entry."""
    await Store(hass, STORAGE_VERSION, storage_key(entry_id)).async_remove()
