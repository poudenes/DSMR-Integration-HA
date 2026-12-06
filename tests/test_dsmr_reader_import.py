"""Tests for the DSMR Reader history import."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import patch

import aiohttp
import pytest
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import (
    async_import_statistics,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from custom_components.energy_contract import dsmr_reader_import as imp
from custom_components.energy_contract.const import DOMAIN
from custom_components.energy_contract.model import fixed_day

from .conftest import (
    ENTITY_NORMAL,
    FIXED_DAY_365,
    NOW,
    PREFIX,
    PRICE_GAS,
    PRICE_LOW,
    PRICE_NORMAL,
    TARIFFS,
    TIME_ZONE,
    make_entry,
    set_meters,
    setup_entry,
)

URL = "http://dsmr.test"
HISTORY = [{"valid_from": "2025-05-24", "values": TARIFFS}]


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder: Any) -> None:
    """Prepare the recorder before the hass fixture is created."""


@pytest.fixture(autouse=True)
async def setup_time(recorder_mock: Any, hass: HomeAssistant, freezer: Any) -> None:
    """Override: recorder must be set up before hass is used."""
    await hass.config.async_set_time_zone(TIME_ZONE)
    freezer.move_to(NOW)


def _hour(ts: str, low: float = 0.0, normal: float = 0.0, gas: float = 0.0) -> dict[str, Any]:
    return {
        "hour_start": ts,
        "electricity1": f"{low:.3f}",
        "electricity2": f"{normal:.3f}",
        "electricity1_returned": "0.000",
        "electricity2_returned": "0.000",
        "gas": f"{gas:.3f}",
    }


def _day(day: str, **values: Any) -> dict[str, Any]:
    row = {
        "day": day,
        "electricity1": "0.000",
        "electricity2": "0.000",
        "gas": "0.000",
        "electricity1_cost": "0.00",
        "electricity2_cost": "0.00",
        "gas_cost": "0.00",
        "fixed_cost": "0.00",
        "total_cost": "0.00",
    }
    row.update({k: str(v) for k, v in values.items()})
    return row


def _utc(local: str) -> datetime:
    return dt_util.as_utc(dt_util.parse_datetime(local))


def _plan(
    hours,
    days,
    *,
    mode=imp.COST_MODE_RECALCULATE,
    boundary="2026-12-06 06:00:00+01:00",
    contract_start=date(2025, 5, 24),
):
    return imp.build_hourly_costs(
        hours,
        days,
        cost_mode=mode,
        contract_start=contract_start,
        boundary=_utc(boundary),
        tariff_history=HISTORY,
        current_tariffs=TARIFFS,
    )


# ---------------------------------------------------------------------------
# Pure series building
# ---------------------------------------------------------------------------


async def test_recalculate_uses_contract_prices_and_fixed_at_midnight(hass: HomeAssistant) -> None:
    """electricity1 = low, electricity2 = normal; fixed costs at 00:00 local."""
    plan = _plan(
        [
            _hour("2026-12-05T00:00:00+01:00", low=1.0),
            _hour("2026-12-05T10:00:00+01:00", normal=2.0, gas=1.0),
        ],
        [_day("2026-12-05", electricity1="1.000", electricity2="2.000", gas="1.000", fixed_cost="2.50")],
        boundary="2026-12-06 00:00:00+01:00",
        contract_start=date(2026, 12, 5),
    )
    by_start = {h.start: h.cost for h in plan.hours}
    midnight = by_start[_utc("2026-12-05 00:00:00+01:00")]
    assert midnight["elec"] == pytest.approx(PRICE_LOW)
    assert midnight["fixed"] == pytest.approx(FIXED_DAY_365, abs=1e-6)  # not DSMR Reader's 2.50
    ten = by_start[_utc("2026-12-05 10:00:00+01:00")]
    assert ten["elec"] == pytest.approx(2 * PRICE_NORMAL)
    assert ten["gas"] == pytest.approx(PRICE_GAS)
    assert plan.total == pytest.approx(PRICE_LOW + 2 * PRICE_NORMAL + PRICE_GAS + FIXED_DAY_365, abs=1e-6)


async def test_dsmr_reader_costs_before_contract_spread_by_share(hass: HomeAssistant) -> None:
    """Before the start date DSMR Reader's day costs are spread over the hours."""
    plan = _plan(
        [
            _hour("2025-05-01T01:00:00+02:00", low=1.0, gas=0.5),
            _hour("2025-05-01T02:00:00+02:00", low=3.0, gas=1.5),
        ],
        [_day("2025-05-01", electricity1="4.000", electricity1_cost="1.00", gas_cost="2.00", fixed_cost="2.50")],
        boundary="2025-05-02 00:00:00+02:00",
        contract_start=date(2026, 12, 5),
    )
    by_start = {h.start: h.cost for h in plan.hours}
    assert by_start[_utc("2025-05-01 01:00:00+02:00")]["elec"] == pytest.approx(0.25)
    assert by_start[_utc("2025-05-01 02:00:00+02:00")]["elec"] == pytest.approx(0.75)
    assert by_start[_utc("2025-05-01 02:00:00+02:00")]["gas"] == pytest.approx(1.5)
    assert by_start[_utc("2025-05-01 00:00:00+02:00")]["fixed"] == pytest.approx(2.50)
    assert plan.total == pytest.approx(5.50)


