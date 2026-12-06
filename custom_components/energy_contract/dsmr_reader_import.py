"""Import DSMR Reader history as long-term statistics of the cost sensors.

Data source: DSMR Reader REST API v2 (``/api/v2/statistics/hour`` and ``/day``).
- Hour statistics hold consumption only (``electricity1`` = low/dal,
  ``electricity2`` = normal, ``gas``); costs exist per day only.
- Cost mode "recalculate" (default): from the contract start date, hourly
  consumption x the tariff valid at that moment, plus the fixed costs per day
  at 00:00. Before the start date DSMR Reader's day costs are used.
- Cost mode "dsmr_reader": DSMR Reader's day costs everywhere.
- DSMR Reader day costs are spread over the hours by consumption share; the
  fixed costs are booked at 00:00 (same as the live integration).

The import runs up to the first hour the integration measured itself; the
existing statistics from that hour on are shifted (async_adjust_statistics)
so the sums connect without a jump. The applied shift is stored, which makes
re-running the import idempotent.

Consumption (kWh normal/low, m³ gas) goes into external statistics of the
integration (``energy_contract:<contract>_verbruik_*``), up to the first hour
the current meter entity has statistics of its own. They are cleared and
rewritten on every run, so re-running is idempotent; the card adds them to the
meter's own statistics. Hours taken over from an old source sensor (see
usage_takeover) are kept: the import only rewrites the part before them.

The API key is only used for the requests: it is never stored or logged.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import logging
from typing import Any

import aiohttp

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import CONF_START_DATE, CONF_TARIFF_HISTORY, DOMAIN, TARIFF_KEYS
from .model import (
    COST_ELEC,
    COST_FIXED,
    COST_GAS,
    METER_KEYS,
    PERIOD_DAY,
    PERIOD_MONTH,
    PERIOD_YEAR,
    PERIODS,
    USAGE_METERS,
    fixed_day,
    history_statistic_id,
    period_start,
    prices,
)

_LOGGER = logging.getLogger(__name__)

COST_MODE_RECALCULATE = "recalculate"
COST_MODE_DSMR_READER = "dsmr_reader"
COST_MODES = (COST_MODE_RECALCULATE, COST_MODE_DSMR_READER)

DEFAULT_URL = "http://0826754b-dsmr-reader"
PAGE_SIZE = 1000
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=60)

COST_TOTAL = "total"
COST_BUCKETS = (COST_ELEC, COST_GAS, COST_FIXED, COST_TOTAL)

STORAGE_VERSION = 1


class DsmrReaderError(Exception):
    """Import error; ``reason`` is a translation key."""

    def __init__(self, reason: str, detail: str | None = None) -> None:
        """Initialize."""
        super().__init__(detail or reason)
        self.reason = reason


# ---------------------------------------------------------------------------
# API client
# ---------------------------------------------------------------------------


class DsmrReaderClient:
    """Minimal DSMR Reader API v2 client (read-only)."""

    def __init__(self, session: aiohttp.ClientSession, url: str, api_key: str) -> None:
        """Initialize the client."""
        self._session = session
        self._base = url.rstrip("/")
        self._headers = {"X-AUTHKEY": api_key, "Accept": "application/json"}

    async def _get(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        try:
            async with self._session.get(
                f"{self._base}{path}",
                params=params,
                headers=self._headers,
                timeout=REQUEST_TIMEOUT,
            ) as resp:
                if resp.status in (401, 403):
                    detail = ""
                    try:
                        detail = str((await resp.json()).get("detail", ""))
                    except (aiohttp.ContentTypeError, ValueError):
                        pass
                    if "disabled" in detail.lower():
                        raise DsmrReaderError("api_disabled", detail)
                    raise DsmrReaderError("invalid_auth", detail)
                if resp.status != 200:
                    raise DsmrReaderError("unknown", f"HTTP {resp.status} for {path}")
                return await resp.json()
        except DsmrReaderError:
            raise
        except (aiohttp.ClientError, TimeoutError) as err:
            raise DsmrReaderError("cannot_connect", str(err)) from err
        except ValueError as err:  # invalid JSON
            raise DsmrReaderError("unknown", f"Invalid response for {path}") from err

    async def async_validate(self) -> str:
        """Check reachability, API enabled and key; return the DSMR Reader version."""
        data = await self._get("/api/v2/application/version")
        return str(data.get("version", "?")) if isinstance(data, dict) else "?"

    async def _paginate(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        # Do not follow "next": behind Ingress it points to the ingress path.
        rows: list[dict[str, Any]] = []
        offset = 0
        while True:
            page = await self._get(path, {**params, "limit": PAGE_SIZE, "offset": offset})
            results = page.get("results", []) if isinstance(page, dict) else []
            rows.extend(results)
            offset += len(results)
            if not results or offset >= int(page.get("count", 0)):
                return rows

    async def async_hours(self, start: date | None, end: datetime) -> list[dict[str, Any]]:
        """Hour statistics with hour_start in [start, end) (end exclusive)."""
        params: dict[str, Any] = {"ordering": "hour_start"}
        if start:
            params["hour_start__gte"] = f"{start.isoformat()} 00:00:00"
        # Filter values are local time "Y-m-d HH:MM:SS"; exclusive end handled below.
        params["hour_start__lte"] = dt_util.as_local(end).strftime("%Y-%m-%d %H:%M:%S")
        rows = await self._paginate("/api/v2/statistics/hour", params)
        return [r for r in rows if _parse_dt(r["hour_start"]) < end]

    async def async_days(self, start: date | None, end: date) -> list[dict[str, Any]]:
        """Day statistics with day in [start, end]."""
        params: dict[str, Any] = {"ordering": "day", "day__lte": end.isoformat()}
        if start:
            params["day__gte"] = start.isoformat()
        return await self._paginate("/api/v2/statistics/day", params)


# ---------------------------------------------------------------------------
# Building the hourly cost series (pure, testable)
# ---------------------------------------------------------------------------


def _num(value: Any) -> float:
    try:
        return float(Decimal(str(value)))
    except (InvalidOperation, ValueError, TypeError):
        return 0.0


def _parse_dt(value: str) -> datetime:
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        raise DsmrReaderError("unknown", f"Invalid timestamp {value!r}")
    return dt_util.as_utc(parsed)


def _local_midnight_utc(day: date) -> datetime:
    return dt_util.as_utc(dt_util.start_of_local_day(day))


def tariffs_at(
    history: list[Mapping[str, Any]], moment: datetime, fallback: Mapping[str, float]
) -> Mapping[str, float]:
    """Tariffs valid at ``moment`` according to the tariff history."""
    best: tuple[datetime, Mapping[str, float]] | None = None
    for line in history:
        raw = str(line.get("valid_from", ""))
        if len(raw) == 10:
            valid_from = _local_midnight_utc(date.fromisoformat(raw))
        elif (parsed := dt_util.parse_datetime(raw)) is not None:
            valid_from = dt_util.as_utc(parsed)
        else:
            continue
        if valid_from <= moment and (best is None or valid_from >= best[0]):
            best = (valid_from, line["values"])
    if best is None:
        # Moment before the first history line: use the oldest known values.
        return history[0]["values"] if history else fallback
    return best[1]


@dataclass
class HourCost:
    """Costs booked in one hour (UTC start)."""

    start: datetime
    cost: dict[str, float] = field(default_factory=lambda: dict.fromkeys(COST_BUCKETS[:3], 0.0))


@dataclass
class ImportPlan:
    """Result of building the series."""

    hours: list[HourCost]
    hour_rows: int
    first_day: date | None
    last_day: date | None
    usage: dict[str, float] = field(default_factory=dict)

    @property
    def total(self) -> float:
        """Total imported cost."""
        return sum(sum(h.cost.values()) for h in self.hours)


def build_hourly_costs(
    hour_rows: list[dict[str, Any]],
    day_rows: list[dict[str, Any]],
    *,
    cost_mode: str,
    contract_start: date,
    boundary: datetime,
    tariff_history: list[Mapping[str, Any]],
    current_tariffs: Mapping[str, float],
) -> ImportPlan:
    """Turn DSMR Reader hour/day statistics into hourly costs before ``boundary``."""
    # Consumption per hour, grouped by local day.
    by_day: dict[date, list[tuple[datetime, float, float, float]]] = defaultdict(list)
    for row in hour_rows:
        start = _parse_dt(row["hour_start"])
        if start >= boundary:
            continue
        by_day[dt_util.as_local(start).date()].append(
            (start, _num(row["electricity1"]), _num(row["electricity2"]), _num(row["gas"]))
        )
    days_stats = {date.fromisoformat(r["day"]): r for r in day_rows}

    # Days that only have day statistics: book the day consumption at 00:00.
    for day, row in days_stats.items():
        midnight = _local_midnight_utc(day)
        if day not in by_day and midnight < boundary:
            by_day[day].append(
                (midnight, _num(row["electricity1"]), _num(row["electricity2"]), _num(row["gas"]))
            )

    recalc_from = contract_start if cost_mode == COST_MODE_RECALCULATE else None
    boundary_day = dt_util.as_local(boundary).date()
    # Recalculated fixed costs are real every calendar day, even without data.
    if recalc_from is not None:
        day = recalc_from
        while day <= boundary_day:
            if _local_midnight_utc(day) < boundary:
                by_day.setdefault(day, [])
            day += timedelta(days=1)

    hours: dict[datetime, HourCost] = {}

    def slot(start: datetime) -> HourCost:
        if start not in hours:
            hours[start] = HourCost(start)
        return hours[start]

    for day in sorted(by_day):
        rows = by_day[day]
        midnight = _local_midnight_utc(day)
        if recalc_from is not None and day >= recalc_from:
            for start, low, normal, gas in rows:
                p = prices(tariffs_at(tariff_history, start, current_tariffs))
                h = slot(start)
                h.cost[COST_ELEC] += low * p.elec_low + normal * p.elec_normal
                h.cost[COST_GAS] += gas * p.gas
            if midnight < boundary:
                t = tariffs_at(tariff_history, midnight, current_tariffs)
                slot(midnight).cost[COST_FIXED] += fixed_day(t, day)
            continue

        stats = days_stats.get(day)
        if stats is None:
            continue  # no DSMR Reader costs for this day (not aggregated yet)
        totals = [sum(r[i] for r in rows) for i in (1, 2, 3)]
        for i, (cost_key, bucket) in enumerate(
            (("electricity1_cost", COST_ELEC), ("electricity2_cost", COST_ELEC), ("gas_cost", COST_GAS)),
            start=1,
        ):
            day_cost = _num(stats.get(cost_key))
            if not day_cost:
                continue
            if totals[i - 1] > 0:
                for row in rows:
                    slot(row[0]).cost[bucket] += day_cost * row[i] / totals[i - 1]
            else:
                slot(midnight).cost[bucket] += day_cost
        if fixed := _num(stats.get("fixed_cost")):
            slot(midnight).cost[COST_FIXED] += fixed

    ordered = [hours[k] for k in sorted(hours)]
    all_days = sorted(by_day)
    return ImportPlan(
        hours=ordered,
        hour_rows=len(hour_rows),
        first_day=all_days[0] if all_days else None,
        last_day=all_days[-1] if all_days else None,
    )


def build_hourly_usage(
    hour_rows: list[dict[str, Any]],
    day_rows: list[dict[str, Any]],
    field_name: str,
    boundary: datetime,
) -> list[tuple[datetime, float]]:
    """Consumption per hour before ``boundary``; days without hour data at 00:00."""
    values: dict[datetime, float] = defaultdict(float)
    hour_days: set[date] = set()
    for row in hour_rows:
        start = _parse_dt(row["hour_start"])
        hour_days.add(dt_util.as_local(start).date())
        if start < boundary:
            values[start] += _num(row.get(field_name))
    for row in day_rows:
        day = date.fromisoformat(row["day"])
        midnight = _local_midnight_utc(day)
        if day not in hour_days and midnight < boundary:
            values[midnight] += _num(row.get(field_name))
    return sorted(values.items())


def usage_statistic_rows(points: list[tuple[datetime, float]]) -> list[dict[str, Any]]:
    """StatisticData rows (running total as state and sum) for one meter."""
    rows: list[dict[str, Any]] = []
    running = 0.0
    for start, value in points:
        running += value
        rows.append({"start": start, "state": round(running, 3), "sum": round(running, 3)})
    return rows


def statistic_rows(plan: ImportPlan, bucket: str, period: str) -> Iterator[dict[str, Any]]:
    """StatisticData rows (state, sum, last_reset) for one cost sensor."""
    running = 0.0
    period_value = 0.0
    current_start: date | None = None
    for hour in plan.hours:
        amount = sum(hour.cost.values()) if bucket == COST_TOTAL else hour.cost[bucket]
        local_day = dt_util.as_local(hour.start).date()
        start = period_start(period, local_day)
        if start != current_start:
            current_start = start
            period_value = 0.0
        running += amount
        period_value += amount
        yield {
            "start": hour.start,
            "state": round(period_value, 6),
            "sum": round(running, 6),
            "last_reset": _local_midnight_utc(start),
        }


# ---------------------------------------------------------------------------
# Writing statistics
# ---------------------------------------------------------------------------


def cost_statistic_ids(hass: HomeAssistant, entry: ConfigEntry) -> dict[tuple[str, str], str]:
    """(bucket, period) -> entity_id of the cost sensors (honours renamed entity_ids)."""
    registry = er.async_get(hass)
    ids: dict[tuple[str, str], str] = {}
    for bucket in COST_BUCKETS:
        for period in PERIODS:
            entity_id = registry.async_get_entity_id(
                "sensor", DOMAIN, f"{entry.entry_id}_cost_{bucket}_{period}"
            )
            if entity_id:
                ids[(bucket, period)] = entity_id
    return ids


def _store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.import")


async def async_remove_import_storage(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the import bookkeeping of a removed entry."""
    await _store(hass, entry_id).async_remove()


