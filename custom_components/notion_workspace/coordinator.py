"""Data update coordinators for Notion databases and pages."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    NotionAuthError,
    NotionClient,
    NotionError,
    NotionNotFound,
    object_title,
    truncate,
    user_display_name,
)
from .changes import RowEvent, RowSnapshot, diff, snapshots
from .const import (
    CALENDAR_CACHE_SECONDS,
    CALENDAR_RANGE_LOOKBACK_DAYS,
    CONF_ASSIGNEE_PROPERTY,
    CONF_CALENDAR_PROPERTY,
    CONF_COLUMNS,
    CONF_DATA_SOURCE_ID,
    CONF_DONE_PROPERTY,
    CONF_FILTER,
    CONF_PAGE_ID,
    CONF_PROPERTIES,
    CONF_SCAN_INTERVAL,
    CONF_SHOW_CONTENT,
    CONF_SHOW_MARKDOWN,
    CONF_TODO_ENABLED,
    CONF_VIEW_ID,
    CONTENT_MAX_CHARS,
    CONTENT_MAX_ROWS,
    DEFAULT_DATABASE_SCAN_INTERVAL,
    DEFAULT_PAGE_SCAN_INTERVAL,
    DOMAIN,
    EVENT_ITEM,
    MARKDOWN_EDIT_GRACE_SECONDS,
    MARKDOWN_FILE_REFRESH_SECONDS,
    SCHEMA_REFRESH_SECONDS,
    SUBENTRY_DATABASE,
)
from .filters import combine_filters, filter_conditions, row_matches
from .mapping import (
    SchemaProperty,
    build_filter,
    calendar_span,
    default_sorts,
    drop_old_completed,
    filter_property_ids,
    schema_by_id,
    schema_properties,
)
from .markdown import MarkdownResult, convert_markdown
from .properties import parse_notion_date, user_ids

if TYPE_CHECKING:
    from . import NotionConfigEntry

_LOGGER = logging.getLogger(__name__)

# Rows written from HA are kept for a short while in case Notion's query
# results lag behind the write.
RECENT_WRITE_SECONDS = 30


async def resolve_user_names(client: NotionClient, ids: set[str]) -> dict[str, str]:
    """Look up names for user ids (cached in the client)."""
    names: dict[str, str] = {}
    for user_id in ids:
        user = await client.retrieve_user(user_id)
        if name := user_display_name(user):
            names[user_id] = name
    return names


def _as_datetimes(start: date | datetime, end: date | datetime, tz: Any) -> tuple[datetime, datetime]:
    """Calendar span bounds as aware datetimes (all-day dates at local midnight)."""

    def conv(value: date | datetime) -> datetime:
        if isinstance(value, datetime):
            return value
        return datetime(value.year, value.month, value.day, tzinfo=tz)

    return conv(start), conv(end)


DOCS_TROUBLESHOOTING_URL = "https://github.com/jaclu010/ha-notion/blob/main/README.md#troubleshooting"


INACCESSIBLE_PREFIX = "inaccessible_"


def inaccessible_issue_id(subentry_id: str) -> str:
    """Repair issue id for a database or page Notion no longer lets us read."""
    return f"{INACCESSIBLE_PREFIX}{subentry_id}"


def _in_trash(obj: dict[str, Any]) -> bool:
    """True for a page or data source moved to the trash in Notion (it can still be read)."""
    return bool(obj.get("in_trash") or obj.get("archived"))


class _NotionCoordinator[T](DataUpdateCoordinator[T]):
    """Shared error handling.

    A database or page that is deleted, moved to the trash, no longer shared or restricted
    raises a repair issue; its entities go unavailable until access returns, which clears the
    issue. Auth failures start reauth instead.
    """

    config_entry: NotionConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: NotionConfigEntry,
        subentry: ConfigSubentry,
        client: NotionClient,
        default_interval: int,
    ) -> None:
        self.subentry = subentry
        self.config: dict[str, Any] = dict(subentry.data)
        self.client = client
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {subentry.title}",
            update_interval=timedelta(seconds=self.config.get(CONF_SCAN_INTERVAL, default_interval)),
        )

    async def _async_update_data(self) -> T:
        try:
            data = await self._fetch()
        except NotionAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except NotionNotFound as err:
            self._raise_issue()
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="inaccessible",
                translation_placeholders={"name": self.subentry.title},
            ) from err
        except NotionError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"name": self.subentry.title, "error": str(err)},
            ) from err
        ir.async_delete_issue(self.hass, DOMAIN, inaccessible_issue_id(self.subentry.subentry_id))
        return data

    def _raise_issue(self) -> None:
        is_database = self.subentry.subentry_type == SUBENTRY_DATABASE
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            inaccessible_issue_id(self.subentry.subentry_id),
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            learn_more_url=DOCS_TROUBLESHOOTING_URL,
            translation_key="inaccessible_database" if is_database else "inaccessible_page",
            translation_placeholders={"name": self.subentry.title},
            data={"entry_id": self.config_entry.entry_id, "subentry_id": self.subentry.subentry_id},
        )

    async def _fetch(self) -> T:
        raise NotImplementedError


def _content_stale(edited_raw: str | None, cached: _RowContent | None, now: datetime) -> str | None:
    """Return why a row's content should be (re)fetched, or None to keep the cached one.

    Same rules as for pages: last_edited_time is rounded to the minute, so a page edited
    shortly before the last fetch may have changed again; Notion file links expire.
    """
    if cached is None:
        return "first fetch"
    if edited_raw != cached.edited:
        return "last_edited_time changed"
    edited = parse_notion_date(edited_raw)
    if isinstance(edited, datetime) and edited >= cached.fetched - timedelta(
        seconds=MARKDOWN_EDIT_GRACE_SECONDS
    ):
        return "edited close to last fetch"
    if cached.expiring and (now - cached.fetched).total_seconds() > MARKDOWN_FILE_REFRESH_SECONDS:
        return "file links about to expire"
    return None


def _cut_content(markdown: str, truncated: bool) -> str:
    """Limit a row's content to CONTENT_MAX_CHARS, marking a cut with an ellipsis."""
    text = markdown.strip()
    if len(text) > CONTENT_MAX_CHARS:
        text = text[:CONTENT_MAX_CHARS].rstrip()
        truncated = True
    return f"{text}\n\n…" if truncated and text else text


