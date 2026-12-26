"""Date entities for editable date-only page properties."""

from __future__ import annotations

from datetime import date, datetime

from homeassistant.components.date import DateEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import NotionConfigEntry
from .editable import NotionEditableEntity, setup_editable
from .properties import KIND_TIMESTAMP, parse_notion_date

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NotionConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up dates (date properties that hold a date without time)."""
    setup_editable(
        entry,
        async_add_entities,
        lambda m: m["type"] == "date" and m["kind"] != KIND_TIMESTAMP,
        NotionPropertyDate,
    )


class NotionPropertyDate(NotionEditableEntity, DateEntity):
    """A date property (start date; setting it replaces a range by a single day)."""

    @property
    def native_value(self) -> date | None:
        """Return the start date."""
        value = parse_notion_date((self._value() or {}).get("start"), dt_util.get_default_time_zone())
        return value.date() if isinstance(value, datetime) else value

    async def async_set_value(self, value: date) -> None:
        """Write the date to Notion."""
        await self._write(value)
