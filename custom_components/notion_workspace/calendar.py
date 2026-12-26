"""Calendars: rows of a database on a date property (read-only)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import NotionConfigEntry
from .api import NotionError, object_title
from .const import CALENDAR_DEFAULT_MINUTES, CONF_CALENDAR_PROPERTY, DOMAIN
from .coordinator import NotionDatabaseCoordinator
from .entity import NotionEntity
from .mapping import SchemaProperty, calendar_description, calendar_span, schema_by_id

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NotionConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """A calendar for database subentries with a calendar date property."""
    for subentry_id, coordinator in entry.runtime_data.coordinators.items():
        if isinstance(coordinator, NotionDatabaseCoordinator) and coordinator.config.get(
            CONF_CALENDAR_PROPERTY
        ):
            async_add_entities(
                [NotionCalendar(coordinator, entry.subentries[subentry_id])], config_subentry_id=subentry_id
            )


def row_event(
    row: dict[str, Any],
    config: dict[str, Any],
    *,
    user_names: dict[str, str] | None = None,
    schema: dict[str, SchemaProperty] | None = None,
) -> CalendarEvent | None:
    """A calendar event for a row, None without a date."""
    tz = dt_util.get_default_time_zone()
    span = calendar_span(
        row,
        config.get(CONF_CALENDAR_PROPERTY),
        tz=tz,
        default_duration=timedelta(minutes=CALENDAR_DEFAULT_MINUTES),
    )
    if span is None:
        return None
    return CalendarEvent(
        start=span.start,
        end=span.end,
        summary=object_title(row) or "–",
        description=calendar_description(row, config, tz=tz, user_names=user_names, schema=schema),
        uid=row["id"],
    )


def _local(value: date | datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime(value.year, value.month, value.day, tzinfo=dt_util.get_default_time_zone())


class NotionCalendar(NotionEntity[NotionDatabaseCoordinator], CalendarEntity):
    """Rows as events on the chosen date property; uid is the row's page id."""

    _attr_translation_key = "calendar"

    def __init__(self, coordinator: NotionDatabaseCoordinator, subentry: ConfigSubentry) -> None:
        """Initialize the calendar."""
        super().__init__(coordinator, subentry, "calendar")

    @property
    def event(self) -> CalendarEvent | None:
        """The current or next event among the rows of the list (the todo list's rows)."""
        data = self.coordinator.data
        if data is None:
            return None
        now = dt_util.now()
        schema = schema_by_id(data.props)
        best: CalendarEvent | None = None
        for row in data.rows:
            event = row_event(row, self.coordinator.config, user_names=data.user_names, schema=schema)
            if event is None or _local(event.end) <= now:
                continue
            if best is None or _local(event.start) < _local(best.start):
                best = event
        return best

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Events in a window, queried from Notion for that window (so not limited to the list's rows)."""
        coordinator = self.coordinator
        try:
            rows, user_names = await coordinator.async_calendar_rows(start_date, end_date)
        except NotionError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="calendar_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        schema = schema_by_id(coordinator.data.props) if coordinator.data else {}
        events = [row_event(row, coordinator.config, user_names=user_names, schema=schema) for row in rows]
        return [event for event in events if event is not None]
