"""Text entities for editable text, URL, email and phone page properties."""

from __future__ import annotations

from typing import Any

from homeassistant.components.text import TextEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import NotionConfigEntry
from .api import plain_text
from .editable import NotionEditableEntity, setup_editable
from .writing import TEXT_TYPES

PARALLEL_UPDATES = 1
# Home Assistant states are at most 255 characters.
MAX_TEXT = 255


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NotionConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up texts."""
    setup_editable(entry, async_add_entities, lambda m: m["type"] in TEXT_TYPES, NotionPropertyText)


class NotionPropertyText(NotionEditableEntity, TextEntity):
    """A text property. Longer than 255 characters: unknown state, the text in `full_text`."""

    _attr_native_max = MAX_TEXT

    def _text(self) -> str | None:
        value = self._value()
        if isinstance(value, list):
            return plain_text(value)
        return value if isinstance(value, str) else None

    @property
    def native_value(self) -> str | None:
        """Return the text."""
        text = self._text()
        if text is None:
            return "" if self._raw() is not None else None
        return text if len(text) <= MAX_TEXT else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """The whole text when it does not fit in the state."""
        text = self._text()
        return {"full_text": text} if text and len(text) > MAX_TEXT else None

    async def async_set_value(self, value: str) -> None:
        """Write the text to Notion."""
        await self._write(value)
