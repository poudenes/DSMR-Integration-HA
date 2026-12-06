"""Binary sensors for the Energy Contract integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EnergyContractConfigEntry
from .const import EXPIRY_WARNING_DAYS
from .coordinator import EnergyContractCoordinator
from .entity import DEVICE_TARIFFS, EnergyContractEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergyContractConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors (only when the contract has an end date)."""
    coordinator = entry.runtime_data
    if coordinator.end_date is not None:
        async_add_entities([ContractExpiringBinarySensor(coordinator)])


class ContractExpiringBinarySensor(EnergyContractEntity, BinarySensorEntity):
    """On from EXPIRY_WARNING_DAYS before the contract end date."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: EnergyContractCoordinator) -> None:
        """Initialize the binary sensor."""
        super().__init__(
            coordinator, "binary_sensor", "contract_expiring", "contract_loopt_af", DEVICE_TARIFFS
        )

    @property
    def is_on(self) -> bool | None:
        """Return True when the contract ends within the warning window."""
        if (days := self.coordinator.days_remaining) is None:
            return None
        return days <= EXPIRY_WARNING_DAYS

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """End date and days remaining."""
        if (end := self.coordinator.end_date) is None:
            return None
        return {
            "end_date": end.isoformat(),
            "days_remaining": self.coordinator.days_remaining,
        }
