"""Tests for the pure calculation model."""

from __future__ import annotations

from datetime import date
import json

import pytest

from custom_components.energy_contract.model import (
    METER_ELEC_LOW,
    METER_ELEC_NORMAL,
    METER_GAS,
    ContractState,
    DeltaEvaluation,
    DeltaResult,
    evaluate_delta,
    fixed_day,
    fixed_day_split,
    prices,
)

from .conftest import FIXED_DAY_365, PRICE_GAS, PRICE_LOW, PRICE_NORMAL, TARIFFS


def test_prices() -> None:
    """Unit prices match the spec."""
    p = prices(TARIFFS)
    assert (p.elec_normal, p.elec_low, p.gas) == (PRICE_NORMAL, PRICE_LOW, PRICE_GAS)
    assert p.for_meter(METER_ELEC_LOW) == PRICE_LOW


def test_fixed_day_regular_and_leap_year() -> None:
    """≈ € 0,7562 per day; a little less in a leap year (monthly costs spread over 366 days)."""
    regular = fixed_day(TARIFFS, date(2026, 12, 6))
    leap = fixed_day(TARIFFS, date(2028, 1, 1))
    assert regular == pytest.approx(FIXED_DAY_365, abs=1e-6)
    expected_leap = (9.499710 + 8.499040) * 12 / 366 + 1.248599 - 1.740245 + 0.656062
    assert leap == pytest.approx(expected_leap)
    assert leap < regular


def test_fixed_day_split_puts_reduction_on_electricity() -> None:
    """Electricity carries the tax reduction (negative here); both parts add up to the total."""
    elec, gas = fixed_day_split(TARIFFS, date(2026, 12, 6))
    assert elec == pytest.approx(9.499710 * 12 / 365 + 1.248599 - 1.740245)
    assert gas == pytest.approx(8.499040 * 12 / 365 + 0.656062)
    assert elec < 0 < gas
    assert elec + gas == pytest.approx(FIXED_DAY_365, abs=1e-6)


def test_fixed_day_without_reduction_is_about_2_50() -> None:
    """Spec: without the tax reduction ≈ € 2,50."""
    assert fixed_day({**TARIFFS, "elec_tax_reduction_day": 0.0}, date(2026, 6, 1)) == pytest.approx(
        2.4964, abs=1e-4
    )


@pytest.mark.parametrize(
    ("previous", "new", "expected"),
    [
        (None, "100", DeltaEvaluation(DeltaResult.BASELINE, 100.0)),
        (100.0, "100.5", DeltaEvaluation(DeltaResult.COUNT, 100.5, 0.5)),
        (100.0, "100", DeltaEvaluation(DeltaResult.COUNT, 100.0, 0.0)),
        (100.0, "unavailable", DeltaEvaluation(DeltaResult.SKIP, 100.0)),
        (100.0, "unknown", DeltaEvaluation(DeltaResult.SKIP, 100.0)),
        (100.0, None, DeltaEvaluation(DeltaResult.SKIP, 100.0)),
        (100.0, "nan", DeltaEvaluation(DeltaResult.SKIP, 100.0)),
        (100.0, "90", DeltaEvaluation(DeltaResult.NEGATIVE, 90.0)),
        (100.0, "151", DeltaEvaluation(DeltaResult.ABSURD, 151.0)),
        (100.0, "150", DeltaEvaluation(DeltaResult.COUNT, 150.0, 50.0)),
    ],
)
def test_evaluate_delta(previous, new, expected) -> None:
    """All delta outcomes."""
    result = evaluate_delta(previous, new, 50.0)
    assert result.result is expected.result
    assert result.reading == expected.reading
    assert result.delta == pytest.approx(expected.delta)


def test_ensure_day_initial_and_idempotent() -> None:
    """First call initializes and books today's fixed costs once."""
    state = ContractState()
    assert state.ensure_day(date(2026, 12, 6), TARIFFS) == [date(2026, 12, 6)]
    assert state.ensure_day(date(2026, 12, 6), TARIFFS) == []
    for totals in state.periods.values():
        assert totals.cost["fixed"] == pytest.approx(FIXED_DAY_365, abs=1e-6)
    assert state.periods["month"].start == date(2026, 12, 1)
    assert state.periods["year"].start == date(2026, 1, 1)


def test_book_consumption() -> None:
    """Consumption is booked on every period with the right price."""
    state = ContractState()
    state.ensure_day(date(2026, 12, 6), TARIFFS)
    state.book_consumption(METER_ELEC_NORMAL, 2.0, PRICE_NORMAL)
    state.book_consumption(METER_GAS, 1.0, PRICE_GAS)
    for totals in state.periods.values():
        assert totals.cost["elec"] == pytest.approx(2 * PRICE_NORMAL)
        assert totals.cost["gas"] == pytest.approx(PRICE_GAS)
        assert totals.consumption[METER_ELEC_NORMAL] == 2.0
        assert totals.total == pytest.approx(2 * PRICE_NORMAL + PRICE_GAS + FIXED_DAY_365, abs=1e-6)


