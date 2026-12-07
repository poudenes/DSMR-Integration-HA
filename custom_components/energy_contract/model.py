"""Pure calculation model for the Energy Contract integration.

Nothing in this module depends on Home Assistant, so it can be unit tested in
isolation. The coordinator feeds it meter readings and dates.
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from typing import Any

from homeassistant.util import slugify

from .const import (
    CONF_ELEC_DELIVERY_LOW,
    CONF_ELEC_DELIVERY_NORMAL,
    CONF_ELEC_FIXED_MONTH,
    CONF_ELEC_GRID_DAY,
    CONF_ELEC_ODE,
    CONF_ELEC_TAX,
    CONF_ELEC_TAX_REDUCTION_DAY,
    CONF_GAS_DELIVERY,
    CONF_GAS_FIXED_MONTH,
    CONF_GAS_GRID_DAY,
    CONF_GAS_ODE,
    CONF_GAS_TAX,
    CONF_SOURCE_ELEC_LOW,
    CONF_SOURCE_ELEC_NORMAL,
    CONF_SOURCE_GAS,
    DOMAIN,
)

# Periods, cost buckets and consumption buckets.
PERIOD_DAY = "day"
PERIOD_MONTH = "month"
PERIOD_YEAR = "year"
PERIODS: tuple[str, ...] = (PERIOD_DAY, PERIOD_MONTH, PERIOD_YEAR)

COST_ELEC = "elec"
COST_GAS = "gas"
COST_FIXED = "fixed"
COST_KEYS: tuple[str, ...] = (COST_ELEC, COST_GAS, COST_FIXED)

METER_ELEC_NORMAL = "elec_normal"
METER_ELEC_LOW = "elec_low"
METER_GAS = "gas"
METER_KEYS: tuple[str, ...] = (METER_ELEC_NORMAL, METER_ELEC_LOW, METER_GAS)

# Which cost bucket a meter's consumption is booked on.
METER_COST_BUCKET: dict[str, str] = {
    METER_ELEC_NORMAL: COST_ELEC,
    METER_ELEC_LOW: COST_ELEC,
    METER_GAS: COST_GAS,
}


# ---------------------------------------------------------------------------
# Prices and fixed costs
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Prices:
    """Unit prices incl. VAT."""

    elec_normal: float  # EUR/kWh
    elec_low: float  # EUR/kWh
    gas: float  # EUR/m3

    def for_meter(self, meter: str) -> float:
        """Return the unit price for a meter key."""
        return {
            METER_ELEC_NORMAL: self.elec_normal,
            METER_ELEC_LOW: self.elec_low,
            METER_GAS: self.gas,
        }[meter]


def prices(tariffs: Mapping[str, float]) -> Prices:
    """Compute unit prices from the contract tariffs."""
    elec_common = tariffs[CONF_ELEC_TAX] + tariffs[CONF_ELEC_ODE]
    return Prices(
        elec_normal=round(tariffs[CONF_ELEC_DELIVERY_NORMAL] + elec_common, 6),
        elec_low=round(tariffs[CONF_ELEC_DELIVERY_LOW] + elec_common, 6),
        gas=round(
            tariffs[CONF_GAS_DELIVERY] + tariffs[CONF_GAS_TAX] + tariffs[CONF_GAS_ODE], 6
        ),
    )


def days_in_year(day: date) -> int:
    """Return 365 or 366."""
    return 366 if calendar.isleap(day.year) else 365


def fixed_day_split(tariffs: Mapping[str, float], day: date) -> tuple[float, float]:
    """Fixed costs for one calendar day as (electricity, gas).

    The energy tax reduction belongs to electricity, as on the annual bill, so the
    electricity part can be negative.
    """
    per_month = 12 / days_in_year(day)
    elec = (
        tariffs[CONF_ELEC_FIXED_MONTH] * per_month
        + tariffs[CONF_ELEC_GRID_DAY]
        + tariffs[CONF_ELEC_TAX_REDUCTION_DAY]
    )
    gas = tariffs[CONF_GAS_FIXED_MONTH] * per_month + tariffs[CONF_GAS_GRID_DAY]
    return elec, gas


def fixed_day(tariffs: Mapping[str, float], day: date) -> float:
    """Fixed costs for one calendar day (tax reduction is negative)."""
    return sum(fixed_day_split(tariffs, day))


# ---------------------------------------------------------------------------
# Meter deltas
# ---------------------------------------------------------------------------


class DeltaResult(StrEnum):
    """Outcome of evaluating a new meter reading."""

    COUNT = "count"  # valid positive (or zero) delta: book it
    SKIP = "skip"  # new value not numeric: keep the last valid value
    BASELINE = "baseline"  # no previous value: record as baseline
    NEGATIVE = "negative"  # meter reset/replacement: new baseline, ignore
    ABSURD = "absurd"  # implausible jump: new baseline, ignore


@dataclass(frozen=True)
class DeltaEvaluation:
    """Result of evaluate_delta."""

    result: DeltaResult
    reading: float | None  # value to remember as last valid reading
    delta: float = 0.0  # amount to book (only for COUNT)


def parse_reading(value: Any) -> float | None:
    """Parse a state value to float, or None when not numeric."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):  # NaN / inf
        return None
    return number