async def _first_own_hour(hass: HomeAssistant, statistic_ids: set[str]) -> datetime | None:
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415
    from homeassistant.components.recorder.statistics import statistics_during_period  # noqa: PLC0415

    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        dt_util.utcnow() - timedelta(days=3650),
        None,
        statistic_ids,
        "hour",
        None,
        {"sum"},
    )
    starts = [
        dt_util.utc_from_timestamp(r["start"]) if isinstance(r["start"], (int, float)) else r["start"]
        for series in rows.values()
        for r in series[:1]
    ]
    return min(starts) if starts else None


async def async_run_import(
    hass: HomeAssistant,
    entry: ConfigEntry,
    *,
    url: str,
    api_key: str,
    from_date: date | None,
    cost_mode: str,
) -> ImportPlan:
    """Fetch, build and write the statistics. Raises DsmrReaderError."""
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415
    from homeassistant.components.recorder.models import StatisticMeanType  # noqa: PLC0415
    from homeassistant.components.recorder.statistics import async_import_statistics  # noqa: PLC0415

    statistic_ids = cost_statistic_ids(hass, entry)
    if not statistic_ids:
        raise DsmrReaderError("no_entities")

    store = _store(hass, entry.entry_id)
    bookkeeping = await store.async_load() or {}

    # Boundary: first hour the integration measured itself (fixed after the first import).
    if raw := bookkeeping.get("boundary"):
        boundary = _parse_dt(raw)
    else:
        boundary = await _first_own_hour(hass, set(statistic_ids.values())) or dt_util.utcnow().replace(
            minute=0, second=0, microsecond=0
        )

    # Consumption: up to the first hour the current meter has statistics of its own,
    # or up to the hours taken over from an old source (those are kept).
    now_hour = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    takeover = {m: _parse_dt(v) for m, v in bookkeeping.get("takeover", {}).items()}
    usage_boundaries: dict[str, datetime] = {}
    for meter in METER_KEYS:
        if source := entry.options.get(USAGE_METERS[meter][0]):
            usage_boundaries[meter] = await _first_own_hour(hass, {source}) or now_hour
            if meter in takeover:
                usage_boundaries[meter] = min(usage_boundaries[meter], takeover[meter])
    fetch_until = max([boundary, *usage_boundaries.values()])

    client = DsmrReaderClient(async_get_clientsession(hass), url, api_key)
    await client.async_validate()
    hour_rows = await client.async_hours(from_date, fetch_until)
    day_rows = await client.async_days(from_date, dt_util.as_local(fetch_until).date())

    options = entry.options
    current = {k: float(options[k]) for k in TARIFF_KEYS}
    plan = build_hourly_costs(
        hour_rows,
        day_rows,
        cost_mode=cost_mode,
        contract_start=date.fromisoformat(options[CONF_START_DATE]),
        boundary=boundary,
        tariff_history=list(options.get(CONF_TARIFF_HISTORY, [])),
        current_tariffs=current,
    )
    if not plan.hours:
        raise DsmrReaderError("no_data")

    recorder = get_instance(hass)
    applied: dict[str, float] = dict(bookkeeping.get("applied", {}))
    for (bucket, period), statistic_id in statistic_ids.items():
        rows = list(statistic_rows(plan, bucket, period))
        metadata = {
            "has_sum": True,
            "mean_type": StatisticMeanType.NONE,
            "name": None,
            "source": "recorder",
            "statistic_id": statistic_id,
            "unit_class": None,
            "unit_of_measurement": "EUR",
        }
        async_import_statistics(hass, metadata, rows)  # type: ignore[arg-type]

        # Shift the integration's own statistics so they continue from the import.
        imported_sum = rows[-1]["sum"]
        adjustment = imported_sum - applied.get(statistic_id, 0.0)
        if abs(adjustment) > 1e-9:
            recorder.async_adjust_statistics(statistic_id, boundary, adjustment, "EUR")
        applied[statistic_id] = imported_sum
        await recorder.async_block_till_done()

    plan.usage = await _async_import_usage(
        hass, entry, hour_rows, day_rows, usage_boundaries, takeover
    )

    await store.async_save({**bookkeeping, "boundary": boundary.isoformat(), "applied": applied})
    _LOGGER.info(
        "%s: imported %d hours (%s – %s), %.2f EUR, mode %s",
        entry.title,
        len(plan.hours),
        plan.first_day,
        plan.last_day,
        plan.total,
        cost_mode,
    )
    return plan


