"""Sensors for the Energy Contract integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy, UnitOfTime, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import EnergyContractConfigEntry
from .coordinator import EnergyContractCoordinator
from .entity import DEVICE_COSTS, DEVICE_TARIFFS, EnergyContractEntity
from .model import (
    COST_ELEC,
    COST_FIXED,
    COST_GAS,
    METER_ELEC_LOW,
    METER_ELEC_NORMAL,
    METER_GAS,
    PERIOD_DAY,
    PERIOD_MONTH,
    PERIOD_YEAR,
    PERIODS,
    USAGE_METERS,
    PeriodTotals,
    history_statistic_id,
)

# ISO 4217 code, as expected by the monetary device class and the Energy
# dashboard price validation (not the "€" symbol).
CURRENCY = "EUR"

PRICE_UNIT_KWH = f"{CURRENCY}/{UnitOfEnergy.KILO_WATT_HOUR}"
PRICE_UNIT_M3 = f"{CURRENCY}/{UnitOfVolume.CUBIC_METERS}"

COST_TOTAL = "total"

# Dutch entity_id parts (spec §7).
_PERIOD_OBJECT_ID = {
    PERIOD_DAY: "vandaag",
    PERIOD_MONTH: "deze_maand",
    PERIOD_YEAR: "dit_jaar",
}
_COST_OBJECT_ID = {
    COST_ELEC: "stroom",
    COST_GAS: "gas",
    COST_FIXED: "vast",
    COST_TOTAL: "totaal",
}

# Which meters (consumption) and prices are relevant per cost sensor.
_COST_METERS = {
    COST_ELEC: (METER_ELEC_NORMAL, METER_ELEC_LOW),
    COST_GAS: (METER_GAS,),
    COST_FIXED: (),
    COST_TOTAL: (METER_ELEC_NORMAL, METER_ELEC_LOW, METER_GAS),
}
_CONSUMPTION_ATTR = {
    METER_ELEC_NORMAL: "elec_normal_kwh",
    METER_ELEC_LOW: "elec_low_kwh",
    METER_GAS: "gas_m3",
}


# ---------------------------------------------------------------------------
# Simple value sensors (prices, fixed per day, days remaining)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class EnergyContractSensorDescription(SensorEntityDescription):
    """Description of a simple value sensor."""

    object_id: str
    value_fn: Callable[[EnergyContractCoordinator], float | int | None]
    device: str = DEVICE_TARIFFS
    # Meter this price applies to; exposed as attributes "source" (meter entity) and
    # "history" (imported consumption history) so the card can show consumption.
    meter: str | None = None


VALUE_SENSORS: tuple[EnergyContractSensorDescription, ...] = (
    EnergyContractSensorDescription(
        key="price_elec_normal",
        object_id="prijs_stroom_normaal",
        meter=METER_ELEC_NORMAL,
        native_unit_of_measurement=PRICE_UNIT_KWH,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=6,
        value_fn=lambda c: c.prices.elec_normal,
    ),
    EnergyContractSensorDescription(
        key="price_elec_low",
        object_id="prijs_stroom_dal",
        meter=METER_ELEC_LOW,
        native_unit_of_measurement=PRICE_UNIT_KWH,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=6,
        value_fn=lambda c: c.prices.elec_low,
    ),
    EnergyContractSensorDescription(
        key="price_gas",
        object_id="prijs_gas",
        meter=METER_GAS,
        native_unit_of_measurement=PRICE_UNIT_M3,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=6,
        value_fn=lambda c: c.prices.gas,
    ),
    EnergyContractSensorDescription(
        key="fixed_per_day",
        object_id="vaste_kosten_per_dag",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        suggested_display_precision=4,
        value_fn=lambda c: round(c.fixed_day(), 6),
    ),
)

DAYS_REMAINING_SENSOR = EnergyContractSensorDescription(
    key="days_remaining",
    object_id="contract_dagen_resterend",
    native_unit_of_measurement=UnitOfTime.DAYS,
    value_fn=lambda c: c.days_remaining,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergyContractConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors for one contract."""
    coordinator = entry.runtime_data

    entities: list[SensorEntity] = [
        EnergyContractValueSensor(coordinator, description) for description in VALUE_SENSORS
    ]
    if coordinator.end_date is not None:
        entities.append(EnergyContractValueSensor(coordinator, DAYS_REMAINING_SENSOR))
    entities.extend(
        EnergyContractCostSensor(coordinator, cost, period)
        for cost in _COST_OBJECT_ID
        for period in PERIODS
    )
    async_add_entities(entities)


