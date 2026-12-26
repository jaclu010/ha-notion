"""Select entities for editable select and status page properties."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NotionConfigEntry
from .editable import NotionEditableEntity, setup_editable

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NotionConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up selects."""
    setup_editable(
        entry, async_add_entities, lambda m: m["type"] in ("select", "status"), NotionPropertySelect
    )


class NotionPropertySelect(NotionEditableEntity, SelectEntity):
    """A select or status property; the options come from the parent database."""

    @property
    def current_option(self) -> str | None:
        """Return the selected option."""
        return (self._value() or {}).get("name")

    @property
    def options(self) -> list[str]:
        """Options of the property."""
        names: list[str] = []
        data = self.coordinator.data
        if data is not None and (schema_prop := data.schema_by_id.get(self._key)):
            names = [o["name"] for o in schema_prop.config.get("options") or [] if o.get("name")]
        current = self.current_option
        if current and current not in names:
            names.append(current)
        return names

    async def async_select_option(self, option: str) -> None:
        """Write the option to Notion."""
        await self._write(option)
