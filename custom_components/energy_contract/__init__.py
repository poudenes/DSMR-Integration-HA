"""The Energy Contract integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import EnergyContractCoordinator, async_remove_storage

# Platforms are added in later steps (sensor, binary_sensor).
PLATFORMS: list[Platform] = []

type EnergyContractConfigEntry = ConfigEntry[EnergyContractCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: EnergyContractConfigEntry) -> bool:
    """Set up Energy Contract from a config entry."""
    coordinator = EnergyContractCoordinator(hass, entry)
    await coordinator.async_start()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EnergyContractConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove stored state when the entry is deleted."""
    await async_remove_storage(hass, entry.entry_id)