class EnergyContractValueSensor(EnergyContractEntity, SensorEntity):
    """Sensor whose value comes straight from the coordinator."""

    entity_description: EnergyContractSensorDescription

    def __init__(
        self,
        coordinator: EnergyContractCoordinator,
        description: EnergyContractSensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(
            coordinator, "sensor", description.key, description.object_id, description.device
        )
        self.entity_description = description

    @property
    def native_value(self) -> float | int | None:
        """Return the current value."""
        return self.entity_description.value_fn(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Expose the meter entity and consumption history a price applies to."""
        if self.entity_description.key == "fixed_per_day":
            # Split per energy type, so cards can show each energy with its own fixed costs.
            elec, gas = self.coordinator.fixed_day_split()
            return {"electricity": round(elec, 6), "gas": round(gas, 6)}
        if (meter := self.entity_description.meter) is None:
            return None
        entry = self.coordinator.entry
        return {
            "source": entry.options.get(USAGE_METERS[meter][0]),
            "history": history_statistic_id(entry.unique_id or entry.title, meter),
        }


# ---------------------------------------------------------------------------
# Cost sensors (per cost bucket and period)
# ---------------------------------------------------------------------------


class EnergyContractCostSensor(EnergyContractEntity, SensorEntity):
    """Running cost for one bucket (elec/gas/fixed/total) in one period."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = CURRENCY
    _attr_suggested_display_precision = 2

    def __init__(
        self, coordinator: EnergyContractCoordinator, cost: str, period: str
    ) -> None:
        """Initialize the sensor."""
        super().__init__(
            coordinator,
            "sensor",
            f"cost_{cost}_{period}",
            f"kosten_{_COST_OBJECT_ID[cost]}_{_PERIOD_OBJECT_ID[period]}",
            DEVICE_TARIFFS if cost == COST_FIXED else DEVICE_COSTS,
        )
        self._cost = cost
        self._period = period

    @property
    def _totals(self) -> PeriodTotals | None:
        return self.coordinator.state.periods.get(self._period)

    def _amount(self, cost: dict[str, float], total: float) -> float:
        return total if self._cost == COST_TOTAL else cost[self._cost]

    @property
    def native_value(self) -> float | None:
        """Return the cost so far in this period."""
        if (totals := self._totals) is None:
            return None
        return round(self._amount(totals.cost, totals.total), 6)

    @property
    def last_reset(self) -> datetime | None:
        """Start of the current period (local midnight)."""
        if (totals := self._totals) is None:
            return None
        return dt_util.start_of_local_day(totals.start)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Period start, previous period, consumption and current prices."""
        if (totals := self._totals) is None:
            return None

        attrs: dict[str, Any] = {"period_start": totals.start.isoformat()}

        previous = totals.previous
        attrs["previous_period"] = (
            round(self._amount(previous["cost"], previous["total"]), 2) if previous else None
        )
        attrs["previous_period_start"] = previous["start"] if previous else None

        if meters := _COST_METERS[self._cost]:
            attrs["consumption"] = {
                _CONSUMPTION_ATTR[m]: round(totals.consumption[m], 3) for m in meters
            }

        prices = self.coordinator.prices
        snapshot: dict[str, float] = {}
        if self._cost in (COST_ELEC, COST_TOTAL):
            snapshot["elec_normal"] = prices.elec_normal
            snapshot["elec_low"] = prices.elec_low
        if self._cost in (COST_GAS, COST_TOTAL):
            snapshot["gas"] = prices.gas
        if self._cost in (COST_FIXED, COST_TOTAL):
            snapshot["fixed_day"] = round(self.coordinator.fixed_day(), 6)
        attrs["tariff_snapshot"] = snapshot
        return attrs