async def test_dsmr_reader_mode_everywhere(hass: HomeAssistant) -> None:
    """Mode dsmr_reader takes DSMR Reader's amounts also within the contract period."""
    plan = _plan(
        [_hour("2026-12-05T10:00:00+01:00", low=2.0)],
        [_day("2026-12-05", electricity1="2.000", electricity1_cost="0.50", fixed_cost="2.50")],
        mode=imp.COST_MODE_DSMR_READER,
    )
    assert plan.total == pytest.approx(3.00)


async def test_day_without_hours_booked_at_midnight(hass: HomeAssistant) -> None:
    """A day with only day statistics: consumption at 00:00."""
    plan = _plan([], [_day("2026-12-05", electricity2="10.000")], boundary="2026-12-06 00:00:00+01:00")
    cost = {h.start: h.cost for h in plan.hours}[_utc("2026-12-05 00:00:00+01:00")]
    assert cost["elec"] == pytest.approx(10 * PRICE_NORMAL)


async def test_recalculated_fixed_costs_every_day_and_boundary(hass: HomeAssistant) -> None:
    """Fixed costs for every calendar day up to the boundary; hours from the boundary are skipped."""
    plan = _plan(
        [_hour("2026-12-06T06:00:00+01:00", normal=5.0)],  # at the boundary -> skipped
        [],
        boundary="2026-12-06 06:00:00+01:00",
    )
    fixed_days = [h for h in plan.hours if h.cost["fixed"]]
    # 24 May 2025 .. 6 Dec 2026 inclusive.
    assert len(fixed_days) == (date(2026, 12, 6) - date(2025, 5, 24)).days + 1
    assert sum(h.cost["elec"] for h in plan.hours) == 0.0


async def test_tariff_history_applied_per_moment(hass: HomeAssistant) -> None:
    """A tariff change applies from its valid_from moment."""
    history = [
        *HISTORY,
        {"valid_from": "2026-01-01T00:00:00+01:00", "values": {**TARIFFS, "elec_tax": 0.2}},
    ]
    plan = imp.build_hourly_costs(
        [
            _hour("2025-12-31T23:00:00+01:00", normal=1.0),
            _hour("2026-01-01T00:00:00+01:00", normal=1.0),
        ],
        [],
        cost_mode=imp.COST_MODE_RECALCULATE,
        contract_start=date(2025, 12, 31),
        boundary=_utc("2026-01-01 01:00:00+01:00"),
        tariff_history=history,
        current_tariffs=TARIFFS,
    )
    by_start = {h.start: h.cost for h in plan.hours}
    assert by_start[_utc("2025-12-31 23:00:00+01:00")]["elec"] == pytest.approx(PRICE_NORMAL)
    assert by_start[_utc("2026-01-01 00:00:00+01:00")]["elec"] == pytest.approx(0.127171 + 0.2)
    assert by_start[_utc("2026-01-01 00:00:00+01:00")]["fixed"] == pytest.approx(
        fixed_day(TARIFFS, date(2026, 1, 1))
    )


