"""What is on screen, how many pictures the TV holds, and how good the last picture sent was."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .art import imaging
from .coordinator import FrameCoordinator, FrameDeckConfigEntry
from .entity import FrameEntity

PARALLEL_UPDATES = 0


def _current_title(c: FrameCoordinator) -> str | None:
    data = c.data
    if not data.current:
        return None
    return c.title_of(data.current) or data.current


def _current_attributes(c: FrameCoordinator) -> dict[str, Any]:
    return c.describe(c.data.current) if c.data.current else {}


def _report_attributes(c: FrameCoordinator) -> dict[str, Any]:
    r = c.last_report or {}
    return {k: r.get(k) for k in ("width", "height", "megapixels", "sharp_fill", "sharp_fit", "crop_loss", "bars",
                                  "recommended_fit", "issues") if k in r}


@dataclass(frozen=True, kw_only=True)
class FrameSensor(SensorEntityDescription):
    value: Callable[[FrameCoordinator], Any]
    attributes: Callable[[FrameCoordinator], dict[str, Any]] | None = None


SENSORS = (
    FrameSensor(key="current_artwork", value=_current_title, attributes=_current_attributes),
    FrameSensor(key="artworks", state_class=SensorStateClass.MEASUREMENT, value=lambda c: len(c.data.library),
                attributes=lambda c: {"favorites": sum(1 for a in c.data.library if a.favorite),
                                      "sent_by_home_assistant": sum(1 for a in c.data.library
                                                                    if a.content_id in c.meta["items"]),
                                      "art_store": c.data.store_count}),
    FrameSensor(key="last_picture_quality", device_class=SensorDeviceClass.ENUM, options=list(imaging.QUALITY_ORDER),
                entity_category=EntityCategory.DIAGNOSTIC, value=lambda c: (c.last_report or {}).get("quality"),
                attributes=_report_attributes),
)


async def async_setup_entry(hass: HomeAssistant, entry: FrameDeckConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(FrameSensorEntity(entry.runtime_data, d) for d in SENSORS)


class FrameSensorEntity(FrameEntity, SensorEntity):
    entity_description: FrameSensor

    def __init__(self, coordinator: FrameCoordinator, description: FrameSensor) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn = self.entity_description.attributes
        return fn(self.coordinator) if fn else None