def history_statistic_ids(entry: ConfigEntry) -> list[str]:
    """All consumption history statistic ids of an entry."""
    slug = entry.unique_id or entry.title
    return [history_statistic_id(slug, meter) for meter in METER_KEYS]


async def async_imported_offsets(
    hass: HomeAssistant, entry: ConfigEntry, period_starts: Mapping[str, date]
) -> dict[str, dict[str, Any]]:
    """Imported costs and consumption inside each current period.

    That is the part from the period start up to the import boundary (the first
    hour the integration measured itself), which the live totals do not hold.
    The fixed costs of the boundary day are left out: the integration books
    those itself when it starts.
    """
    if "recorder" not in hass.config.components:
        return {}
    bookkeeping = await _store(hass, entry.entry_id).async_load() or {}
    if not (raw := bookkeeping.get("boundary")):
        return {}
    boundary = _parse_dt(raw)
    boundary_midnight = _local_midnight_utc(dt_util.as_local(boundary).date())

    from homeassistant.components.recorder import get_instance  # noqa: PLC0415
    from homeassistant.components.recorder.statistics import statistic_during_period  # noqa: PLC0415

    recorder = get_instance(hass)
    units = {"energy": "kWh", "volume": "m³"}

    async def change(statistic_id: str, start: datetime, end: datetime) -> float:
        if end <= start:
            return 0.0
        result = await recorder.async_add_executor_job(
            statistic_during_period, hass, start, end, statistic_id, {"change"}, units
        )
        return float(result.get("change") or 0.0)

    cost_ids = cost_statistic_ids(hass, entry)
    slug = entry.unique_id or entry.title
    offsets: dict[str, dict[str, Any]] = {}
    for period, period_day in period_starts.items():
        start = _local_midnight_utc(period_day)
        if start >= boundary:
            continue
        cost: dict[str, float] = {}
        for bucket in (COST_ELEC, COST_GAS, COST_FIXED):
            if statistic_id := cost_ids.get((bucket, PERIOD_YEAR)):
                end = boundary_midnight if bucket == COST_FIXED else boundary
                cost[bucket] = round(await change(statistic_id, start, end), 6)
        consumption = {
            meter: round(await change(history_statistic_id(slug, meter), start, boundary), 3)
            for meter in METER_KEYS
        }
        offsets[period] = {"start": period_day.isoformat(), "cost": cost, "consumption": consumption}
    return offsets


