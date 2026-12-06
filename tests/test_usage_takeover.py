"""Tests for taking over consumption history when a source changes."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    async_import_statistics,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util

from custom_components.energy_contract import dsmr_reader_import as imp
from custom_components.energy_contract.const import CONF_SOURCE_ELEC_NORMAL, DOMAIN
from custom_components.energy_contract.model import METER_ELEC_NORMAL

from .conftest import ENTITY_NORMAL, NOW, SOURCES, TIME_ZONE, make_entry, set_meters, setup_entry

NEW_NORMAL = "sensor.new_meter_elec_normal"
HISTORY_ID = "energy_contract:3_jaar_zeker_verbruik_stroom_normaal"
URL = "http://dsmr.test"


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder: Any) -> None:
    """Prepare the recorder before the hass fixture is created."""


@pytest.fixture(autouse=True)
async def setup_time(recorder_mock: Any, hass: HomeAssistant, freezer: Any) -> None:
    """Override: recorder must be set up before hass is used."""
    await hass.config.async_set_time_zone(TIME_ZONE)
    freezer.move_to(NOW)


def _utc(local: str) -> datetime:
    return dt_util.as_utc(dt_util.parse_datetime(local))


def _hours(first: str, sums: list[float]) -> list[dict[str, Any]]:
    start = _utc(first)
    return [
        {"start": start.replace(hour=start.hour + i), "state": s, "sum": s}
        for i, s in enumerate(sums)
    ]


def _recorder_stats(hass: HomeAssistant, entity_id: str, first: str, sums: list[float]) -> None:
    async_import_statistics(
        hass,
        {
            "has_sum": True,
            "mean_type": StatisticMeanType.NONE,
            "name": None,
            "source": "recorder",
            "statistic_id": entity_id,
            "unit_class": "energy",
            "unit_of_measurement": "kWh",
        },
        _hours(first, sums),
    )


async def _sums(hass: HomeAssistant, statistic_id: str) -> list[tuple[datetime, float]]:
    from homeassistant.components.recorder import get_instance

    await async_wait_recording_done(hass)
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        _utc("2020-01-01 00:00:00+01:00"),
        None,
        {statistic_id},
        "hour",
        None,
        {"sum"},
    )
    return [(dt_util.utc_from_timestamp(r["start"]), r["sum"]) for r in rows.get(statistic_id, [])]


async def _setup(hass: HomeAssistant):
    """Entry with history up to 10:00, old meter statistics 09–13, new meter from 12:00."""
    set_meters(hass)
    hass.states.async_set(
        NEW_NORMAL,
        "50.0",
        {"unit_of_measurement": "kWh", "device_class": "energy", "state_class": "total_increasing"},
    )
    entry = make_entry()
    await setup_entry(hass, entry)

    async_add_external_statistics(
        hass,
        imp.history_metadata(entry, METER_ELEC_NORMAL),
        _hours("2026-12-01 08:00:00+01:00", [5.0, 7.0]),  # history ends at 10:00
    )
    # Old meter: +1 (10:00), +2 (11:00), +3 (12:00, new meter takes over), +4 (13:00).
    _recorder_stats(hass, ENTITY_NORMAL, "2026-12-01 09:00:00+01:00", [0.0, 1.0, 3.0, 6.0, 10.0])
    _recorder_stats(hass, NEW_NORMAL, "2026-12-01 12:00:00+01:00", [0.0])
    await async_wait_recording_done(hass)
    return entry


async def _change_source(hass: HomeAssistant, entry, new_normal: str):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "sources"}
    )
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {**SOURCES, CONF_SOURCE_ELEC_NORMAL: new_normal}
    )


async def test_takeover_appends_old_source_until_new_meter(hass: HomeAssistant) -> None:
    """The old meter's hours between history and new meter are appended once."""
    entry = await _setup(hass)

    result = await _change_source(hass, entry, NEW_NORMAL)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "sources_takeover"
    summary = result["description_placeholders"]["summary"]
    assert ENTITY_NORMAL in summary and "3,0 kWh" in summary
    assert "01-12-2026 10:00 – 01-12-2026 12:00" in summary

    result = await hass.config_entries.options.async_configure(result["flow_id"], {"takeover": True})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_SOURCE_ELEC_NORMAL] == NEW_NORMAL

    sums = await _sums(hass, HISTORY_ID)
    assert [s for _, s in sums] == pytest.approx([5.0, 7.0, 8.0, 10.0])
    assert sums[-1][0] == _utc("2026-12-01 11:00:00+01:00")

    store = await imp._store(hass, entry.entry_id).async_load()
    assert store["takeover"] == {METER_ELEC_NORMAL: _utc("2026-12-01 10:00:00+01:00").isoformat()}
    notifications = hass.data["persistent_notification"]
    assert f"{DOMAIN}_takeover_{entry.entry_id}" in notifications


async def test_takeover_declined_changes_only_the_source(hass: HomeAssistant) -> None:
    """Without the checkbox the history stays as it is."""
    entry = await _setup(hass)
    result = await _change_source(hass, entry, NEW_NORMAL)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"takeover": False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_SOURCE_ELEC_NORMAL] == NEW_NORMAL
    assert [s for _, s in await _sums(hass, HISTORY_ID)] == pytest.approx([5.0, 7.0])


async def test_unchanged_sources_skip_takeover(hass: HomeAssistant) -> None:
    """Saving the same sources goes straight to the entry."""
    entry = await _setup(hass)
    result = await _change_source(hass, entry, ENTITY_NORMAL)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_import_keeps_taken_over_hours(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A later DSMR Reader import rewrites only the part before the takeover."""
    entry = await _setup(hass)
    result = await _change_source(hass, entry, NEW_NORMAL)
    await hass.config_entries.options.async_configure(result["flow_id"], {"takeover": True})
    await hass.async_block_till_done()

    hour = {
        "electricity1": "0.000",
        "electricity1_returned": "0.000",
        "electricity2_returned": "0.000",
        "gas": "0.000",
    }
    hours = [
        {**hour, "hour_start": "2026-12-01T08:00:00+01:00", "electricity2": "2.000"},
        {**hour, "hour_start": "2026-12-01T10:00:00+01:00", "electricity2": "9.000"},  # taken over
    ]
    aioclient_mock.get(f"{URL}/api/v2/application/version", json={"version": "v6.2.2"})
    aioclient_mock.get(f"{URL}/api/v2/statistics/hour", json={"count": 2, "results": hours})
    aioclient_mock.get(f"{URL}/api/v2/statistics/day", json={"count": 0, "results": []})

    for _ in range(2):
        plan = await imp.async_run_import(
            hass, entry, url=URL, api_key="secret", from_date=None, cost_mode=imp.COST_MODE_RECALCULATE
        )
        assert plan.usage[METER_ELEC_NORMAL] == pytest.approx(5.0)
        sums = await _sums(hass, HISTORY_ID)
        assert [s for _, s in sums] == pytest.approx([2.0, 3.0, 5.0])
        assert sums[-1][0] == _utc("2026-12-01 11:00:00+01:00")