async def test_statistic_rows_state_resets_per_period(hass: HomeAssistant) -> None:
    """state restarts per local period, sum is cumulative, last_reset = period start."""
    plan = _plan(
        [
            _hour("2026-12-04T23:00:00+01:00", normal=1.0),
            _hour("2026-12-05T01:00:00+01:00", normal=1.0),
        ],
        [],
        boundary="2026-12-05 02:00:00+01:00",
        mode=imp.COST_MODE_DSMR_READER,  # no fixed costs (no day stats) -> simple numbers
    )
    assert plan.total == 0.0  # dsmr_reader mode without day stats books nothing

    plan = _plan(
        [
            _hour("2026-12-04T23:00:00+01:00", normal=1.0),
            _hour("2026-12-05T01:00:00+01:00", normal=1.0),
        ],
        [],
        boundary="2026-12-05 02:00:00+01:00",
    )
    rows = list(imp.statistic_rows(plan, "elec", "day"))
    assert [r["state"] for r in rows if r["state"]] == [round(PRICE_NORMAL, 6), round(PRICE_NORMAL, 6)]
    assert rows[-1]["sum"] == pytest.approx(2 * PRICE_NORMAL)
    assert rows[-1]["last_reset"] == _utc("2026-12-05 00:00:00+01:00")
    month = list(imp.statistic_rows(plan, "elec", "month"))
    assert month[-1]["state"] == pytest.approx(2 * PRICE_NORMAL)


# ---------------------------------------------------------------------------
# API client
# ---------------------------------------------------------------------------


def _mock_api(aioclient_mock: AiohttpClientMocker, hours: list, days: list) -> None:
    aioclient_mock.get(f"{URL}/api/v2/application/version", json={"version": "v6.2.2"})
    aioclient_mock.get(
        f"{URL}/api/v2/statistics/hour", json={"count": len(hours), "results": hours}
    )
    aioclient_mock.get(f"{URL}/api/v2/statistics/day", json={"count": len(days), "results": days})


@pytest.mark.parametrize(
    ("status", "body", "reason"),
    [
        (403, {"detail": "API is disabled"}, "api_disabled"),
        (403, {"detail": "Invalid auth key"}, "invalid_auth"),
        (401, {"detail": "Invalid auth key"}, "invalid_auth"),
        (500, {}, "unknown"),
    ],
)
async def test_client_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, status, body, reason
) -> None:
    """HTTP errors map to readable reasons."""
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    aioclient_mock.get(f"{URL}/api/v2/application/version", status=status, json=body)
    client = imp.DsmrReaderClient(async_get_clientsession(hass), URL, "secret")
    with pytest.raises(imp.DsmrReaderError) as err:
        await client.async_validate()
    assert err.value.reason == reason


