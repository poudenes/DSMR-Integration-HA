"""Coordinator: listens to the source meters and keeps the running totals."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_END_DATE,
    CONF_SOURCE_ELEC_LOW,
    CONF_SOURCE_ELEC_NORMAL,
    CONF_SOURCE_GAS,
    CONF_TARIFFS_CONFIRMED,
    DOMAIN,
    EXPIRY_WARNING_DAYS,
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
    fixed_day_split,
    prices,
)

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
SAVE_DELAY = 30  # seconds

SOURCE_CHECK_INTERVAL = timedelta(minutes=5)
SOURCE_UNAVAILABLE_AFTER = timedelta(hours=1)

# Repair issue translation keys (issue_id = f"{key}_{entry_id}[_{meter}]").
ISSUE_TARIFF_UPDATE = "tariff_update"
ISSUE_CONTRACT_EXPIRING = "contract_expiring"
ISSUE_SOURCE_UNAVAILABLE = "source_unavailable"
ISSUE_ABSURD_JUMP = "absurd_jump"

# Source option key -> meter key, and the plausibility limit/unit per meter.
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
_METER_UNIT: dict[str, str] = {
    METER_ELEC_NORMAL: "kWh",
    METER_ELEC_LOW: "kWh",
    METER_GAS: "m³",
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
        # meter key -> entity_id, from the current options.
        self._meter_to_entity: dict[str, str] = {
            meter: entry.options[source] for source, meter in _SOURCE_TO_METER.items()
        }
        self._entity_to_meter: dict[str, str] = {
            entity_id: meter for meter, entity_id in self._meter_to_entity.items()
        }
        # meter key -> since when the source has had no valid value.
        self._invalid_since: dict[str, datetime] = {}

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

    def fixed_day_split(self, day: date | None = None) -> tuple[float, float]:
        """Fixed costs for ``day`` (default: today) as (electricity, gas)."""
        return fixed_day_split(self.tariffs, day or dt_util.now().date())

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

    @property
    def tariffs_confirmed(self) -> datetime:
        """Last time the tariffs were saved (falls back to entry creation)."""
        if (value := self.entry.options.get(CONF_TARIFFS_CONFIRMED)) and (
            parsed := dt_util.parse_datetime(value)
        ):
            return parsed
        return self.entry.created_at

    # -- Lifecycle ----------------------------------------------------------

    async def async_start(self) -> None:
        """Load stored state, catch up on missed days and start listening."""
        if (stored := await self._store.async_load()) is not None:
            self.state = ContractState.from_dict(stored)

        for meter in self.state.set_sources(self._meter_to_entity):
            _LOGGER.info(
                "%s: source for %s changed to %s, next value becomes the new baseline",
                self.entry.title,
                meter,
                self._meter_to_entity[meter],
            )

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
        self._unsubs.append(
            async_track_time_interval(
                self.hass, self._handle_source_check, SOURCE_CHECK_INTERVAL
            )
        )
        self._check_date_repairs()
        self._save()
        # Add the imported history of the current month/year (statistics query).
        self.entry.async_create_background_task(
            self.hass, self.async_apply_imported(), f"{DOMAIN}_imported_{self.entry.entry_id}"
        )

    async def async_apply_imported(self) -> None:
        """Add the imported history inside the current periods to the totals."""
        from .dsmr_reader_import import async_imported_offsets  # noqa: PLC0415

        offsets = await async_imported_offsets(
            self.hass, self.entry, {p: t.start for p, t in self.state.periods.items()}
        )
        if self.state.set_imported(offsets):
            _LOGGER.info("%s: imported history added to the current periods", self.entry.title)
            self._save()
            self._notify()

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
        day_changed = self._ensure_today()
        if self._process_state(event.data["entity_id"], event.data["new_state"]) or day_changed:
            self._save()
            self._notify()

    @callback
    def _handle_midnight(self, now: datetime) -> None:
        if self._ensure_today():
            self._save()
            self._notify()
        self._check_date_repairs()

    @callback
    def _handle_source_check(self, now: datetime) -> None:
        for meter, since in self._invalid_since.items():
            if now - since >= SOURCE_UNAVAILABLE_AFTER:
                self._create_issue(
                    ISSUE_SOURCE_UNAVAILABLE,
                    meter=meter,
                    placeholders={
                        "entity_id": self._meter_to_entity[meter],
                        "since": dt_util.as_local(since).strftime("%d-%m-%Y %H:%M"),
                    },
                    severity=ir.IssueSeverity.ERROR,
                )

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
        if meter is None:
            return False

        previous = self.state.readings.get(meter)
        evaluation = evaluate_delta(
            previous, new_state.state if new_state else None, _MAX_DELTA[meter]
        )

        if evaluation.result is DeltaResult.SKIP:
            self._invalid_since.setdefault(meter, dt_util.utcnow())
            return False
        if self._invalid_since.pop(meter, None) is not None:
            self._delete_issue(ISSUE_SOURCE_UNAVAILABLE, meter=meter)

        match evaluation.result:
            case DeltaResult.BASELINE:
                _LOGGER.debug(
                    "%s: baseline %s = %s", self.entry.title, entity_id, evaluation.reading
                )
            case DeltaResult.NEGATIVE:
                _LOGGER.warning(
                    "%s: %s went down (%s -> %s), meter reset or replacement? "
                    "Using %s as new baseline",
                    self.entry.title, entity_id, previous, evaluation.reading, evaluation.reading,
                )
            case DeltaResult.ABSURD:
                _LOGGER.warning(
                    "%s: ignoring implausible jump on %s (%s -> %s, max %s per update). "
                    "Using %s as new baseline",
                    self.entry.title, entity_id, previous, evaluation.reading,
                    _MAX_DELTA[meter], evaluation.reading,
                )
                self._create_issue(
                    ISSUE_ABSURD_JUMP,
                    meter=meter,
                    placeholders={
                        "entity_id": entity_id,
                        "previous": f"{previous:.3f}",
                        "reading": f"{evaluation.reading:.3f}",
                        "max": f"{_MAX_DELTA[meter]:g}",
                        "unit": _METER_UNIT[meter],
                    },
                )
            case DeltaResult.COUNT:
                if evaluation.delta > 0:
                    self.state.book_consumption(
                        meter, evaluation.delta, self.prices.for_meter(meter)
                    )

        changed = evaluation.reading != previous
        self.state.readings[meter] = evaluation.reading
        return changed

    # -- Repairs ------------------------------------------------------------

    @callback
    def _check_date_repairs(self) -> None:
        """1 January tariff update and contract expiry."""
        today = dt_util.now().date()

        # Tariffs must be confirmed at least once on/after 1 January this year.
        new_year = date(today.year, 1, 1)
        if dt_util.as_local(self.tariffs_confirmed).date() < new_year:
            self._create_issue(
                ISSUE_TARIFF_UPDATE,
                placeholders={"year": str(today.year)},
                fixable=True,
            )
        else:
            self._delete_issue(ISSUE_TARIFF_UPDATE)

        days = self.days_remaining
        if days is not None and days <= EXPIRY_WARNING_DAYS and self.end_date:
            self._create_issue(
                ISSUE_CONTRACT_EXPIRING,
                placeholders={
                    "end_date": self.end_date.strftime("%d-%m-%Y"),
                    "days": str(days),
                },
            )
        else:
            self._delete_issue(ISSUE_CONTRACT_EXPIRING)

    def _issue_id(self, key: str, meter: str | None = None) -> str:
        issue_id = f"{key}_{self.entry.entry_id}"
        return f"{issue_id}_{meter}" if meter else issue_id

    @callback
    def _create_issue(
        self,
        key: str,
        *,
        placeholders: dict[str, str],
        meter: str | None = None,
        fixable: bool = False,
        severity: ir.IssueSeverity = ir.IssueSeverity.WARNING,
    ) -> None:
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id(key, meter),
            is_fixable=fixable,
            is_persistent=False,
            severity=severity,
            translation_key=key,
            translation_placeholders={"name": self.entry.title, **placeholders},
            data={"entry_id": self.entry.entry_id},
        )

    @callback
    def _delete_issue(self, key: str, meter: str | None = None) -> None:
        ir.async_delete_issue(self.hass, DOMAIN, self._issue_id(key, meter))

    # -- Persistence --------------------------------------------------------

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(self.state.to_dict, SAVE_DELAY)


async def async_remove_storage(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the stored state and repair issues of a removed entry."""
    await Store(hass, STORAGE_VERSION, storage_key(entry_id)).async_remove()
    registry = ir.async_get(hass)
    for domain, issue_id in list(registry.issues):
        if domain == DOMAIN and entry_id in issue_id:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