@dataclass(slots=True)
class _RowContent:
    """Cached page content of one row."""

    edited: str | None
    markdown: str
    fetched: datetime
    expiring: bool


@dataclass(slots=True)
class DatabaseData:
    """Rows and schema of a data source."""

    data_source: dict[str, Any]
    rows: list[dict[str, Any]]
    user_names: dict[str, str] = field(default_factory=dict)
    # Page content per row id (markdown), only with "show content" on.
    contents: dict[str, str] = field(default_factory=dict)
    # Changes since the previous refresh (empty on the first one and for optimistic writes).
    events: tuple[RowEvent, ...] = ()

    @property
    def props(self) -> list[SchemaProperty]:
        """Schema properties."""
        return schema_properties(self.data_source)


class NotionDatabaseCoordinator(_NotionCoordinator[DatabaseData]):
    """Polls a data source (optionally through one of its views)."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: NotionConfigEntry,
        subentry: ConfigSubentry,
        client: NotionClient,
        me_id: str | None,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(hass, entry, subentry, client, DEFAULT_DATABASE_SCAN_INTERVAL)
        self.me_id = me_id
        self.data_source_id: str = self.config[CONF_DATA_SOURCE_ID]
        self._data_source: dict[str, Any] | None = None
        self._data_source_at = 0.0
        self._view: dict[str, Any] | None = None
        self._view_at = 0.0
        self._previous: dict[str, RowSnapshot] | None = None
        self._recent_writes: dict[str, tuple[dict[str, Any], float]] = {}
        self._contents: dict[str, _RowContent] = {}
        self._calendar_cache: dict[tuple[str, str], tuple[float, list[dict[str, Any]], dict[str, str]]] = {}
        self._events_fired_for: DatabaseData | None = None
        # How the last query was filtered (for diagnostics).
        self.filter_mode = "none"
        self.events_fired = 0
        self.async_add_listener(self._fire_events)

    async def _fetch(self) -> DatabaseData:
        monotonic = time.monotonic()
        if self._data_source is None or monotonic - self._data_source_at > SCHEMA_REFRESH_SECONDS:
            data_source = await self.client.retrieve_data_source(self.data_source_id)
            if _in_trash(data_source):
                raise NotionNotFound("The database is in the trash")
            self._data_source = data_source
            self._data_source_at = monotonic
            _LOGGER.debug(
                "%s: schema loaded (%s properties)",
                self.subentry.title,
                len(self._data_source.get("properties") or {}),
            )
        props = schema_properties(self._data_source)

        now = dt_util.utcnow()
        view_id = self.config.get(CONF_VIEW_ID)
        if view_id:
            if self._view is None or monotonic - self._view_at > SCHEMA_REFRESH_SECONDS:
                self._view = await self.client.retrieve_view(view_id)
                self._view_at = monotonic
                _LOGGER.debug(
                    "%s: view '%s' loaded, filter=%s sorts=%s",
                    self.subentry.title,
                    self._view.get("name"),
                    truncate(self._view.get("filter")),
                    truncate(self._view.get("sorts")),
                )
            base = self._view.get("filter")
            sorts = self._view.get("sorts") or default_sorts(self.config, props)
        else:
            base = build_filter(self.config, props, now)
            sorts = default_sorts(self.config, props)

        conditions = self._filter_conditions(props)
        filter_ = combine_filters(base, conditions)
        if filter_ is False and not view_id:
            filter_ = combine_filters(build_filter(self.config, props, now, flat=True), conditions)
        client_side = filter_ is False
        if client_side:
            # Too deeply nested for Notion (a view's own filter plus ours): filter here instead.
            _LOGGER.debug("%s: subentry filter applied after the query (too nested)", self.subentry.title)
            filter_ = base
        self.filter_mode = "client" if client_side else ("server" if conditions else "none")

        rows = await self.client.query_data_source(
            self.data_source_id,
            filter_=filter_,
            sorts=sorts,
            filter_properties=filter_property_ids(self.config, props),
        )
        # Only page objects with an id (defensive: a malformed or unexpected result is skipped).
        rows = [row for row in rows if row.get("object", "page") == "page" and row.get("id")]
        if client_side or conditions:
            # Also after a server-side filter: its date conditions are a day wider (DST/time zones).
            rows = [row for row in rows if self._row_matches(row, props)]
        rows = self._merge_recent_writes(rows)
        visible = drop_old_completed(rows, self.config, now)
        _LOGGER.debug(
            "%s: %s rows fetched, %s visible (%s old completed hidden)",
            self.subentry.title,
            len(rows),
            len(visible),
            len(rows) - len(visible),
        )

        columns = set(self.config.get(CONF_COLUMNS) or [])
        if self.config.get(CONF_ASSIGNEE_PROPERTY):
            columns.add(self.config[CONF_ASSIGNEE_PROPERTY])
        missing: set[str] = set()
        for row in visible:
            missing |= user_ids(row, columns)
        user_names = await resolve_user_names(self.client, missing)

        contents = await self._fetch_contents(visible) if self.config.get(CONF_SHOW_CONTENT) else {}

        events = self._diff(visible, user_names, props)
        return DatabaseData(self._data_source, visible, user_names, contents, events)

    def _today(self) -> date:
        return dt_util.now().date()

    def _filter_conditions(self, props: list[SchemaProperty]) -> list[dict[str, Any]]:
        return filter_conditions(self.config.get(CONF_FILTER), props, today=self._today(), me_id=self.me_id)

    def _row_matches(self, row: dict[str, Any], props: list[SchemaProperty]) -> bool:
        return row_matches(
            row,
            self.config.get(CONF_FILTER),
            props,
            today=self._today(),
            me_id=self.me_id,
            tz=dt_util.get_default_time_zone(),
        )

    async def _fetch_contents(self, rows: list[dict[str, Any]]) -> dict[str, str]:
        """Page content per visible row, fetched only for new or changed rows.

        A failing row keeps its last content (or none) instead of failing the update;
        an auth error still fails it.
        """
        now = dt_util.utcnow()
        kept: dict[str, _RowContent] = {}
        fetched = failed = 0
        for row in rows[:CONTENT_MAX_ROWS]:
            page_id = row["id"]
            edited = row.get("last_edited_time")
            cached = self._contents.get(page_id)
            reason = _content_stale(edited, cached, now)
            if reason:
                try:
                    response = await self.client.get_page_markdown(page_id)
                except NotionAuthError:
                    raise
                except NotionError as err:
                    failed += 1
                    _LOGGER.debug("%s: content of %s not readable: %s", self.subentry.title, page_id, err)
                    if cached is not None:
                        kept[page_id] = cached
                    continue
                result = convert_markdown(response.get("markdown") or "")
                cached = _RowContent(
                    edited=edited,
                    markdown=_cut_content(result.markdown, bool(response.get("truncated"))),
                    fetched=now,
                    expiring=result.has_expiring_files,
                )
                fetched += 1
                _LOGGER.debug(
                    "%s: content of %r fetched (%s): %s chars",
                    self.subentry.title,
                    object_title(row),
                    reason,
                    len(cached.markdown),
                )
            kept[page_id] = cached
        if len(rows) > CONTENT_MAX_ROWS:
            _LOGGER.debug(
                "%s: content shown for the first %s of %s rows",
                self.subentry.title,
                CONTENT_MAX_ROWS,
                len(rows),
            )
        if fetched or failed:
            _LOGGER.debug("%s: content fetched for %s rows, %s failed", self.subentry.title, fetched, failed)
        self._contents = kept
        return {page_id: c.markdown for page_id, c in kept.items() if c.markdown}

    def _merge_recent_writes(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Prefer rows written from HA when the query has not caught up yet."""
        if not self._recent_writes:
            return rows
        cutoff = time.monotonic() - RECENT_WRITE_SECONDS
        self._recent_writes = {k: v for k, v in self._recent_writes.items() if v[1] >= cutoff}
        by_id = {row["id"]: index for index, row in enumerate(rows)}
        for page_id, (page, _) in self._recent_writes.items():
            if page_id not in by_id:
                _LOGGER.debug(
                    "%s: keeping just written row %s not yet in query", self.subentry.title, page_id
                )
                rows.append(page)
                continue
            current = rows[by_id[page_id]]
            # last_edited_time is rounded to the minute: on a tie the written copy wins, so a query
            # that started before the write does not undo it on screen (for RECENT_WRITE_SECONDS).
            if (current.get("last_edited_time") or "") <= (page.get("last_edited_time") or ""):
                _LOGGER.debug(
                    "%s: query returned stale row %s, using written copy", self.subentry.title, page_id
                )
                rows[by_id[page_id]] = page
        return rows

    def _diff(
        self, rows: list[dict[str, Any]], user_names: dict[str, str], props: list[SchemaProperty]
    ) -> tuple[RowEvent, ...]:
        """Changes since the previous refresh; the first refresh only takes the baseline."""
        current = snapshots(rows, self.config, tz=dt_util.get_default_time_zone(), user_names=user_names)
        previous, self._previous = self._previous, current
        if previous is None:
            _LOGGER.debug("%s: change baseline taken (%s rows)", self.subentry.title, len(current))
            return ()
        done = schema_by_id(props).get(self.config.get(CONF_DONE_PROPERTY) or "")
        events = diff(
            previous,
            current,
            todo=bool(self.config.get(CONF_TODO_ENABLED)),
            done_property_name=done.name if done else None,
        )
        if events:
            _LOGGER.debug(
                "%s: changes %s",
                self.subentry.title,
                truncate([(e.type, e.title or e.count, list(e.changed)) for e in events]),
            )
        return tuple(events)

    @callback
    def _fire_events(self) -> None:
        """Fire the bus events of a refresh once, after its data is in place."""
        data = self.data
        if data is None or data is self._events_fired_for or not data.events:
            return
        self._events_fired_for = data
        for event in data.events:
            self.events_fired += 1
            self.hass.bus.async_fire(
                EVENT_ITEM,
                {
                    **event.as_dict(),
                    "config_entry_id": self.config_entry.entry_id,
                    "subentry_id": self.subentry.subentry_id,
                    "subentry_title": self.subentry.title,
                },
            )

    async def async_calendar_rows(
        self, start: datetime, end: datetime
    ) -> tuple[list[dict[str, Any]], dict[str, str]]:
        """Rows whose calendar date overlaps [start, end), queried for that window (cached briefly).

        Not limited to the rows of the todo list: completed rows are included, the subentry
        filter (and view) apply. A query returns at most MAX_QUERY_ROWS rows.
        """
        prop_id = self.config.get(CONF_CALENDAR_PROPERTY)
        if not prop_id or self._data_source is None:
            return [], {}
        props = schema_properties(self._data_source)
        if prop_id not in schema_by_id(props):
            # The date property was deleted in Notion: an empty calendar, not a failing query.
            return [], {}
        key = (start.isoformat(), end.isoformat())
        monotonic = time.monotonic()
        cached = self._calendar_cache.get(key)
        if cached and monotonic - cached[0] < CALENDAR_CACHE_SECONDS:
            return cached[1], cached[2]

        tz = dt_util.get_default_time_zone()
        first = (start.astimezone(tz).date() - timedelta(days=CALENDAR_RANGE_LOOKBACK_DAYS)).isoformat()
        # One day more after the window: Notion may compare a timed value by its UTC date, which for
        # time zones west of UTC can be the day after the local one.
        last = (end.astimezone(tz).date() + timedelta(days=1)).isoformat()
        window = [
            {"property": prop_id, "date": {"on_or_after": first}},
            {"property": prop_id, "date": {"on_or_before": last}},
        ]
        view_filter = self._view.get("filter") if self.config.get(CONF_VIEW_ID) and self._view else None
        conditions = self._filter_conditions(props)
        filter_ = combine_filters(view_filter, [*conditions, *window])
        client_side = filter_ is False
        if client_side:
            filter_ = combine_filters(None, window)
        rows = await self.client.query_data_source(
            self.data_source_id,
            filter_=filter_,
            sorts=[{"property": prop_id, "direction": "ascending"}],
            filter_properties=filter_property_ids(self.config, props),
        )
        if client_side or conditions:
            rows = [row for row in rows if self._row_matches(row, props)]
        kept = []
        for row in rows:
            span = calendar_span(row, prop_id, tz=tz)
            if span is None:
                continue
            span_start, span_end = _as_datetimes(span.start, span.end, tz)
            if span_start < end and span_end > start:
                kept.append(row)
        columns = set(self.config.get(CONF_COLUMNS) or [])
        missing: set[str] = set()
        for row in kept:
            missing |= user_ids(row, columns)
        user_names = await resolve_user_names(self.client, missing)
        if len(self._calendar_cache) > 8:
            self._calendar_cache.clear()
        self._calendar_cache[key] = (monotonic, kept, user_names)
        _LOGGER.debug(
            "%s: calendar %s – %s: %s rows (%s queried)",
            self.subentry.title,
            key[0],
            key[1],
            len(kept),
            len(rows),
        )
        return kept, user_names

    def apply_written_page(self, page: dict[str, Any]) -> None:
        """Use a create/update response right away (optimistic update).

        A row this list does not show yet is only added when it passes the subentry filter
        (one database can have several subentries with different filters).
        """
        self._calendar_cache.clear()
        present = self.row(page["id"]) is not None
        if not present and self.data is not None and not self._row_matches(page, self.data.props):
            return
        self._recent_writes[page["id"]] = (page, time.monotonic())
        if self.data is None:
            return
        rows = list(self.data.rows)
        for index, row in enumerate(rows):
            if row["id"] == page["id"]:
                rows[index] = page
                break
        else:
            rows.append(page)
        self.async_set_updated_data(replace(self.data, rows=rows, events=()))

    def row(self, page_id: str) -> dict[str, Any] | None:
        """Return a row by id."""
        if self.data is None:
            return None
        return next((row for row in self.data.rows if row["id"] == page_id), None)