def evaluate_delta(
    previous: float | None, new_value: Any, max_delta: float
) -> DeltaEvaluation:
    """Decide what to do with a new meter reading."""
    reading = parse_reading(new_value)
    if reading is None:
        return DeltaEvaluation(DeltaResult.SKIP, previous)
    if previous is None:
        return DeltaEvaluation(DeltaResult.BASELINE, reading)
    delta = reading - previous
    if delta < 0:
        return DeltaEvaluation(DeltaResult.NEGATIVE, reading)
    if delta > max_delta:
        return DeltaEvaluation(DeltaResult.ABSURD, reading)
    return DeltaEvaluation(DeltaResult.COUNT, reading, delta)


# ---------------------------------------------------------------------------
# Period totals and contract state
# ---------------------------------------------------------------------------


def period_start(period: str, day: date) -> date:
    """First day of the period containing ``day``."""
    if period == PERIOD_DAY:
        return day
    if period == PERIOD_MONTH:
        return day.replace(day=1)
    return date(day.year, 1, 1)


def _zero(keys: tuple[str, ...]) -> dict[str, float]:
    return dict.fromkeys(keys, 0.0)


@dataclass
class PeriodTotals:
    """Running totals for one period (day, month or year)."""

    start: date
    cost: dict[str, float] = field(default_factory=lambda: _zero(COST_KEYS))
    consumption: dict[str, float] = field(default_factory=lambda: _zero(METER_KEYS))
    previous: dict[str, Any] | None = None

    @property
    def total(self) -> float:
        """Total cost of the period."""
        return sum(self.cost.values())

    def snapshot(self) -> dict[str, Any]:
        """Serializable summary, used as ``previous`` after a reset."""
        return {
            "start": self.start.isoformat(),
            "cost": dict(self.cost),
            "total": self.total,
            "consumption": dict(self.consumption),
        }

    def reset(self, new_start: date) -> None:
        """Move current totals to ``previous`` and start a new period."""
        self.previous = self.snapshot()
        self.start = new_start
        self.cost = _zero(COST_KEYS)
        self.consumption = _zero(METER_KEYS)

    def to_dict(self) -> dict[str, Any]:
        """Serialize for storage."""
        return {
            "start": self.start.isoformat(),
            "cost": dict(self.cost),
            "consumption": dict(self.consumption),
            "previous": self.previous,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PeriodTotals:
        """Deserialize from storage (tolerates missing keys)."""
        return cls(
            start=date.fromisoformat(data["start"]),
            cost={**_zero(COST_KEYS), **data.get("cost", {})},
            consumption={**_zero(METER_KEYS), **data.get("consumption", {})},
            previous=data.get("previous"),
        )


@dataclass
class ContractState:
    """Everything that must survive a restart."""

    readings: dict[str, float | None] = field(
        default_factory=lambda: dict.fromkeys(METER_KEYS)
    )
    # Source entity_id per meter the readings belong to.
    sources: dict[str, str | None] = field(
        default_factory=lambda: dict.fromkeys(METER_KEYS)
    )
    periods: dict[str, PeriodTotals] = field(default_factory=dict)
    # Last day whose fixed costs have been booked; None = never initialized.
    fixed_booked_through: date | None = None
    # Imported history added to the current periods (the part before the
    # integration measured itself): period -> {"start", "cost", "consumption"}.
    imported: dict[str, dict[str, Any]] = field(default_factory=dict)

    def ensure_day(self, today: date, tariffs: Mapping[str, float]) -> list[date]:
        """Bring periods up to ``today``.

        For every day not yet processed: reset the periods that have ended and
        book that day's fixed costs (full day amount, booked at 00:00).
        Returns the days that were processed (empty if already up to date).
        """
        if self.fixed_booked_through is None:
            self.periods = {p: PeriodTotals(start=period_start(p, today)) for p in PERIODS}
            self._book_fixed(today, tariffs)
            self.fixed_booked_through = today
            return [today]

        processed: list[date] = []
        day = self.fixed_booked_through + timedelta(days=1)
        while day <= today:
            for period, totals in self.periods.items():
                start = period_start(period, day)
                if totals.start != start:
                    totals.reset(start)
            self._book_fixed(day, tariffs)
            self.fixed_booked_through = day
            processed.append(day)
            day += timedelta(days=1)
        return processed

    def _book_fixed(self, day: date, tariffs: Mapping[str, float]) -> None:
        amount = fixed_day(tariffs, day)
        for totals in self.periods.values():
            totals.cost[COST_FIXED] += amount

    def book_consumption(self, meter: str, delta: float, unit_price: float) -> None:
        """Add consumption and its cost to every period."""
        bucket = METER_COST_BUCKET[meter]
        cost = delta * unit_price
        for totals in self.periods.values():
            totals.consumption[meter] += delta
            totals.cost[bucket] += cost

    def set_imported(self, values: Mapping[str, Mapping[str, Any]]) -> bool:
        """Replace the imported part of the current periods. True if anything changed.

        ``values`` holds per period the start it belongs to and the amounts. The
        previous contribution is taken out first, so applying again never counts
        twice; an entry for a period that has rolled over since is ignored.
        """
        changed = False
        for period, totals in self.periods.items():
            start = totals.start.isoformat()
            old = self.imported.get(period)
            new = values.get(period)
            if new is not None and new.get("start") != start:
                new = None
            if old is not None and old.get("start") != start:
                old = None
                self.imported.pop(period, None)
            if old == new:
                continue
            for record, sign in ((old, -1.0), (new, 1.0)):
                if record is None:
                    continue
                for key, amount in record.get("cost", {}).items():
                    totals.cost[key] = totals.cost.get(key, 0.0) + sign * amount
                for key, amount in record.get("consumption", {}).items():
                    totals.consumption[key] = totals.consumption.get(key, 0.0) + sign * amount
            if new is None:
                self.imported.pop(period, None)
            else:
                self.imported[period] = {
                    "start": start,
                    "cost": dict(new.get("cost", {})),
                    "consumption": dict(new.get("consumption", {})),
                }
            changed = True
        return changed

    def reset_period(self, period: str, today: date) -> None:
        """Manually reset one period (debug / service)."""
        self.periods[period].reset(period_start(period, today))

    def set_sources(self, sources: Mapping[str, str]) -> list[str]:
        """Record the source entity per meter.

        When a meter's source changed (e.g. DSMR Reader -> native DSMR), its last
        reading belongs to another sensor, so it is cleared and the next value
        becomes the new baseline. Returns the meters whose source changed.
        """
        changed = [
            meter
            for meter, entity_id in sources.items()
            if self.sources.get(meter) not in (None, entity_id)
        ]
        for meter in changed:
            self.readings[meter] = None
        self.sources.update(sources)
        return changed

    def to_dict(self) -> dict[str, Any]:
        """Serialize for storage."""
        return {
            "readings": dict(self.readings),
            "sources": dict(self.sources),
            "periods": {p: t.to_dict() for p, t in self.periods.items()},
            "fixed_booked_through": (
                self.fixed_booked_through.isoformat() if self.fixed_booked_through else None
            ),
            "imported": {p: dict(v) for p, v in self.imported.items()},
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ContractState:
        """Deserialize from storage."""
        booked = data.get("fixed_booked_through")
        periods = {
            p: PeriodTotals.from_dict(t)
            for p, t in data.get("periods", {}).items()
            if p in PERIODS
        }
        if set(periods) != set(PERIODS):
            # Incomplete/corrupt storage: start over (readings are kept).
            periods, booked = {}, None
        imported = data.get("imported", {}) if periods else {}
        return cls(
            readings={**dict.fromkeys(METER_KEYS), **data.get("readings", {})},
            sources={**dict.fromkeys(METER_KEYS), **data.get("sources", {})},
            periods=periods,
            fixed_booked_through=date.fromisoformat(booked) if booked else None,
            imported={p: dict(v) for p, v in imported.items() if p in PERIODS},
        )


# ---------------------------------------------------------------------------
# Consumption history (external statistics filled by the DSMR Reader import)
# ---------------------------------------------------------------------------

# meter -> (source option, DSMR Reader field, unit, unit class, object id)
USAGE_METERS: dict[str, tuple[str, str, str, str, str]] = {
    METER_ELEC_NORMAL: (CONF_SOURCE_ELEC_NORMAL, "electricity2", "kWh", "energy", "verbruik_stroom_normaal"),
    METER_ELEC_LOW: (CONF_SOURCE_ELEC_LOW, "electricity1", "kWh", "energy", "verbruik_stroom_dal"),
    METER_GAS: (CONF_SOURCE_GAS, "gas", "m³", "volume", "verbruik_gas"),
}


def history_statistic_id(entry_slug: str, meter: str) -> str:
    """External statistic id holding the imported consumption history of one meter."""
    return f"{DOMAIN}:{slugify(entry_slug)}_{USAGE_METERS[meter][4]}"