def test_day_month_year_rollover_with_missed_days() -> None:
    """HA off from 30 Dec to 2 Jan: three days caught up, month and year reset."""
    state = ContractState()
    state.ensure_day(date(2026, 12, 30), TARIFFS)
    state.book_consumption(METER_ELEC_NORMAL, 2.0, PRICE_NORMAL)

    processed = state.ensure_day(date(2027, 1, 2), TARIFFS)
    assert processed == [date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2)]

    day, month, year = (state.periods[p] for p in ("day", "month", "year"))
    fixed_2027 = fixed_day(TARIFFS, date(2027, 1, 1))
    assert day.start == date(2027, 1, 2)
    assert day.cost["fixed"] == pytest.approx(fixed_2027)
    assert month.start == year.start == date(2027, 1, 1)
    assert month.cost["fixed"] == pytest.approx(2 * fixed_2027)
    assert month.cost["elec"] == 0.0

    # December: 30 + 31 booked before the month reset.
    assert month.previous["start"] == "2026-12-01"
    assert month.previous["cost"]["fixed"] == pytest.approx(2 * FIXED_DAY_365, abs=1e-6)
    assert month.previous["consumption"][METER_ELEC_NORMAL] == 2.0
    assert year.previous["start"] == "2026-01-01"
    # Day previous = 1 January (the last day before 2 January).
    assert day.previous["start"] == "2027-01-01"


def test_reset_period() -> None:
    """Manual reset moves the totals to previous."""
    state = ContractState()
    state.ensure_day(date(2026, 12, 6), TARIFFS)
    state.reset_period("month", date(2026, 12, 6))
    assert state.periods["month"].cost["fixed"] == 0.0
    assert state.periods["month"].previous["cost"]["fixed"] == pytest.approx(FIXED_DAY_365, abs=1e-6)


def test_set_sources_resets_only_changed_meter() -> None:
    """Switching DSMR Reader -> native DSMR makes the next value a new baseline."""
    state = ContractState()
    state.readings.update({METER_ELEC_NORMAL: 100.0, METER_ELEC_LOW: 50.0, METER_GAS: 10.0})
    first = {METER_ELEC_NORMAL: "sensor.a", METER_ELEC_LOW: "sensor.b", METER_GAS: "sensor.g"}
    assert state.set_sources(first) == []
    assert state.readings[METER_ELEC_NORMAL] == 100.0

    assert state.set_sources({**first, METER_ELEC_NORMAL: "sensor.native"}) == [METER_ELEC_NORMAL]
    assert state.readings[METER_ELEC_NORMAL] is None
    assert state.readings[METER_ELEC_LOW] == 50.0


def test_storage_round_trip() -> None:
    """to_dict/from_dict survives JSON."""
    state = ContractState()
    state.ensure_day(date(2026, 12, 30), TARIFFS)
    state.book_consumption(METER_GAS, 1.5, PRICE_GAS)
    state.ensure_day(date(2027, 1, 2), TARIFFS)
    state.set_sources({METER_ELEC_NORMAL: "sensor.a"})
    restored = ContractState.from_dict(json.loads(json.dumps(state.to_dict())))
    assert restored.to_dict() == state.to_dict()


def test_corrupt_storage_starts_over() -> None:
    """Missing periods -> re-initialize (readings kept)."""
    restored = ContractState.from_dict(
        {"fixed_booked_through": "2026-01-01", "readings": {METER_GAS: 5.0}}
    )
    assert restored.fixed_booked_through is None
    assert restored.readings[METER_GAS] == 5.0


def test_set_imported_replaces_and_survives_rollover() -> None:
    """Imported history is added once, replaced on re-apply, dropped after a rollover."""
    state = ContractState()
    state.ensure_day(date(2026, 12, 6), TARIFFS)
    base = state.periods["month"].cost["elec"]
    month = {"start": "2026-12-01", "cost": {"elec": 10.0}, "consumption": {METER_ELEC_LOW: 4.0}}
    year = {"start": "2026-01-01", "cost": {"elec": 100.0}, "consumption": {}}

    assert state.set_imported({"month": month, "year": year})
    assert state.periods["month"].cost["elec"] == pytest.approx(base + 10.0)
    assert state.periods["month"].consumption[METER_ELEC_LOW] == pytest.approx(4.0)
    assert state.periods["year"].cost["elec"] == pytest.approx(base + 100.0)
    # Same values again: nothing changes, nothing is counted twice.
    assert not state.set_imported({"month": month, "year": year})
    assert state.periods["month"].cost["elec"] == pytest.approx(base + 10.0)
    # New values replace the old ones; a period missing from the new values is taken out.
    assert state.set_imported({"month": {**month, "cost": {"elec": 12.0}}})
    assert state.periods["month"].cost["elec"] == pytest.approx(base + 12.0)
    assert state.periods["year"].cost["elec"] == pytest.approx(base)
    # Values for another period start (stale) are ignored.
    assert not state.set_imported({"month": {**month, "cost": {"elec": 12.0}}, "year": {**year, "start": "2025-01-01"}})

    state.ensure_day(date(2027, 1, 1), TARIFFS)
    assert state.periods["month"].previous["cost"]["elec"] == pytest.approx(base + 12.0)
    # After the rollover the old record no longer applies and is not subtracted.
    assert not state.set_imported({})
    assert state.periods["month"].cost["elec"] == 0.0
    restored = ContractState.from_dict(json.loads(json.dumps(state.to_dict())))
    assert restored.to_dict() == state.to_dict()
