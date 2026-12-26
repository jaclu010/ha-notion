"""Switches for editable checkbox page properties."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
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
    """Set up switches."""
    setup_editable(entry, async_add_entities, lambda m: m["type"] == "checkbox", NotionPropertySwitch)


class NotionPropertySwitch(NotionEditableEntity, SwitchEntity):
    """A checkbox property."""

    @property
    def is_on(self) -> bool | None:
        """Return the checkbox value."""
        return None if self._raw() is None else bool(self._value())

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Check the box in Notion."""
        await self._write(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Uncheck the box in Notion."""
        await self._write(False)
