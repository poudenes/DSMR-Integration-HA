"""Tests for the options flow."""

from __future__ import annotations

from typing import Any

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.energy_contract.const import (
    CONF_END_DATE,
    CONF_SOURCE_ELEC_NORMAL,
    CONF_SUPPLIER,
    CONF_TARIFF_HISTORY,
    CONF_TARIFFS_CONFIRMED,
)

from .conftest import ELEC_TARIFFS, GAS_TARIFFS, PREFIX, SOURCES, set_meters, setup_entry, value


async def _menu(hass: HomeAssistant, entry: MockConfigEntry, choice: str) -> dict[str, Any]:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["tariffs", "sources", "contract", "import_history"]
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": choice}
    )


async def _save_tariffs(
    hass: HomeAssistant, entry: MockConfigEntry, elec: dict, gas: dict
) -> dict[str, Any]:
    result = await _menu(hass, entry, "tariffs")
    assert result["step_id"] == "tariffs"
    result = await hass.config_entries.options.async_configure(result["flow_id"], elec)
    assert result["step_id"] == "tariffs_gas"
    result = await hass.config_entries.options.async_configure(result["flow_id"], gas)
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    return result


async def test_save_unchanged_tariffs_confirms_without_history(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: Any
) -> None:
    """Saving without changes only updates the confirmation time."""
    set_meters(hass)
    await setup_entry(hass, entry)
    freezer.move_to("2026-12-06 09:30:00+01:00")

    await _save_tariffs(hass, entry, ELEC_TARIFFS, GAS_TARIFFS)

    assert len(entry.options[CONF_TARIFF_HISTORY]) == 1
    assert entry.options[CONF_TARIFFS_CONFIRMED].startswith("2026-12-06T09:30:00")


async def test_changed_tariffs_add_history_and_update_prices(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: Any
) -> None:
    """A change adds a history line valid from now; the entry reloads with new prices."""
    set_meters(hass)
    await setup_entry(hass, entry)
    freezer.move_to("2027-01-01 10:00:00+01:00")

    await _save_tariffs(hass, entry, {**ELEC_TARIFFS, "elec_tax": 0.13}, GAS_TARIFFS)

    history = entry.options[CONF_TARIFF_HISTORY]
    assert len(history) == 2
    assert history[1]["valid_from"].startswith("2027-01-01T10:00:00")
    assert history[1]["values"]["elec_tax"] == 0.13
    assert history[0]["values"]["elec_tax"] == 0.122863
    assert value(hass, f"{PREFIX}_prijs_stroom_normaal") == 0.257171


async def test_change_source(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Sources can be changed; validation applies."""
    set_meters(hass)
    hass.states.async_set("sensor.native_normal", "5000", {"unit_of_measurement": "kWh"})
    await setup_entry(hass, entry)

    result = await _menu(hass, entry, "sources")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**SOURCES, CONF_SOURCE_ELEC_NORMAL: "sensor.meter_gas"}
    )
    assert result["errors"] == {CONF_SOURCE_ELEC_NORMAL: "wrong_unit_energy"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**SOURCES, CONF_SOURCE_ELEC_NORMAL: "sensor.native_normal"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_SOURCE_ELEC_NORMAL] == "sensor.native_normal"


async def test_contract_clear_end_date(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Clearing the end date and supplier removes them from the options."""
    set_meters(hass)
    await setup_entry(hass, entry)

    result = await _menu(hass, entry, "contract")
    assert "name" not in result["data_schema"].schema
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"start_date": "2025-05-24"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_END_DATE not in entry.options
    assert CONF_SUPPLIER not in entry.options


async def test_contract_end_before_start(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Date validation also applies in the options flow."""
    set_meters(hass)
    await setup_entry(hass, entry)
    result = await _menu(hass, entry, "contract")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"start_date": "2025-05-24", "end_date": "2025-01-01"}
    )
    assert result["errors"] == {"end_date": "end_before_start"}
