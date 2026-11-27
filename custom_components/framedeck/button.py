"""Next, previous, a random picture, and reading the TV's library again."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import FrameCoordinator, FrameDeckConfigEntry
from .entity import FrameEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class FrameButton(ButtonEntityDescription):
    press: Callable[[FrameCoordinator], Awaitable[object]]
    needs_tv_awake: bool = True


BUTTONS = (
    FrameButton(key="next", press=lambda c: c.async_next()),
    FrameButton(key="previous", press=lambda c: c.async_previous()),
    FrameButton(key="random", press=lambda c: c.async_random()),
    FrameButton(key="refresh", entity_category=EntityCategory.DIAGNOSTIC, needs_tv_awake=False,
                press=lambda c: c.async_refresh_soon(library=True, settings=True)),
)


async def async_setup_entry(hass: HomeAssistant, entry: FrameDeckConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(FrameButtonEntity(entry.runtime_data, d) for d in BUTTONS)


class FrameButtonEntity(FrameEntity, ButtonEntity):
    entity_description: FrameButton

    def __init__(self, coordinator: FrameCoordinator, description: FrameButton) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        return self.awake if self.entity_description.needs_tv_awake else super().available

    async def async_press(self) -> None:
        await self.entity_description.press(self.coordinator)
