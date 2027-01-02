"""Editable page properties: shared base for the select, number, switch, date, datetime and text entities.

Only page subentries get these, for the properties picked under "Editable properties";
writes go through the same path as the set_property action.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_PROPERTY_META
from .coordinator import NotionPageCoordinator
from .entity import NotionEntity, subentry_editable_keys
from .properties import page_property_by_id
from .services import write_properties

type EditableFactory = Callable[[NotionPageCoordinator, ConfigSubentry, str, dict[str, Any]], Entity]


def setup_editable(
    entry: Any,
    async_add_entities: AddConfigEntryEntitiesCallback,
    accepts: Callable[[dict[str, Any]], bool],
    factory: EditableFactory,
) -> None:
    """Add an entity for every editable page property whose meta passes `accepts`."""
    for subentry_id, coordinator in entry.runtime_data.coordinators.items():
        if not isinstance(coordinator, NotionPageCoordinator):
            continue
        subentry = entry.subentries[subentry_id]
        meta = subentry.data.get(CONF_PROPERTY_META) or {}
        entities = [
            factory(coordinator, subentry, key, meta[key])
            for key in editable_keys(subentry)
            if key in meta and accepts(meta[key])
        ]
        if entities:
            async_add_entities(entities, config_subentry_id=subentry_id)


def editable_keys(subentry: ConfigSubentry) -> Iterable[str]:
    """Property ids shown as editable entities.

    Only types that have an editable entity count; a property of another type picked here by an
    earlier version (multi-select, people) stays a read-only sensor.
    """
    return subentry_editable_keys(subentry.data)


class NotionEditableEntity(NotionEntity[NotionPageCoordinator]):
    """One writable property of a page."""

    def __init__(
        self,
        coordinator: NotionPageCoordinator,
        subentry: ConfigSubentry,
        key: str,
        meta: dict[str, Any],
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, subentry, f"edit_{key}")
        self._key = key
        self._meta = meta
        self._attr_name = meta["name"]

    def _raw(self) -> dict[str, Any] | None:
        """The property value object on the page, None when the property is gone."""
        data = self.coordinator.data
        if data is None:
            return None
        found = page_property_by_id(data.page, self._key)
        return dict(found[1]) if found else None

    def _value(self) -> Any:
        raw = self._raw()
        return raw.get(raw.get("type", "")) if raw else None

    @property
    def available(self) -> bool:
        """Unavailable when the property no longer exists on the page."""
        return super().available and self._raw() is not None

    async def _write(self, value: Any) -> None:
        hass: HomeAssistant = self.hass
        await write_properties(
            hass,
            self.coordinator.config_entry,
            self.coordinator,
            self.coordinator.page_id,
            {self._key: value},
        )
