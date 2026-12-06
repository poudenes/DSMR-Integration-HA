"""Tests for repair issues and the tariff fix flow."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.energy_contract.const import CONF_TARIFF_HISTORY, DOMAIN

from .conftest import ELEC_TARIFFS, GAS_TARIFFS, PREFIX, make_entry, set_meters, setup_entry, value


def _issue(hass: HomeAssistant, issue_id: str) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, issue_id)


async def test_no_tariff_issue_in_december(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Tariffs confirmed this year: no 1 January issue."""
    set_meters(hass)
    await setup_entry(hass, entry)
    assert _issue(hass, f"tariff_update_{entry.entry_id}") is None


async def test_tariff_issue_on_new_year_and_fix_flow(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: Any
) -> None:
    """From 1 January the issue appears; the fix flow saves tariffs and clears it."""
    set_meters(hass)
    await setup_entry(hass, entry)

    new_year = dt_util.parse_datetime("2027-01-01 00:00:00+01:00")
    freezer.move_to(new_year)
    async_fire_time_changed(hass, new_year)
    await hass.async_block_till_done()

    issue_id = f"tariff_update_{entry.entry_id}"
    issue = _issue(hass, issue_id)
    assert issue is not None
    assert issue.is_fixable
    assert issue.translation_placeholders == {"name": "3 jaar Zeker", "year": "2027"}

    assert await async_setup_component(hass, "repairs", {})
    manager = repairs_flow_manager(hass)
    assert manager is not None

    flow = await manager.async_init(DOMAIN, data={"issue_id": issue_id})
    assert flow["step_id"] == "electricity"
    flow = await manager.async_configure(flow["flow_id"], {**ELEC_TARIFFS, "elec_tax": 0.13})
    assert flow["step_id"] == "gas"
    flow = await manager.async_configure(flow["flow_id"], GAS_TARIFFS)
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert _issue(hass, issue_id) is None
    assert len(entry.options[CONF_TARIFF_HISTORY]) == 2
    assert value(hass, f"{PREFIX}_prijs_stroom_normaal") == 0.257171


async def test_tariff_issue_cleared_by_saving_unchanged(
    hass: HomeAssistant, freezer: Any
) -> None:
    """Saving the same tariffs (nothing changed per 1 Jan) also clears the issue."""
    set_meters(hass)
    freezer.move_to("2027-01-03 12:00:00+01:00")
    entry = make_entry()  # confirmed 6 Dec 2026
    await setup_entry(hass, entry)
    issue_id = f"tariff_update_{entry.entry_id}"
    assert _issue(hass, issue_id) is not None

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "tariffs"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], ELEC_TARIFFS)
    await hass.config_entries.options.async_configure(result["flow_id"], GAS_TARIFFS)
    await hass.async_block_till_done()

    assert _issue(hass, issue_id) is None
    assert len(entry.options[CONF_TARIFF_HISTORY]) == 1


async def test_contract_expiring_issue(hass: HomeAssistant) -> None:
    """Within 60 days of the end date an issue appears; extending the date clears it."""
    set_meters(hass)
    entry = make_entry(end_date="2027-01-15")
    await setup_entry(hass, entry)
    issue_id = f"contract_expiring_{entry.entry_id}"
    issue = _issue(hass, issue_id)
    assert issue is not None
    assert issue.translation_placeholders["end_date"] == "15-01-2027"
    assert issue.translation_placeholders["days"] == "40"

    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "end_date": "2028-05-24"}
    )
    await hass.async_block_till_done()
    assert _issue(hass, issue_id) is None


async def test_source_unavailable_issue(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: Any
) -> None:
    """A source without a valid value for over an hour raises an issue until it recovers."""
    set_meters(hass)
    await setup_entry(hass, entry)
    issue_id = f"source_unavailable_{entry.entry_id}_gas"

    set_meters(hass, gas="unavailable")
    await hass.async_block_till_done()

    later = dt_util.utcnow() + timedelta(minutes=30)
    freezer.move_to(later)
    async_fire_time_changed(hass, later)
    await hass.async_block_till_done()
    assert _issue(hass, issue_id) is None

    later = dt_util.utcnow() + timedelta(minutes=35)
    freezer.move_to(later)
    async_fire_time_changed(hass, later)
    await hass.async_block_till_done()
    issue = _issue(hass, issue_id)
    assert issue is not None
    assert issue.translation_placeholders["entity_id"] == "sensor.meter_gas"

    set_meters(hass, gas=200.5)
    await hass.async_block_till_done()
    assert _issue(hass, issue_id) is None
