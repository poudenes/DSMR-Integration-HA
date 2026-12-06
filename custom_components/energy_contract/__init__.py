"""The Energy Contract integration."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import EnergyContractCoordinator, async_remove_storage
from .dsmr_reader_import import (
    COST_MODE_RECALCULATE,
    COST_MODES,
    DEFAULT_URL,
    DsmrReaderClient,
    DsmrReaderError,
    async_clear_history_statistics,
    async_remove_import_storage,
    async_start_import,
)
from .frontend_card import async_register_card

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SERVICE_IMPORT_DSMR_READER = "import_dsmr_reader"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"

IMPORT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Optional("url", default=DEFAULT_URL): cv.url,
        vol.Required("api_key"): cv.string,
        vol.Optional("from_date"): cv.date,
        vol.Optional("cost_mode", default=COST_MODE_RECALCULATE): vol.In(COST_MODES),
    }
)

type EnergyContractConfigEntry = ConfigEntry[EnergyContractCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration-wide actions."""

    async def _import_dsmr_reader(call: ServiceCall) -> None:
        entry = hass.config_entries.async_get_entry(call.data[ATTR_CONFIG_ENTRY_ID])
        if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="entry_not_loaded"
            )
        client = DsmrReaderClient(
            async_get_clientsession(hass), call.data["url"], call.data["api_key"]
        )
        try:
            await client.async_validate()
        except DsmrReaderError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key=f"import_{err.reason}"
            ) from err
        async_start_import(
            hass,
            entry,
            url=call.data["url"],
            api_key=call.data["api_key"],
            from_date=call.data.get("from_date"),
            cost_mode=call.data["cost_mode"],
        )

    hass.services.async_register(
        DOMAIN, SERVICE_IMPORT_DSMR_READER, _import_dsmr_reader, schema=IMPORT_SCHEMA
    )
    await async_register_card(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EnergyContractConfigEntry) -> bool:
    """Set up Energy Contract from a config entry."""
    coordinator = EnergyContractCoordinator(hass, entry)
    await coordinator.async_start()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_on_update))
    return True


async def _async_reload_on_update(hass: HomeAssistant, entry: EnergyContractConfigEntry) -> None:
    """Reload when options change (sources, tariffs or end date)."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EnergyContractConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove stored state, import bookkeeping and repair issues when the entry is deleted."""
    await async_remove_storage(hass, entry.entry_id)
    await async_remove_import_storage(hass, entry.entry_id)
    await async_clear_history_statistics(hass, entry)
