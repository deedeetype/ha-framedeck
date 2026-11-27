"""What every FrameDeck entity shares."""
from __future__ import annotations

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import FrameCoordinator


class FrameEntity(CoordinatorEntity[FrameCoordinator]):
    """An entity of one TV. ``key`` is also its translation key."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: FrameCoordinator, key: str | None) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.unique_id}_{key}" if key else coordinator.unique_id
        if key:
            self._attr_translation_key = key
        self._attr_device_info = coordinator.device_info

    @property
    def state_data(self):
        return self.coordinator.data

    @property
    def awake(self) -> bool:
        """The TV answers and its screen is not in standby: settings can be read and changed."""
        return super().available and self.coordinator.data is not None and self.coordinator.data.power_on