def history_metadata(entry: ConfigEntry, meter: str) -> dict[str, Any]:
    """StatisticMetaData of one consumption history statistic."""
    from homeassistant.components.recorder.models import StatisticMeanType  # noqa: PLC0415

    _source, _field, unit, unit_class, object_id = USAGE_METERS[meter]
    return {
        "has_sum": True,
        "mean_type": StatisticMeanType.NONE,
        "name": f"{entry.title} {object_id.replace('_', ' ')}",
        "source": DOMAIN,
        "statistic_id": history_statistic_id(entry.unique_id or entry.title, meter),
        "unit_class": unit_class,
        "unit_of_measurement": unit,
    }


async def _hourly_changes(
    hass: HomeAssistant, statistic_id: str, start: datetime, end: datetime | None
) -> list[tuple[datetime, float]]:
    """Hourly consumption (kWh / m³) of a statistic between start and end."""
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415
    from homeassistant.components.recorder.statistics import statistics_during_period  # noqa: PLC0415

    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        start,
        end,
        {statistic_id},
        "hour",
        {"energy": "kWh", "volume": "m³"},
        {"change"},
    )
    return [
        (
            dt_util.utc_from_timestamp(r["start"]) if isinstance(r["start"], (int, float)) else r["start"],
            max(float(r.get("change") or 0.0), 0.0),
        )
        for r in rows.get(statistic_id, [])
    ]


