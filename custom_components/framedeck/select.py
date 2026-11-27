"""How often the TV changes picture by itself."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import FrameCoordinator, FrameDeckConfigEntry
from .entity import FrameEntity

PARALLEL_UPDATES = 0

#: option -> minutes. The intervals the TV's own menu offers.
INTERVALS = {"off": 0, "m3": 3, "m15": 15, "h1": 60, "h12": 720, "d1": 1440, "d7": 10080}


async def async_setup_entry(hass: HomeAssistant, entry: FrameDeckConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([RotationSelect(entry.runtime_data)])


class RotationSelect(FrameEntity, SelectEntity):
    """The TV's own slideshow. It runs on the TV: it keeps going when Home Assistant is off."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(INTERVALS)

    def __init__(self, coordinator: FrameCoordinator) -> None:
        super().__init__(coordinator, "rotation")

    @property
    def available(self) -> bool:
        return self.awake

    @property
    def current_option(self) -> str | None:
        rotation = self.coordinator.data.rotation
        minutes = rotation.minutes if rotation.enabled else 0
        # a TV can hold an interval set elsewhere that is not in the list: then nothing is selected
        return next((k for k, v in INTERVALS.items() if v == minutes), None)

    @property
    def extra_state_attributes(self) -> dict[str, int | bool]:
        rotation = self.coordinator.data.rotation
        return {"minutes": rotation.minutes if rotation.enabled else 0, "confirmed_by_tv": rotation.known}

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_rotation(minutes=INTERVALS[option])
