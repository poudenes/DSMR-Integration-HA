"""Repair flows for the Energy Contract integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.repairs import ConfirmRepairFlow, RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.util import dt as dt_util

from .config_flow import apply_tariff_update, elec_schema, gas_schema, normalize_tariffs


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    """Create the fix flow for a fixable issue."""
    if issue_id.startswith("tariff_update_") and data and "entry_id" in data:
        return TariffUpdateRepairFlow(data["entry_id"])
    return ConfirmRepairFlow()


class TariffUpdateRepairFlow(RepairsFlow):
    """Enter the new tariffs directly from the 1 January repair."""

    def __init__(self, entry_id: str) -> None:
        """Initialize the flow."""
        self._entry_id = entry_id
        self._tariffs: dict[str, float] = {}

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Entry point; the repairs manager passes the issue data as input here."""
        return await self.async_step_electricity()

    async def async_step_electricity(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Electricity tariffs."""
        if (entry := self.hass.config_entries.async_get_entry(self._entry_id)) is None:
            return self.async_abort(reason="entry_not_found")

        if user_input is not None:
            self._tariffs.update(normalize_tariffs(user_input))
            return await self.async_step_gas()

        return self.async_show_form(
            step_id="electricity",
            data_schema=self.add_suggested_values_to_schema(elec_schema(), entry.options),
            description_placeholders={"name": entry.title},
        )

    async def async_step_gas(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Gas tariffs, then save (reloads the entry and clears the issue)."""
        if (entry := self.hass.config_entries.async_get_entry(self._entry_id)) is None:
            return self.async_abort(reason="entry_not_found")

        if user_input is not None:
            self._tariffs.update(normalize_tariffs(user_input))
            self.hass.config_entries.async_update_entry(
                entry,
                options=apply_tariff_update(entry.options, self._tariffs, dt_util.now()),
            )
            return self.async_create_entry(data={})

        return self.async_show_form(
            step_id="gas",
            data_schema=self.add_suggested_values_to_schema(gas_schema(), entry.options),
            description_placeholders={"name": entry.title},
        )
