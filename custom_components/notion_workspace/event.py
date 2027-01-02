"""Event entities: changes in a database (added, removed, completed, reopened, changed rows)."""

from __future__ import annotations

from typing import ClassVar

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NotionConfigEntry
from .const import EVENT_TYPES
from .coordinator import DatabaseData, NotionDatabaseCoordinator
from .entity import NotionEntity

# Read-only entities of a coordinator: no limit on parallel updates.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NotionConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """One event entity per database subentry."""
    for subentry_id, coordinator in entry.runtime_data.coordinators.items():
        if isinstance(coordinator, NotionDatabaseCoordinator):
            async_add_entities(
                [NotionChangesEvent(coordinator, entry.subentries[subentry_id])],
                config_subentry_id=subentry_id,
            )


class NotionChangesEvent(NotionEntity[NotionDatabaseCoordinator], EventEntity):
    """Fires for each change found between two refreshes (never on the first one)."""

    _attr_translation_key = "changes"
    _attr_event_types: ClassVar[list[str]] = list(EVENT_TYPES)

    def __init__(self, coordinator: NotionDatabaseCoordinator, subentry: ConfigSubentry) -> None:
        """Initialize the event entity."""
        super().__init__(coordinator, subentry, "changes")
        # The data of the refresh present at setup is the baseline (or already announced).
        self._seen: DatabaseData | None = coordinator.data

    @callback
    def _handle_coordinator_update(self) -> None:
        data = self.coordinator.data
        if data is None or data is self._seen:
            super()._handle_coordinator_update()
            return
        self._seen = data
        for event in data.events:
            attributes = event.as_dict()
            event_type = attributes.pop("type")
            self._trigger_event(event_type, attributes)
            self.async_write_ha_state()
        if not data.events:
            super()._handle_coordinator_update()
