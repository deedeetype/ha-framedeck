"""The picture on screen, as an image entity (dashboards, notifications)."""
from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import FrameCoordinator, FrameDeckConfigEntry
from .entity import FrameEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: FrameDeckConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([CurrentArtworkImage(hass, entry.runtime_data)])


class CurrentArtworkImage(FrameEntity, ImageEntity):
    """A thumbnail of what the TV displays in Art Mode. It changes when the picture changes."""

    _attr_content_type = "image/jpeg"

    def __init__(self, hass: HomeAssistant, coordinator: FrameCoordinator) -> None:
        FrameEntity.__init__(self, coordinator, "artwork")
        ImageEntity.__init__(self, hass)
        self._shown: str | None = coordinator.data.current if coordinator.data else None
        if self._shown:
            self._attr_image_last_updated = dt_util.utcnow()

    @callback
    def _handle_coordinator_update(self) -> None:
        current = self.coordinator.data.current if self.coordinator.data else None
        if current != self._shown:
            self._shown = current
            self._attr_image_last_updated = dt_util.utcnow()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        return await self.coordinator.async_thumbnail(self._shown) if self._shown else None

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        return {"content_id": self._shown, "title": self.coordinator.title_of(self._shown)}
