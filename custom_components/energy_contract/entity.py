"""Base entity for the Energy Contract integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.util import slugify

from .const import CONF_NAME, CONF_SUPPLIER, DOMAIN
from .coordinator import EnergyContractCoordinator

# Two devices per contract: running costs, and the fixed tariffs/contract data.
DEVICE_COSTS = "costs"
DEVICE_TARIFFS = "tariffs"


def device_info(coordinator: EnergyContractCoordinator, device: str) -> DeviceInfo:
    """Device info for the costs device or the tariffs/contract device."""
    entry = coordinator.entry
    common = {
        "translation_placeholders": {"name": entry.title},
        "manufacturer": entry.options.get(CONF_SUPPLIER) or None,
        "model": "DSMR Energy/Gas Costs",
        "entry_type": DeviceEntryType.SERVICE,
    }
    if device == DEVICE_TARIFFS:
        return DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_{DEVICE_TARIFFS}")},
            translation_key=DEVICE_TARIFFS,
            **common,
        )
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        translation_key="contract",
        **common,
    )


class EnergyContractEntity(Entity):
    """Common base: device info, fixed Dutch entity_id, coordinator updates."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        coordinator: EnergyContractCoordinator,
        platform: str,
        key: str,
        object_id: str,
        device: str = DEVICE_COSTS,
    ) -> None:
        """Initialize the entity.

        ``key`` is the translation key and unique-id suffix; ``object_id`` is the
        Dutch entity_id suffix from the spec (e.g. ``prijs_stroom_normaal``), so
        entity_ids do not depend on the HA system language.
        """
        self.coordinator = coordinator
        entry = coordinator.entry
        contract_slug = slugify(entry.data[CONF_NAME])

        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self.entity_id = f"{platform}.{contract_slug}_{object_id}"
        self._attr_device_info = device_info(coordinator, device)

    async def async_added_to_hass(self) -> None:
        """Subscribe to coordinator updates."""
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.async_add_listener(self.async_write_ha_state))