@dataclass(slots=True)
class PageData:
    """A page, its parent schema and converted markdown."""

    page: dict[str, Any]
    data_source: dict[str, Any] | None
    markdown: MarkdownResult | None
    markdown_truncated: bool
    markdown_fetched: datetime | None
    user_names: dict[str, str] = field(default_factory=dict)

    @property
    def schema_by_id(self) -> dict[str, SchemaProperty]:
        """Parent data source schema by property id."""
        if not self.data_source:
            return {}
        return {prop.id: prop for prop in schema_properties(self.data_source)}


class NotionPageCoordinator(_NotionCoordinator[PageData]):
    """Polls a page; fetches markdown only when it may have changed."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: NotionConfigEntry,
        subentry: ConfigSubentry,
        client: NotionClient,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(hass, entry, subentry, client, DEFAULT_PAGE_SCAN_INTERVAL)
        self.page_id: str = self.config[CONF_PAGE_ID]
        self._data_source: dict[str, Any] | None = None
        self._data_source_at = 0.0
        self._markdown: MarkdownResult | None = None
        self._markdown_truncated = False
        self._markdown_fetched: datetime | None = None
        self._markdown_edited: str | None = None

    async def _fetch(self) -> PageData:
        page = await self.client.retrieve_page(self.page_id)
        if _in_trash(page):
            raise NotionNotFound("The page is in the trash")
        parent = page.get("parent") or {}
        monotonic = time.monotonic()
        if parent.get("type") == "data_source_id" and (
            self._data_source is None or monotonic - self._data_source_at > SCHEMA_REFRESH_SECONDS
        ):
            try:
                self._data_source = await self.client.retrieve_data_source(parent["data_source_id"])
            except NotionAuthError:
                raise
            except NotionError as err:
                _LOGGER.debug("%s: parent schema not readable: %s", self.subentry.title, err)
                self._data_source = None
            self._data_source_at = monotonic

        selected = set(self.config.get(CONF_PROPERTIES) or [])
        user_names = await resolve_user_names(self.client, user_ids(page, selected))

        if self.config.get(CONF_SHOW_MARKDOWN, True):
            reason = self._markdown_reason(page)
            if reason:
                response = await self.client.get_page_markdown(self.page_id)
                self._markdown = convert_markdown(response.get("markdown") or "")
                self._markdown_truncated = bool(response.get("truncated"))
                self._markdown_fetched = dt_util.utcnow()
                self._markdown_edited = page.get("last_edited_time")
                _LOGGER.debug(
                    "%s: markdown fetched (%s): %s chars in, %s chars out, truncated=%s, expiring files=%s, unknown tags=%s",
                    self.subentry.title,
                    reason,
                    len(response.get("markdown") or ""),
                    len(self._markdown.markdown),
                    self._markdown_truncated,
                    self._markdown.has_expiring_files,
                    sorted(self._markdown.unknown_tags) or "none",
                )
            else:
                _LOGGER.debug("%s: page unchanged, markdown not refetched", self.subentry.title)

        return PageData(
            page=page,
            data_source=self._data_source,
            markdown=self._markdown,
            markdown_truncated=self._markdown_truncated,
            markdown_fetched=self._markdown_fetched,
            user_names=user_names,
        )

    def _markdown_reason(self, page: dict[str, Any]) -> str | None:
        """Return why markdown should be fetched, or None to skip."""
        if self._markdown is None or self._markdown_fetched is None:
            return "first fetch"
        edited_raw = page.get("last_edited_time")
        if edited_raw != self._markdown_edited:
            return "last_edited_time changed"
        edited = parse_notion_date(edited_raw)
        if isinstance(edited, datetime) and edited >= self._markdown_fetched - timedelta(
            seconds=MARKDOWN_EDIT_GRACE_SECONDS
        ):
            return "edited close to last fetch"
        age = (dt_util.utcnow() - self._markdown_fetched).total_seconds()
        if self._markdown.has_expiring_files and age > MARKDOWN_FILE_REFRESH_SECONDS:
            return "file links about to expire"
        return None

    def apply_written_page(self, page: dict[str, Any]) -> None:
        """Use an update response right away; the markdown is kept (writes change properties only)."""
        if self.data is None or page.get("id") != self.page_id:
            return
        self.async_set_updated_data(replace(self.data, page=page))
