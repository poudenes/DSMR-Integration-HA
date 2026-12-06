"""Shared fixtures for the Energy Contract tests."""

from __future__ import annotations

from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant

from custom_components.energy_contract.const import (
    CONF_END_DATE,
    CONF_NAME,
    CONF_SOURCE_ELEC_LOW,
    CONF_SOURCE_ELEC_NORMAL,
    CONF_SOURCE_GAS,
    CONF_START_DATE,
    CONF_SUPPLIER,
    CONF_TARIFF_HISTORY,
    CONF_TARIFFS_CONFIRMED,
    DOMAIN,
)

pytest_plugins = "pytest_homeassistant_custom_component"

TIME_ZONE = "Europe/Amsterdam"
NOW = "2026-12-06 08:00:00+01:00"

ENTITY_NORMAL = "sensor.meter_elec_normal"
ENTITY_LOW = "sensor.meter_elec_low"
ENTITY_GAS = "sensor.meter_gas"

SOURCES = {
    CONF_SOURCE_ELEC_NORMAL: ENTITY_NORMAL,
    CONF_SOURCE_ELEC_LOW: ENTITY_LOW,
    CONF_SOURCE_GAS: ENTITY_GAS,
}

ELEC_TARIFFS = {
    "elec_delivery_normal": 0.127171,
    "elec_delivery_low": 0.111441,
    "elec_tax": 0.122863,
    "elec_ode": 0.0,
    "elec_fixed_month": 9.499710,
    "elec_grid_day": 1.248599,
    "elec_tax_reduction_day": -1.740245,
}
GAS_TARIFFS = {
    "gas_delivery": 0.629563,
    "gas_tax": 0.699574,
    "gas_ode": 0.0,
    "gas_fixed_month": 8.499040,
    "gas_grid_day": 0.656062,
}
TARIFFS = {**ELEC_TARIFFS, **GAS_TARIFFS}

PRICE_NORMAL = 0.250034
PRICE_LOW = 0.234304
PRICE_GAS = 1.329137
FIXED_DAY_365 = 0.756156  # rounded to 6 decimals

CONTRACT = {
    CONF_SUPPLIER: "Coolblue",
    CONF_START_DATE: "2025-05-24",
    CONF_END_DATE: "2028-05-24",
}

PREFIX = "sensor.3_jaar_zeker"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: Any) -> None:
    """Allow loading custom_components in every test."""


@pytest.fixture(autouse=True)
async def setup_time(hass: HomeAssistant, freezer: Any) -> None:
    """Dutch time zone and a fixed 'now' (6 December 2026, 08:00)."""
    await hass.config.async_set_time_zone(TIME_ZONE)
    freezer.move_to(NOW)


def set_meters(
    hass: HomeAssistant,
    normal: float | str | None = 1000.0,
    low: float | str | None = 500.0,
    gas: float | str | None = 200.0,
) -> None:
    """Set the source meter states (None = leave unchanged)."""
    energy = {"unit_of_measurement": "kWh", "device_class": "energy", "state_class": "total_increasing"}
    volume = {"unit_of_measurement": "m³", "device_class": "gas", "state_class": "total_increasing"}
    for entity_id, value, attrs in (
        (ENTITY_NORMAL, normal, energy),
        (ENTITY_LOW, low, energy),
        (ENTITY_GAS, gas, volume),
    ):
        if value is not None:
            hass.states.async_set(entity_id, str(value), attrs)


def make_entry(**option_overrides: Any) -> MockConfigEntry:
    """Config entry as the config flow would create it."""
    options: dict[str, Any] = {
        **SOURCES,
        **TARIFFS,
        **CONTRACT,
        CONF_TARIFF_HISTORY: [{"valid_from": CONTRACT[CONF_START_DATE], "values": dict(TARIFFS)}],
        CONF_TARIFFS_CONFIRMED: "2026-12-06T07:00:00+01:00",
    }
    options.update(option_overrides)
    options = {k: v for k, v in options.items() if v is not None}
    return MockConfigEntry(
        domain=DOMAIN,
        title="3 jaar Zeker",
        unique_id="3_jaar_zeker",
        data={CONF_NAME: "3 jaar Zeker"},
        options=options,
    )


@pytest.fixture
def entry() -> MockConfigEntry:
    """Default contract entry."""
    return make_entry()


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Add and set up an entry (meters must already have a state)."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def value(hass: HomeAssistant, entity_id: str) -> float:
    """Numeric state of an entity."""
    return float(hass.states.get(entity_id).state)
