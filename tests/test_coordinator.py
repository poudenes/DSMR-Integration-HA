"""Tests for the coordinator, sensors and binary sensor (end to end)."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.energy_contract.const import (
    CONF_SOURCE_ELEC_LOW,
    CONF_SOURCE_ELEC_NORMAL,
    CONF_SOURCE_GAS,
    DOMAIN,
)
from custom_components.energy_contract.model import fixed_day

from .conftest import (
    FIXED_DAY_365,
    PREFIX,
    PRICE_GAS,
    PRICE_LOW,
    PRICE_NORMAL,
    TARIFFS,
    make_entry,
    set_meters,
    setup_entry,
    value,
)

COST_ELEC_DAY = f"{PREFIX}_kosten_stroom_vandaag"
COST_GAS_DAY = f"{PREFIX}_kosten_gas_vandaag"
COST_FIXED_DAY = f"{PREFIX}_kosten_vast_vandaag"
COST_TOTAL_DAY = f"{PREFIX}_kosten_totaal_vandaag"
COST_FIXED_MONTH = f"{PREFIX}_kosten_vast_deze_maand"
COST_ELEC_MONTH = f"{PREFIX}_kosten_stroom_deze_maand"


async def _reload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()


async def test_entities_created(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """18 entities with Dutch entity_ids and the spec values."""
    set_meters(hass)
    await setup_entry(hass, entry)

    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert len(entities) == 18

    assert value(hass, f"{PREFIX}_prijs_stroom_normaal") == PRICE_NORMAL
    assert value(hass, f"{PREFIX}_prijs_stroom_dal") == PRICE_LOW
    assert value(hass, f"{PREFIX}_prijs_gas") == PRICE_GAS
    assert hass.states.get(f"{PREFIX}_prijs_gas").attributes["unit_of_measurement"] == "EUR/m³"
    assert value(hass, f"{PREFIX}_vaste_kosten_per_dag") == FIXED_DAY_365
    split = hass.states.get(f"{PREFIX}_vaste_kosten_per_dag").attributes
    assert split["electricity"] + split["gas"] == pytest.approx(FIXED_DAY_365, abs=1e-5)
    assert split["electricity"] < 0
    assert value(hass, f"{PREFIX}_contract_dagen_resterend") == (date(2028, 5, 24) - date(2026, 12, 6)).days
    assert hass.states.get("binary_sensor.3_jaar_zeker_contract_loopt_af").state == "off"

    fixed = hass.states.get(COST_FIXED_DAY)
    assert float(fixed.state) == FIXED_DAY_365
    assert fixed.attributes["unit_of_measurement"] == "EUR"
    assert fixed.attributes["state_class"] == "total"
    assert fixed.attributes["device_class"] == "monetary"
    assert fixed.attributes["period_start"] == "2026-12-06"
    assert value(hass, COST_ELEC_DAY) == 0.0


async def test_without_end_date_no_expiry_entities(hass: HomeAssistant) -> None:
    """Days remaining and 'contract loopt af' only exist with an end date."""
    set_meters(hass)
    entry = make_entry(end_date=None)
    await setup_entry(hass, entry)
    assert len(er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)) == 16
    assert hass.states.get(f"{PREFIX}_contract_dagen_resterend") is None


async def test_consumption_is_booked(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Deltas on each meter are booked at the right price, on every period."""
    set_meters(hass)
    await setup_entry(hass, entry)

    set_meters(hass, normal=1001.5, low=501.0, gas=202.0)
    await hass.async_block_till_done()

    elec = 1.5 * PRICE_NORMAL + 1.0 * PRICE_LOW
    gas = 2.0 * PRICE_GAS
    assert value(hass, COST_ELEC_DAY) == pytest.approx(elec, abs=1e-6)
    assert value(hass, COST_ELEC_MONTH) == pytest.approx(elec, abs=1e-6)
    assert value(hass, COST_GAS_DAY) == pytest.approx(gas, abs=1e-6)
    assert value(hass, COST_TOTAL_DAY) == pytest.approx(elec + gas + FIXED_DAY_365, abs=1e-6)

    attrs = hass.states.get(COST_TOTAL_DAY).attributes
    assert attrs["consumption"] == {"elec_normal_kwh": 1.5, "elec_low_kwh": 1.0, "gas_m3": 2.0}
    assert attrs["tariff_snapshot"]["fixed_day"] == FIXED_DAY_365


