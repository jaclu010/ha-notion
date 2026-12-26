"""Datetime entities for editable page properties that hold a date with time."""

from __future__ import annotations

from datetime import date, datetime, time

from homeassistant.components.datetime import DateTimeEntity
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
    """Set up datetimes."""
    setup_editable(
        entry,
        async_add_entities,
        lambda m: m["type"] == "date" and m["kind"] == KIND_TIMESTAMP,
        NotionPropertyDateTime,
    )


class NotionPropertyDateTime(NotionEditableEntity, DateTimeEntity):
    """A date property with a time (start; setting it replaces a range)."""

    @property
    def native_value(self) -> datetime | None:
        """Return the start as an aware datetime."""
        tz = dt_util.get_default_time_zone()
        value = parse_notion_date((self._value() or {}).get("start"), tz)
        if isinstance(value, datetime):
            return value
        if isinstance(value, date):
            return datetime.combine(value, time(), tzinfo=tz)
        return None

    async def async_set_value(self, value: datetime) -> None:
        """Write the datetime to Notion, in Home Assistant's time zone."""
        await self._write(dt_util.as_local(value).replace(microsecond=0))
