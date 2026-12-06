"""Config flow for the Energy Contract integration."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

import voluptuous as vol

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, UnitOfEnergy, UnitOfVolume
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    DateSelector,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util, slugify

from .const import (
    CONF_ELEC_DELIVERY_LOW,
    CONF_ELEC_DELIVERY_NORMAL,
    CONF_ELEC_FIXED_MONTH,
    CONF_ELEC_GRID_DAY,
    CONF_ELEC_ODE,
    CONF_ELEC_TAX,
    CONF_ELEC_TAX_REDUCTION_DAY,
    CONF_END_DATE,
    CONF_GAS_DELIVERY,
    CONF_GAS_FIXED_MONTH,
    CONF_GAS_GRID_DAY,
    CONF_GAS_ODE,
    CONF_GAS_TAX,
    CONF_NAME,
    CONF_SOURCE_ELEC_LOW,
    CONF_SOURCE_ELEC_NORMAL,
    CONF_SOURCE_GAS,
    CONF_START_DATE,
    CONF_SUPPLIER,
    CONF_TARIFF_HISTORY,
    CONF_TARIFFS_CONFIRMED,
    DOMAIN,
    TARIFF_DECIMALS,
    TARIFF_KEYS,
    TARIFF_STEP,
)
from .dsmr_reader_import import (
    COST_MODE_RECALCULATE,
    COST_MODES,
    DEFAULT_URL,
    DsmrReaderClient,
    DsmrReaderError,
    async_start_import,
)
from .usage_takeover import (
    TakeoverPlan,
    async_apply_takeover,
    async_plan_takeover,
    takeover_summary,
)

CONF_URL = "url"
CONF_API_KEY = "api_key"
CONF_FROM_DATE = "from_date"
CONF_COST_MODE = "cost_mode"
CONF_TAKEOVER = "takeover"

# Tariff input: free-form box with 6 decimals. Most fields must be >= 0;
# the tax reduction is entered as a negative amount, exactly as on the contract.
_TARIFF_SELECTOR = NumberSelector(
    NumberSelectorConfig(mode=NumberSelectorMode.BOX, step=TARIFF_STEP, min=0)
)
_SIGNED_TARIFF_SELECTOR = NumberSelector(
    NumberSelectorConfig(mode=NumberSelectorMode.BOX, step=TARIFF_STEP)
)

_ENERGY_SOURCE_SELECTOR = EntitySelector(
    EntitySelectorConfig(domain="sensor", device_class=SensorDeviceClass.ENERGY)
)
_GAS_SOURCE_SELECTOR = EntitySelector(
    EntitySelectorConfig(domain="sensor", device_class=SensorDeviceClass.GAS)
)

# Expected unit per source field.
_SOURCE_UNITS: dict[str, str] = {
    CONF_SOURCE_ELEC_NORMAL: UnitOfEnergy.KILO_WATT_HOUR,
    CONF_SOURCE_ELEC_LOW: UnitOfEnergy.KILO_WATT_HOUR,
    CONF_SOURCE_GAS: UnitOfVolume.CUBIC_METERS,
}


# ---------------------------------------------------------------------------
# Shared schemas (reused by the options flow)
# ---------------------------------------------------------------------------


def source_schema() -> vol.Schema:
    """Schema for selecting the cumulative meter sensors."""
    return vol.Schema(
        {
            vol.Required(CONF_SOURCE_ELEC_NORMAL): _ENERGY_SOURCE_SELECTOR,
            vol.Required(CONF_SOURCE_ELEC_LOW): _ENERGY_SOURCE_SELECTOR,
            vol.Required(CONF_SOURCE_GAS): _GAS_SOURCE_SELECTOR,
        }
    )


def elec_schema() -> vol.Schema:
    """Schema for electricity tariffs (incl. VAT)."""
    return vol.Schema(
        {
            vol.Required(CONF_ELEC_DELIVERY_NORMAL): _TARIFF_SELECTOR,
            vol.Required(CONF_ELEC_DELIVERY_LOW): _TARIFF_SELECTOR,
            vol.Required(CONF_ELEC_TAX): _TARIFF_SELECTOR,
            vol.Required(CONF_ELEC_ODE, default=0): _TARIFF_SELECTOR,
            vol.Required(CONF_ELEC_FIXED_MONTH): _TARIFF_SELECTOR,
            vol.Required(CONF_ELEC_GRID_DAY): _TARIFF_SELECTOR,
            vol.Required(CONF_ELEC_TAX_REDUCTION_DAY): _SIGNED_TARIFF_SELECTOR,
        }
    )


def gas_schema() -> vol.Schema:
    """Schema for gas tariffs (incl. VAT)."""
    return vol.Schema(
        {
            vol.Required(CONF_GAS_DELIVERY): _TARIFF_SELECTOR,
            vol.Required(CONF_GAS_TAX): _TARIFF_SELECTOR,
            vol.Required(CONF_GAS_ODE, default=0): _TARIFF_SELECTOR,
            vol.Required(CONF_GAS_FIXED_MONTH): _TARIFF_SELECTOR,
            vol.Required(CONF_GAS_GRID_DAY): _TARIFF_SELECTOR,
        }
    )


def contract_schema(*, include_name: bool = True) -> vol.Schema:
    """Schema for contract metadata. The name is fixed after creation."""
    fields: dict[Any, Any] = {}
    if include_name:
        fields[vol.Required(CONF_NAME)] = TextSelector()
    fields[vol.Optional(CONF_SUPPLIER)] = TextSelector()
    fields[vol.Required(CONF_START_DATE)] = DateSelector()
    fields[vol.Optional(CONF_END_DATE)] = DateSelector()
    return vol.Schema(fields)


# ---------------------------------------------------------------------------
# Shared validation
# ---------------------------------------------------------------------------


def validate_sources(hass: HomeAssistant, user_input: dict[str, Any]) -> dict[str, str]:
    """Check that each source sensor exists, has the right unit and a numeric state."""
    errors: dict[str, str] = {}

    if user_input[CONF_SOURCE_ELEC_NORMAL] == user_input[CONF_SOURCE_ELEC_LOW]:
        errors[CONF_SOURCE_ELEC_LOW] = "same_source"

    for key, expected_unit in _SOURCE_UNITS.items():
        if key in errors:
            continue
        state = hass.states.get(user_input[key])
        if state is None:
            errors[key] = "entity_not_found"
            continue
        if state.attributes.get("unit_of_measurement") != expected_unit:
            errors[key] = "wrong_unit_energy" if expected_unit == UnitOfEnergy.KILO_WATT_HOUR else "wrong_unit_gas"
            continue
        if state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            errors[key] = "not_numeric"
            continue
        try:
            float(state.state)
        except ValueError:
            errors[key] = "not_numeric"

    return errors


def validate_contract_dates(user_input: dict[str, Any]) -> dict[str, str]:
    """End date (optional) must be after the start date."""
    end = user_input.get(CONF_END_DATE)
    if end and date.fromisoformat(end) <= date.fromisoformat(user_input[CONF_START_DATE]):
        return {CONF_END_DATE: "end_before_start"}
    return {}


def normalize_tariffs(user_input: dict[str, Any]) -> dict[str, float]:
    """Round tariff values to the configured precision."""
    return {
        key: round(float(user_input[key]), TARIFF_DECIMALS)
        for key in TARIFF_KEYS
        if key in user_input
    }


def apply_tariff_update(
    options: Mapping[str, Any], new_tariffs: Mapping[str, float], now: datetime
) -> dict[str, Any]:
    """Return new options with updated tariffs.

    The change applies from ``now`` (no recalculation of the past). A history
    line is only added when a value actually changed, but every save counts as
    a confirmation (clears the 1 January repair).
    """
    updated = dict(options)
    current = {key: options.get(key) for key in TARIFF_KEYS}
    merged = {**current, **new_tariffs}
    if merged != current:
        updated.update(new_tariffs)
        history = list(options.get(CONF_TARIFF_HISTORY, []))
        history.append(
            {"valid_from": now.isoformat(), "values": {k: merged[k] for k in TARIFF_KEYS}}
        )
        updated[CONF_TARIFF_HISTORY] = history
    updated[CONF_TARIFFS_CONFIRMED] = now.isoformat()
    return updated


# ---------------------------------------------------------------------------
# Config flow
# ---------------------------------------------------------------------------


class EnergyContractConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Energy Contract.

    Storage layout:
    - entry.data:    {name}  (identity, fixed)
    - entry.options: sources, tariffs, supplier, dates and tariff_history
                     (everything the options flow may change)
    """

    VERSION = 1
    MINOR_VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> EnergyContractOptionsFlow:
        """Return the options flow."""
        return EnergyContractOptionsFlow()

    def __init__(self) -> None:
        """Initialize the flow."""
        self._data: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 1: source sensors."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = validate_sources(self.hass, user_input)
            if not errors:
                self._data.update(user_input)
                return await self.async_step_electricity()

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(source_schema(), user_input),
            errors=errors,
        )

    async def async_step_electricity(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2: electricity tariffs."""
        if user_input is not None:
            self._data.update(normalize_tariffs(user_input))
            return await self.async_step_gas()

        return self.async_show_form(step_id="electricity", data_schema=elec_schema())

    async def async_step_gas(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 3: gas tariffs."""
        if user_input is not None:
            self._data.update(normalize_tariffs(user_input))
            return await self.async_step_contract()

        return self.async_show_form(step_id="gas", data_schema=gas_schema())

    async def async_step_contract(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 4: contract metadata, then create the entry."""
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            unique_id = slugify(name)
            # HA's slugify() returns "unknown" for names without letters/digits.
            if not any(ch.isalnum() for ch in name):
                errors[CONF_NAME] = "invalid_name"
            elif unique_id in self._async_current_ids():
                errors[CONF_NAME] = "already_configured"
            else:
                errors = validate_contract_dates(user_input)

            if not errors:
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()

                options = dict(self._data)
                for key in (CONF_SUPPLIER, CONF_START_DATE, CONF_END_DATE):
                    if user_input.get(key):
                        options[key] = user_input[key]
                options[CONF_TARIFF_HISTORY] = [
                    {
                        "valid_from": user_input[CONF_START_DATE],
                        "values": {k: self._data[k] for k in TARIFF_KEYS},
                    }
                ]
                options[CONF_TARIFFS_CONFIRMED] = dt_util.now().isoformat()
                return self.async_create_entry(
                    title=name, data={CONF_NAME: name}, options=options
                )

        return self.async_show_form(
            step_id="contract",
            data_schema=self.add_suggested_values_to_schema(contract_schema(), user_input),
            errors=errors,
        )


# ---------------------------------------------------------------------------
# Options flow
# ---------------------------------------------------------------------------


class EnergyContractOptionsFlow(OptionsFlow):
    """Change tariffs, sources or contract details."""

    def __init__(self) -> None:
        """Initialize the options flow."""
        self._tariffs: dict[str, float] = {}
        self._new_sources: dict[str, Any] = {}
        self._takeover: list[TakeoverPlan] = []

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Menu: what do you want to change?"""
        return self.async_show_menu(
            step_id="init",
            menu_options=["tariffs", "sources", "contract", "import_history"],
        )

    async def async_step_tariffs(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Electricity tariffs (pre-filled with the current values)."""
        if user_input is not None:
            self._tariffs.update(normalize_tariffs(user_input))
            return await self.async_step_tariffs_gas()

        return self.async_show_form(
            step_id="tariffs",
            data_schema=self.add_suggested_values_to_schema(
                elec_schema(), self.config_entry.options
            ),
        )

    async def async_step_tariffs_gas(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Gas tariffs, then save with a tariff history line."""
        if user_input is not None:
            self._tariffs.update(normalize_tariffs(user_input))
            return self.async_create_entry(
                data=apply_tariff_update(
                    self.config_entry.options, self._tariffs, dt_util.now()
                )
            )

        return self.async_show_form(
            step_id="tariffs_gas",
            data_schema=self.add_suggested_values_to_schema(
                gas_schema(), self.config_entry.options
            ),
        )

    async def async_step_sources(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the source meter sensors."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = validate_sources(self.hass, user_input)
            if not errors:
                self._new_sources = user_input
                self._takeover = await async_plan_takeover(
                    self.hass, self.config_entry, user_input
                )
                if self._takeover:
                    return await self.async_step_sources_takeover()
                return self.async_create_entry(
                    data={**self.config_entry.options, **user_input}
                )

        return self.async_show_form(
            step_id="sources",
            data_schema=self.add_suggested_values_to_schema(
                source_schema(), user_input or self.config_entry.options
            ),
            errors=errors,
        )

    async def async_step_sources_takeover(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer to copy the old sources' consumption into the history."""
        if user_input is not None:
            if user_input.get(CONF_TAKEOVER, True):
                await async_apply_takeover(self.hass, self.config_entry, self._takeover)
            return self.async_create_entry(
                data={**self.config_entry.options, **self._new_sources}
            )

        return self.async_show_form(
            step_id="sources_takeover",
            data_schema=vol.Schema(
                {vol.Required(CONF_TAKEOVER, default=True): BooleanSelector()}
            ),
            description_placeholders={"summary": takeover_summary(self.hass, self._takeover)},
        )

    async def async_step_contract(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change supplier and dates (the name is fixed)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = validate_contract_dates(user_input)
            if not errors:
                options = dict(self.config_entry.options)
                options[CONF_START_DATE] = user_input[CONF_START_DATE]
                for key in (CONF_SUPPLIER, CONF_END_DATE):
                    if user_input.get(key):
                        options[key] = user_input[key]
                    else:
                        options.pop(key, None)
                return self.async_create_entry(data=options)

        return self.async_show_form(
            step_id="contract",
            data_schema=self.add_suggested_values_to_schema(
                contract_schema(include_name=False),
                user_input or self.config_entry.options,
            ),
            errors=errors,
        )

    async def async_step_import_history(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Import DSMR Reader history as long-term statistics (runs in the background)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            client = DsmrReaderClient(
                async_get_clientsession(self.hass),
                user_input[CONF_URL],
                user_input[CONF_API_KEY],
            )
            try:
                await client.async_validate()
            except DsmrReaderError as err:
                errors["base"] = err.reason
            else:
                from_date = user_input.get(CONF_FROM_DATE)
                async_start_import(
                    self.hass,
                    self.config_entry,
                    url=user_input[CONF_URL],
                    api_key=user_input[CONF_API_KEY],
                    from_date=date.fromisoformat(from_date) if from_date else None,
                    cost_mode=user_input[CONF_COST_MODE],
                )
                return self.async_abort(reason="import_started")

        suggested = {CONF_URL: DEFAULT_URL, CONF_COST_MODE: COST_MODE_RECALCULATE}
        if user_input:
            suggested.update({k: v for k, v in user_input.items() if k != CONF_API_KEY})
        return self.async_show_form(
            step_id="import_history",
            data_schema=self.add_suggested_values_to_schema(import_schema(), suggested),
            errors=errors,
        )


def import_schema() -> vol.Schema:
    """Schema for the DSMR Reader import (options flow)."""
    return vol.Schema(
        {
            vol.Required(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
            vol.Required(CONF_API_KEY): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
            vol.Optional(CONF_FROM_DATE): DateSelector(),
            vol.Required(CONF_COST_MODE): SelectSelector(
                SelectSelectorConfig(
                    options=list(COST_MODES),
                    mode=SelectSelectorMode.LIST,
                    translation_key="cost_mode",
                )
            ),
        }
    )