async def _async_import_usage(
    hass: HomeAssistant,
    entry: ConfigEntry,
    hour_rows: list[dict[str, Any]],
    day_rows: list[dict[str, Any]],
    boundaries: dict[str, datetime],
    takeover: Mapping[str, datetime] | None = None,
) -> dict[str, float]:
    """Rewrite the consumption history statistics; returns the total per meter."""
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415
    from homeassistant.components.recorder.statistics import (  # noqa: PLC0415
        async_add_external_statistics,
    )

    # Hours taken over from an old source are kept as they are.
    slug = entry.unique_id or entry.title
    kept: dict[str, list[tuple[datetime, float]]] = {}
    for meter, start in (takeover or {}).items():
        kept[meter] = await _hourly_changes(hass, history_statistic_id(slug, meter), start, None)

    recorder = get_instance(hass)
    recorder.async_clear_statistics(history_statistic_ids(entry))
    await recorder.async_block_till_done()

    totals: dict[str, float] = {}
    for meter in METER_KEYS:
        field_name = USAGE_METERS[meter][1]
        points: list[tuple[datetime, float]] = []
        if meter in boundaries:
            points = build_hourly_usage(hour_rows, day_rows, field_name, boundaries[meter])
        points += kept.get(meter, [])
        rows = usage_statistic_rows(points)
        if not rows:
            continue
        async_add_external_statistics(hass, history_metadata(entry, meter), rows)  # type: ignore[arg-type]
        totals[meter] = rows[-1]["sum"]
    await recorder.async_block_till_done()
    return totals