async def test_client_cannot_connect(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """Connection errors map to cannot_connect."""
    aioclient_mock.get(f"{URL}/api/v2/application/version", exc=aiohttp.ClientConnectionError())
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    client = imp.DsmrReaderClient(async_get_clientsession(hass), URL, "secret")
    with pytest.raises(imp.DsmrReaderError) as err:
        await client.async_validate()
    assert err.value.reason == "cannot_connect"


async def test_client_sends_key_and_paginates(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """X-AUTHKEY header; offset pagination without following 'next'."""
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    rows = [_hour(f"2026-12-05T0{i}:00:00+01:00", low=0.1) for i in range(3)]
    aioclient_mock.get(
        f"{URL}/api/v2/statistics/hour",
        json={"count": 3, "next": "http://x/api/hassio_ingress/abc/", "results": rows[:2]},
        params={"ordering": "hour_start", "hour_start__lte": "2026-12-06 06:00:00", "limit": "2", "offset": "0"},
    )
    aioclient_mock.get(
        f"{URL}/api/v2/statistics/hour",
        json={"count": 3, "next": None, "results": rows[2:]},
        params={"ordering": "hour_start", "hour_start__lte": "2026-12-06 06:00:00", "limit": "2", "offset": "2"},
    )
    client = imp.DsmrReaderClient(async_get_clientsession(hass), URL, "secret")
    with patch.object(imp, "PAGE_SIZE", 2):
        result = await client.async_hours(None, _utc("2026-12-06 06:00:00+01:00"))
    assert len(result) == 3
    assert all(call[3]["X-AUTHKEY"] == "secret" for call in aioclient_mock.mock_calls)


# ---------------------------------------------------------------------------
# End to end: statistics, splice and idempotency
# ---------------------------------------------------------------------------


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
        {"sum", "state"},
    )
    return [(dt_util.utc_from_timestamp(r["start"]), r["sum"]) for r in rows.get(statistic_id, [])]


async def test_import_splices_onto_own_statistics_idempotently(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Import up to the first own hour, shift own sums, re-run without double counting."""
    set_meters(hass)
    entry = make_entry(start_date="2026-12-05")
    await setup_entry(hass, entry)
    total_id = f"{PREFIX}_kosten_totaal_dit_jaar"

    # Simulate the integration's own first statistic at 06:00 today (sum 1.0).
    own_start = _utc("2026-12-06 06:00:00+01:00")
    async_import_statistics(
        hass,
        {
            "has_sum": True,
            "mean_type": StatisticMeanType.NONE,
            "name": None,
            "source": "recorder",
            "statistic_id": total_id,
            "unit_class": None,
            "unit_of_measurement": "EUR",
        },
        [{"start": own_start, "state": 1.0, "sum": 1.0, "last_reset": _utc("2026-01-01 00:00:00+01:00")}],
    )
    await async_wait_recording_done(hass)

    hours = [
        _hour("2026-12-05T10:00:00+01:00", normal=2.0),
        _hour("2026-12-06T03:00:00+01:00", low=1.0),
        _hour("2026-12-06T07:00:00+01:00", low=50.0),  # after the boundary: ignored
    ]
    _mock_api(aioclient_mock, hours, [])

    expected = 2 * PRICE_NORMAL + PRICE_LOW + 2 * FIXED_DAY_365  # 5 + 6 Dec fixed at 00:00
    for _ in range(2):
        plan = await imp.async_run_import(
            hass, entry, url=URL, api_key="secret", from_date=None, cost_mode=imp.COST_MODE_RECALCULATE
        )
        assert plan.total == pytest.approx(expected, abs=1e-5)
        sums = dict(await _sums(hass, total_id))
        assert sums[_utc("2026-12-06 03:00:00+01:00")] == pytest.approx(expected, abs=1e-5)
        # Own statistic shifted by the imported total, also after the second run.
        assert sums[own_start] == pytest.approx(1.0 + expected, abs=1e-5)
        assert own_start + timedelta(hours=1) not in sums



async def test_imported_history_added_to_current_periods(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Month/year totals get the imported part before the boundary, once."""
    set_meters(hass)
    entry = make_entry(start_date="2026-12-05")
    await setup_entry(hass, entry)
    coordinator = entry.runtime_data
    before = {p: coordinator.state.periods[p].total for p in ("day", "month", "year")}

    _mock_api(
        aioclient_mock,
        [_hour("2026-12-05T10:00:00+01:00", normal=2.0), _hour("2026-12-06T03:00:00+01:00", low=1.0)],
        [],
    )
    for _ in range(2):
        await imp.async_run_import(
            hass, entry, url=URL, api_key="secret", from_date=None, cost_mode=imp.COST_MODE_RECALCULATE
        )
        await async_wait_recording_done(hass)
        await coordinator.async_apply_imported()
        await coordinator.async_apply_imported()

        periods = coordinator.state.periods
        # Boundary = now (08:00): 6 Dec fixed was already booked by the integration itself.
        month_extra = 2 * PRICE_NORMAL + PRICE_LOW + FIXED_DAY_365
        assert periods["month"].total == pytest.approx(before["month"] + month_extra, abs=1e-5)
        assert periods["year"].total == pytest.approx(before["year"] + month_extra, abs=1e-5)
        assert periods["day"].total == pytest.approx(before["day"] + PRICE_LOW, abs=1e-5)
        assert periods["month"].consumption["elec_normal"] == pytest.approx(2.0)
    assert float(hass.states.get(f"{PREFIX}_kosten_totaal_deze_maand").state) == pytest.approx(
        before["month"] + month_extra, abs=1e-5
    )


async def test_import_without_own_statistics(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """No own statistics yet: import up to the current hour."""
    set_meters(hass)
    entry = make_entry(start_date="2026-12-06")
    await setup_entry(hass, entry)
    _mock_api(aioclient_mock, [_hour("2026-12-06T02:00:00+01:00", gas=1.0)], [])
    plan = await imp.async_run_import(
        hass, entry, url=URL, api_key="secret", from_date=None, cost_mode=imp.COST_MODE_RECALCULATE
    )
    assert plan.total == pytest.approx(PRICE_GAS + FIXED_DAY_365, abs=1e-5)
    sums = await _sums(hass, f"{PREFIX}_kosten_gas_vandaag")
    assert sums[-1][1] == pytest.approx(PRICE_GAS, abs=1e-6)


# ---------------------------------------------------------------------------
# Options flow and action
# ---------------------------------------------------------------------------


async def test_options_flow_import(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Invalid key shows an error; valid input starts the import in the background."""
    set_meters(hass)
    entry = make_entry(start_date="2026-12-06")
    await setup_entry(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "import_history"}
    )
    assert result["step_id"] == "import_history"

    aioclient_mock.get(f"{URL}/api/v2/application/version", status=403, json={"detail": "Invalid auth key"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"url": URL, "api_key": "wrong", "cost_mode": "recalculate"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    aioclient_mock.clear_requests()
    _mock_api(aioclient_mock, [_hour("2026-12-06T02:00:00+01:00", gas=1.0)], [])
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"url": URL, "api_key": "secret", "cost_mode": "recalculate"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "import_started"
    await hass.async_block_till_done(wait_background_tasks=True)

    # Options unchanged (no reload) and the import ran in the background.
    assert entry.options == make_entry(start_date="2026-12-06").options
    sums = await _sums(hass, f"{PREFIX}_kosten_gas_vandaag")
    assert sums[-1][1] == pytest.approx(PRICE_GAS, abs=1e-6)


async def test_action_unknown_entry(hass: HomeAssistant) -> None:
    """The action refuses an unknown entry."""
    set_meters(hass)
    await setup_entry(hass, make_entry())
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            "import_dsmr_reader",
            {"config_entry_id": "nope", "api_key": "x"},
            blocking=True,
        )


async def test_action_starts_import(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The action validates the connection and runs the import."""
    set_meters(hass)
    entry = make_entry(start_date="2026-12-06")
    await setup_entry(hass, entry)
    _mock_api(aioclient_mock, [_hour("2026-12-06T02:00:00+01:00", gas=1.0)], [])
    await hass.services.async_call(
        DOMAIN,
        "import_dsmr_reader",
        {"config_entry_id": entry.entry_id, "url": URL, "api_key": "secret"},
        blocking=True,
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    sums = await _sums(hass, f"{PREFIX}_kosten_gas_vandaag")
    assert sums[-1][1] == pytest.approx(PRICE_GAS, abs=1e-6)


async def test_entry_removal_removes_import_storage(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, hass_storage: dict
) -> None:
    """Removing the entry deletes the import bookkeeping."""
    set_meters(hass)
    entry = make_entry(start_date="2026-12-06")
    await setup_entry(hass, entry)
    _mock_api(aioclient_mock, [_hour("2026-12-06T02:00:00+01:00", gas=1.0)], [])
    await imp.async_run_import(
        hass, entry, url=URL, api_key="secret", from_date=None, cost_mode=imp.COST_MODE_RECALCULATE
    )
    assert f"{DOMAIN}.{entry.entry_id}.import" in hass_storage
    gas_history = imp.history_statistic_ids(entry)[2]
    assert await _sums(hass, gas_history)
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert f"{DOMAIN}.{entry.entry_id}.import" not in hass_storage
    assert await _sums(hass, gas_history) == []


# ---------------------------------------------------------------------------
# Consumption history
# ---------------------------------------------------------------------------


async def test_build_hourly_usage(hass: HomeAssistant) -> None:
    """Hours before the boundary; days without hour data at 00:00."""
    hours = [
        _hour("2026-12-05T10:00:00+01:00", low=0.4, normal=2.0),
        _hour("2026-12-05T11:00:00+01:00", normal=1.0),
        _hour("2026-12-06T02:00:00+01:00", normal=9.0),  # after the boundary
    ]
    days = [_day("2026-12-04", electricity2="7.000"), _day("2026-12-05", electricity2="99.000")]
    points = imp.build_hourly_usage(hours, days, "electricity2", _utc("2026-12-06 00:00:00+01:00"))
    assert points == [
        (_utc("2026-12-04 00:00:00+01:00"), 7.0),
        (_utc("2026-12-05 10:00:00+01:00"), 2.0),
        (_utc("2026-12-05 11:00:00+01:00"), 1.0),
    ]
    rows = imp.usage_statistic_rows(points)
    assert [r["sum"] for r in rows] == [7.0, 9.0, 10.0]


async def test_import_writes_consumption_history(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """History per meter up to the meter's own first statistic; re-run is idempotent."""
    set_meters(hass)
    entry = make_entry(start_date="2026-12-05")
    await setup_entry(hass, entry)

    # The normal-tariff meter has its own statistics from 03:00 today.
    async_import_statistics(
        hass,
        {
            "has_sum": True,
            "mean_type": StatisticMeanType.NONE,
            "name": None,
            "source": "recorder",
            "statistic_id": ENTITY_NORMAL,
            "unit_class": "energy",
            "unit_of_measurement": "kWh",
        },
        [{"start": _utc("2026-12-06 03:00:00+01:00"), "state": 100.0, "sum": 0.0}],
    )
    await async_wait_recording_done(hass)

    hours = [
        _hour("2026-12-05T10:00:00+01:00", low=0.5, normal=2.0),
        _hour("2026-12-06T02:00:00+01:00", normal=1.0, gas=0.25),
        _hour("2026-12-06T04:00:00+01:00", normal=5.0, gas=1.25),  # normal: own statistics
    ]
    _mock_api(aioclient_mock, hours, [_day("2026-12-04", electricity2="7.000", gas="3.000")])
    normal_id, low_id, gas_id = imp.history_statistic_ids(entry)
    assert normal_id == "energy_contract:3_jaar_zeker_verbruik_stroom_normaal"

    for _ in range(2):
        plan = await imp.async_run_import(
            hass, entry, url=URL, api_key="secret", from_date=None, cost_mode=imp.COST_MODE_RECALCULATE
        )
        assert plan.usage == pytest.approx({"elec_normal": 10.0, "elec_low": 0.5, "gas": 4.5})
        normal = await _sums(hass, normal_id)
        assert [s for _, s in normal] == pytest.approx([7.0, 9.0, 10.0])
        assert normal[-1][0] == _utc("2026-12-06 02:00:00+01:00")
        assert (await _sums(hass, gas_id))[-1] == (_utc("2026-12-06 04:00:00+01:00"), pytest.approx(4.5))
        assert (await _sums(hass, low_id))[-1][1] == pytest.approx(0.5)
