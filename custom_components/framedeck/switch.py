"""Art Mode, and the shuffle of the TV's own slideshow."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import FrameCoordinator, FrameDeckConfigEntry
from .entity import FrameEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: FrameDeckConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    c = entry.runtime_data
    async_add_entities([ArtModeSwitch(c), ShuffleSwitch(c)])


class ArtModeSwitch(FrameEntity, SwitchEntity):
    """On: the TV displays art. Off: it goes back to being a TV. Turning it on wakes a sleeping TV."""

    def __init__(self, coordinator: FrameCoordinator) -> None:
        super().__init__(coordinator, "art_mode")

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data
        return bool(data.art_mode) if data and data.power_on else False

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_art_mode(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_art_mode(False)


class ShuffleSwitch(FrameEntity, SwitchEntity):
    """Whether the TV's slideshow goes through the pictures in a random order."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: FrameCoordinator) -> None:
        super().__init__(coordinator, "shuffle")

    @property
    def available(self) -> bool:
        return self.awake

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.rotation.shuffle

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_rotation(shuffle=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_rotation(shuffle=False)
