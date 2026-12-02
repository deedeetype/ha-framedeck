"""Art Mode brightness and colour tone."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import FrameCoordinator, FrameDeckConfigEntry
from .entity import FrameEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: FrameDeckConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([BrightnessNumber(entry.runtime_data), ColorToneNumber(entry.runtime_data)])


class BrightnessNumber(FrameEntity, NumberEntity):
    """The brightness of the picture in Art Mode, on the TV's own scale (1 to 10)."""

    _attr_native_min_value = 1
    _attr_native_max_value = 10
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: FrameCoordinator) -> None:
        super().__init__(coordinator, "brightness")

    @property
    def available(self) -> bool:
        return self.awake and self.coordinator.data.brightness is not None

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.brightness

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_brightness(int(round(value)))


class ColorToneNumber(FrameEntity, NumberEntity):
    """The colour tone of the picture in Art Mode, on the TV's own scale: -5 is warmest, +5 coolest.
    Only offered by TVs that report it (most Frames since 2021)."""

    _attr_native_min_value = -5
    _attr_native_max_value = 5
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: FrameCoordinator) -> None:
        super().__init__(coordinator, "color_temperature")

    @property
    def available(self) -> bool:
        return self.awake and self.coordinator.data.color_temperature is not None

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.color_temperature

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_color_temperature(int(round(value)))