async def test_unavailable_in_between(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """unknown/unavailable is skipped; the delta is taken from the last valid value."""
    set_meters(hass)
    await setup_entry(hass, entry)
    for state in ("unavailable", "unknown", "1001"):
        set_meters(hass, normal=state)
        await hass.async_block_till_done()
    assert value(hass, COST_ELEC_DAY) == pytest.approx(PRICE_NORMAL, abs=1e-6)


async def test_negative_delta_is_new_baseline(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """A meter going down (replacement) is not counted; it becomes the new baseline."""
    set_meters(hass)
    await setup_entry(hass, entry)
    set_meters(hass, normal=10)
    await hass.async_block_till_done()
    set_meters(hass, normal=11)
    await hass.async_block_till_done()
    assert value(hass, COST_ELEC_DAY) == pytest.approx(PRICE_NORMAL, abs=1e-6)


async def test_absurd_jump_ignored_with_repair(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """> 50 kWh in one update is ignored, raises a repair issue and becomes the baseline."""
    set_meters(hass)
    await setup_entry(hass, entry)
    set_meters(hass, normal=1100)
    await hass.async_block_till_done()
    assert value(hass, COST_ELEC_DAY) == 0.0
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"absurd_jump_{entry.entry_id}_elec_normal")
    assert issue is not None
    assert issue.translation_placeholders["reading"] == "1100.000"

    set_meters(hass, normal=1101)
    await hass.async_block_till_done()
    assert value(hass, COST_ELEC_DAY) == pytest.approx(PRICE_NORMAL, abs=1e-6)


async def test_restart_no_double_counting(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Totals and readings survive a reload; fixed costs are not booked twice."""
    set_meters(hass)
    await setup_entry(hass, entry)
    set_meters(hass, normal=1001)
    await hass.async_block_till_done()

    await _reload(hass, entry)
    assert value(hass, COST_ELEC_DAY) == pytest.approx(PRICE_NORMAL, abs=1e-6)
    assert value(hass, COST_FIXED_DAY) == FIXED_DAY_365

    set_meters(hass, normal=1002)
    await hass.async_block_till_done()
    assert value(hass, COST_ELEC_DAY) == pytest.approx(2 * PRICE_NORMAL, abs=1e-6)


async def test_consumption_while_down_is_booked(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """What the meter counted while the entry was unloaded is booked at startup."""
    set_meters(hass)
    await setup_entry(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    set_meters(hass, gas=201.0)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert value(hass, COST_GAS_DAY) == pytest.approx(PRICE_GAS, abs=1e-6)


async def test_midnight_rollover(hass: HomeAssistant, entry: MockConfigEntry, freezer: Any) -> None:
    """At 00:00 the day resets (previous kept) and the new day's fixed costs are booked."""
    set_meters(hass)
    await setup_entry(hass, entry)
    set_meters(hass, normal=1002)
    await hass.async_block_till_done()

    midnight = dt_util.parse_datetime("2026-12-07 00:00:00+01:00")
    freezer.move_to(midnight)
    async_fire_time_changed(hass, midnight)
    await hass.async_block_till_done()

    day = hass.states.get(COST_ELEC_DAY)
    assert float(day.state) == 0.0
    assert day.attributes["period_start"] == "2026-12-07"
    assert day.attributes["previous_period"] == round(2 * PRICE_NORMAL, 2)
    assert day.attributes["previous_period_start"] == "2026-12-06"
    assert day.attributes["last_reset"].startswith("2026-12-07T00:00:00")
    assert value(hass, COST_FIXED_DAY) == FIXED_DAY_365
    assert value(hass, COST_FIXED_MONTH) == pytest.approx(2 * FIXED_DAY_365, abs=1e-5)
    assert value(hass, COST_ELEC_MONTH) == pytest.approx(2 * PRICE_NORMAL, abs=1e-6)


async def test_missed_midnight_caught_up(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: Any
) -> None:
    """HA off over New Year: day, month and year reset at startup, missed fixed costs booked."""
    set_meters(hass)
    await setup_entry(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)

    freezer.move_to("2027-01-02 10:00:00+01:00")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    fixed_2027 = fixed_day(TARIFFS, date(2027, 1, 1))
    assert value(hass, COST_FIXED_DAY) == pytest.approx(fixed_2027, abs=1e-6)
    assert value(hass, COST_FIXED_MONTH) == pytest.approx(2 * fixed_2027, abs=1e-5)
    year = hass.states.get(f"{PREFIX}_kosten_vast_dit_jaar")
    assert year.attributes["period_start"] == "2027-01-01"
    assert year.attributes["previous_period_start"] == "2026-01-01"
    # 6 Dec .. 31 Dec = 26 days of fixed costs in 2026.
    assert year.attributes["previous_period"] == round(26 * FIXED_DAY_365, 2)


async def test_source_change_new_baseline(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Switching to another source sensor does not count the difference between meters."""
    set_meters(hass)
    hass.states.async_set("sensor.native_normal", "5000", {"unit_of_measurement": "kWh"})
    await setup_entry(hass, entry)

    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_SOURCE_ELEC_NORMAL: "sensor.native_normal"}
    )
    await hass.async_block_till_done()
    assert value(hass, COST_ELEC_DAY) == 0.0

    hass.states.async_set("sensor.native_normal", "5001", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    assert value(hass, COST_ELEC_DAY) == pytest.approx(PRICE_NORMAL, abs=1e-6)

    # The old source no longer counts.
    set_meters(hass, normal=1010)
    await hass.async_block_till_done()
    assert value(hass, COST_ELEC_DAY) == pytest.approx(PRICE_NORMAL, abs=1e-6)


async def test_expiring_binary_sensor(hass: HomeAssistant, freezer: Any) -> None:
    """'Contract loopt af' turns on 60 days before the end date."""
    set_meters(hass)
    entry = make_entry(end_date="2027-02-04")  # 60 days after 6 Dec 2026
    await setup_entry(hass, entry)
    state = hass.states.get("binary_sensor.3_jaar_zeker_contract_loopt_af")
    assert state.state == "on"
    assert state.attributes["days_remaining"] == 60


async def test_remove_entry_cleans_up(hass: HomeAssistant, entry: MockConfigEntry, hass_storage: dict) -> None:
    """Removing the entry deletes its storage and repair issues."""
    set_meters(hass)
    await setup_entry(hass, entry)
    set_meters(hass, normal=1100)  # absurd jump -> issue
    await hass.async_block_till_done()
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert f"{DOMAIN}.{entry.entry_id}" not in hass_storage
    assert not [i for (d, i) in ir.async_get(hass).issues if d == DOMAIN]


async def test_two_devices(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Costs on the contract device; prices and contract data on the 'Tarieven' device."""
    from homeassistant.helpers import device_registry as dr

    set_meters(hass)
    await setup_entry(hass, entry)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)

    devices = {
        ident: dev
        for dev in dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
        for ident in dev.identifiers
    }
    costs = devices.get((DOMAIN, entry.entry_id))
    tariffs = devices.get((DOMAIN, f"{entry.entry_id}_tariffs"))
    assert costs is not None and tariffs is not None
    assert tariffs.id != costs.id
    assert tariffs.manufacturer == costs.manufacturer == "Coolblue"

    on_costs = {e.entity_id for e in er.async_entries_for_device(ent_reg, costs.id)}
    on_tariffs = {e.entity_id for e in er.async_entries_for_device(ent_reg, tariffs.id)}
    assert len(on_costs) == 9
    assert all("_kosten_" in e and "_kosten_vast_" not in e for e in on_costs)
    assert on_tariffs == {
        f"{PREFIX}_kosten_vast_vandaag",
        f"{PREFIX}_kosten_vast_deze_maand",
        f"{PREFIX}_kosten_vast_dit_jaar",
        f"{PREFIX}_prijs_stroom_normaal",
        f"{PREFIX}_prijs_stroom_dal",
        f"{PREFIX}_prijs_gas",
        f"{PREFIX}_vaste_kosten_per_dag",
        f"{PREFIX}_contract_dagen_resterend",
        "binary_sensor.3_jaar_zeker_contract_loopt_af",
    }


async def test_price_sensors_expose_source(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Price sensors name the meter they apply to (used by the card for consumption)."""
    set_meters(hass)
    await setup_entry(hass, entry)
    for object_id, option in (
        ("prijs_stroom_normaal", CONF_SOURCE_ELEC_NORMAL),
        ("prijs_stroom_dal", CONF_SOURCE_ELEC_LOW),
        ("prijs_gas", CONF_SOURCE_GAS),
    ):
        state = hass.states.get(f"{PREFIX}_{object_id}")
        assert state.attributes["source"] == entry.options[option]
        assert state.attributes["history"].startswith("energy_contract:3_jaar_zeker_verbruik_")
    assert "source" not in hass.states.get(f"{PREFIX}_vaste_kosten_per_dag").attributes
