"""Config flow for the Energy Contract integration."""

from __future__ import annotations

from datetime import date
from typing import Any

import voluptuous as vol

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, UnitOfEnergy, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.selector import (
    DateSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
)
from homeassistant.util import slugify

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
    DOMAIN,
    TARIFF_DECIMALS,
    TARIFF_KEYS,
    TARIFF_STEP,
)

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
            if not unique_id:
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
                return self.async_create_entry(
                    title=name, data={CONF_NAME: name}, options=options
                )

        return self.async_show_form(
            step_id="contract",
            data_schema=self.add_suggested_values_to_schema(contract_schema(), user_input),
            errors=errors,
        )