async def async_clear_history_statistics(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove the consumption history statistics of a removed entry."""
    if "recorder" not in hass.config.components:
        return
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415

    get_instance(hass).async_clear_statistics(history_statistic_ids(entry))


# ---------------------------------------------------------------------------
# Background job with notifications
# ---------------------------------------------------------------------------

_MESSAGES = {
    "nl": {
        "title": "DSMR Reader-import – {name}",
        "started": "Import van de DSMR Reader-geschiedenis is gestart. Dit kan enkele minuten duren.",
        "done": "{years} jaar geïmporteerd ({first} t/m {last}), {hours} uren, € {total} totaal, "
        "{kwh} kWh en {m3} m³ verbruik.",
        "failed": "Import mislukt: {reason}.",
    },
    "en": {
        "title": "DSMR Reader import – {name}",
        "started": "Importing the DSMR Reader history has started. This may take a few minutes.",
        "done": "Imported {years} years ({first} – {last}), {hours} hours, € {total} total, "
        "{kwh} kWh and {m3} m³ consumption.",
        "failed": "Import failed: {reason}.",
    },
}
_REASONS = {
    "nl": {
        "cannot_connect": "DSMR Reader is niet bereikbaar",
        "api_disabled": "de API staat uit in DSMR Reader",
        "invalid_auth": "ongeldige API-key",
        "no_data": "geen gegevens gevonden",
        "no_entities": "de kostensensoren ontbreken",
        "unknown": "onbekende fout (zie log)",
    },
    "en": {
        "cannot_connect": "DSMR Reader cannot be reached",
        "api_disabled": "the API is disabled in DSMR Reader",
        "invalid_auth": "invalid API key",
        "no_data": "no data found",
        "no_entities": "the cost sensors are missing",
        "unknown": "unknown error (see log)",
    },
}


def _nl_number(value: float, digits: int) -> str:
    return f"{value:,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _texts(hass: HomeAssistant) -> tuple[dict[str, str], dict[str, str]]:
    lang = "nl" if (hass.config.language or "").startswith("nl") else "en"
    return _MESSAGES[lang], _REASONS[lang]


def async_start_import(
    hass: HomeAssistant,
    entry: ConfigEntry,
    *,
    url: str,
    api_key: str,
    from_date: date | None,
    cost_mode: str,
) -> None:
    """Run the import in the background and report via a persistent notification."""
    messages, reasons = _texts(hass)
    notification_id = f"{DOMAIN}_import_{entry.entry_id}"
    title = messages["title"].format(name=entry.title)
    persistent_notification.async_create(hass, messages["started"], title, notification_id)

    async def _job() -> None:
        try:
            plan = await async_run_import(
                hass, entry, url=url, api_key=api_key, from_date=from_date, cost_mode=cost_mode
            )
        except DsmrReaderError as err:
            _LOGGER.warning("%s: DSMR Reader import failed: %s", entry.title, err.reason)
            message = messages["failed"].format(reason=reasons.get(err.reason, err.reason))
        except Exception:  # noqa: BLE001 - report any failure to the user
            _LOGGER.exception("%s: DSMR Reader import failed", entry.title)
            message = messages["failed"].format(reason=reasons["unknown"])
        else:
            if (coordinator := getattr(entry, "runtime_data", None)) is not None:
                await coordinator.async_apply_imported()
            years = 0.0
            if plan.first_day and plan.last_day:
                years = ((plan.last_day - plan.first_day).days + 1) / 365.25
            message = messages["done"].format(
                years=f"{years:.1f}".replace(".", ","),
                first=plan.first_day.strftime("%d-%m-%Y") if plan.first_day else "?",
                last=plan.last_day.strftime("%d-%m-%Y") if plan.last_day else "?",
                hours=f"{plan.hour_rows:,}".replace(",", "."),
                total=_nl_number(plan.total, 2),
                kwh=_nl_number(plan.usage.get("elec_normal", 0) + plan.usage.get("elec_low", 0), 0),
                m3=_nl_number(plan.usage.get("gas", 0), 0),
            )
        persistent_notification.async_create(hass, message, title, notification_id)

    entry.async_create_background_task(hass, _job(), f"{DOMAIN}_import_{entry.entry_id}")
