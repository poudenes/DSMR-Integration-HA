"""Take over consumption history from an old source sensor when the source changes.

When a meter source is replaced (e.g. DSMR Reader -> DSMR Slimme Meter), the
card only reads the new sensor plus the consumption history statistics. The
hours between the end of that history and the first hour of the new sensor
would disappear, so the old sensor's own hourly statistics are appended to the
history (``energy_contract:<contract>_verbruik_*``).

The start of every takeover is remembered in the import bookkeeping, so a
later DSMR Reader import only rewrites the part before it and keeps the rest.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .dsmr_reader_import import (
    _first_own_hour,
    _hourly_changes,
    _nl_number,
    _parse_dt,
    _store,
    history_metadata,
)
from .model import METER_KEYS, USAGE_METERS, history_statistic_id

_LOGGER = logging.getLogger(__name__)

_LABELS = {
    "nl": {"elec_normal": "Stroom normaal", "elec_low": "Stroom dal", "gas": "Gas", "from": "van"},
    "en": {"elec_normal": "Electricity normal", "elec_low": "Electricity low", "gas": "Gas", "from": "from"},
}
_NOTIFY = {
    "nl": {"title": "Verbruik overgenomen – {name}", "body": "Het verbruik van de oude bronnen is overgenomen:"},
    "en": {"title": "Consumption taken over – {name}", "body": "The consumption of the old sources was taken over:"},
}


@dataclass
class TakeoverPlan:
    """Hours of one meter to copy from the old source into the history."""

    meter: str
    old_source: str
    points: list[tuple[datetime, float]]

    @property
    def start(self) -> datetime:
        """First hour copied."""
        return self.points[0][0]

    @property
    def end(self) -> datetime:
        """End of the last hour copied."""
        return self.points[-1][0] + timedelta(hours=1)

    @property
    def total(self) -> float:
        """Consumption copied."""
        return sum(value for _, value in self.points)


def _lang(hass: HomeAssistant) -> str:
    return "nl" if (hass.config.language or "").startswith("nl") else "en"


def _to_dt(value: Any) -> datetime:
    return dt_util.utc_from_timestamp(value) if isinstance(value, (int, float)) else value


async def _history_end(hass: HomeAssistant, statistic_id: str) -> tuple[datetime | None, float]:
    """End of the last history hour and its running sum (None, 0 without history)."""
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415
    from homeassistant.components.recorder.statistics import get_last_statistics  # noqa: PLC0415

    last = await get_instance(hass).async_add_executor_job(
        get_last_statistics, hass, 1, statistic_id, True, {"sum"}
    )
    rows = last.get(statistic_id)
    if not rows:
        return None, 0.0
    return _to_dt(rows[0]["start"]) + timedelta(hours=1), float(rows[0].get("sum") or 0.0)


async def async_plan_takeover(
    hass: HomeAssistant, entry: ConfigEntry, new_options: dict[str, Any]
) -> list[TakeoverPlan]:
    """What to copy for every meter whose source changes (empty when nothing)."""
    if "recorder" not in hass.config.components:
        return []
    slug = entry.unique_id or entry.title
    plans: list[TakeoverPlan] = []
    for meter in METER_KEYS:
        option = USAGE_METERS[meter][0]
        old, new = entry.options.get(option), new_options.get(option)
        if not old or not new or old == new:
            continue
        start, _sum = await _history_end(hass, history_statistic_id(slug, meter))
        # Up to the first hour of the new sensor; everything when it has none yet.
        end = await _first_own_hour(hass, {new})
        points = await _hourly_changes(
            hass, old, start or dt_util.utcnow() - timedelta(days=3650), end
        )
        if points:
            plans.append(TakeoverPlan(meter, old, points))
    return plans


async def async_apply_takeover(
    hass: HomeAssistant, entry: ConfigEntry, plans: list[TakeoverPlan]
) -> None:
    """Append the planned hours to the history and remember where they start."""
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415
    from homeassistant.components.recorder.statistics import (  # noqa: PLC0415
        async_add_external_statistics,
    )

    if not plans:
        return
    slug = entry.unique_id or entry.title
    store = _store(hass, entry.entry_id)
    bookkeeping = await store.async_load() or {}
    takeover: dict[str, str] = dict(bookkeeping.get("takeover", {}))

    for plan in plans:
        statistic_id = history_statistic_id(slug, plan.meter)
        end, running = await _history_end(hass, statistic_id)
        points = [(start, value) for start, value in plan.points if end is None or start >= end]
        if not points:
            continue
        rows = []
        for start, value in points:
            running += value
            rows.append({"start": start, "state": round(running, 3), "sum": round(running, 3)})
        async_add_external_statistics(hass, history_metadata(entry, plan.meter), rows)  # type: ignore[arg-type]
        # Keep the earliest start: an older takeover stays protected as well.
        if (previous := takeover.get(plan.meter)) is None or _parse_dt(previous) > points[0][0]:
            takeover[plan.meter] = points[0][0].isoformat()
        _LOGGER.info(
            "%s: took over %.3f of %s from %s (%s – %s)",
            entry.title, sum(v for _, v in points), plan.meter, plan.old_source, points[0][0], points[-1][0],
        )

    await get_instance(hass).async_block_till_done()
    await store.async_save({**bookkeeping, "takeover": takeover})

    texts = _NOTIFY[_lang(hass)]
    persistent_notification.async_create(
        hass,
        f"{texts['body']}\n\n{takeover_summary(hass, plans)}",
        texts["title"].format(name=entry.title),
        f"{DOMAIN}_takeover_{entry.entry_id}",
    )


def takeover_summary(hass: HomeAssistant, plans: list[TakeoverPlan]) -> str:
    """One line per meter, for the confirmation step and the notification."""
    labels = _LABELS[_lang(hass)]
    lines = []
    for plan in plans:
        unit = USAGE_METERS[plan.meter][2]
        first = dt_util.as_local(plan.start).strftime("%d-%m-%Y %H:%M")
        last = dt_util.as_local(plan.end).strftime("%d-%m-%Y %H:%M")
        lines.append(
            f"- {labels[plan.meter]}: {_nl_number(plan.total, 1)} {unit} {labels['from']} "
            f"`{plan.old_source}` ({first} – {last})"
        )
    return "\n".join(lines)
