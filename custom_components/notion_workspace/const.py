"""Constants for the Notion Workspace integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "notion_workspace"

NOTION_API_BASE: Final = "https://api.notion.com/v1"
NOTION_VERSION: Final = "2026-03-11"
OAUTH_AUTHORIZE_URL: Final = "https://api.notion.com/v1/oauth/authorize"
OAUTH_TOKEN_URL: Final = "https://api.notion.com/v1/oauth/token"

# Main entry
CONF_AUTH_TYPE: Final = "auth_type"
AUTH_TOKEN: Final = "token"
AUTH_OAUTH: Final = "oauth"
CONF_API_TOKEN: Final = "api_token"
CONF_WORKSPACE_NAME: Final = "workspace_name"
CONF_USER_ID: Final = "user_id"

# Debug mode: off by default since 0.2.3 (it was on in 0.1.0–0.2.2).
CONF_DEBUG: Final = "debug"
DEFAULT_DEBUG: Final = False

# Subentry types
SUBENTRY_DATABASE: Final = "database"
SUBENTRY_PAGE: Final = "page"

# Shared subentry keys
CONF_SCAN_INTERVAL: Final = "scan_interval"

# Database subentry
CONF_DATA_SOURCE_ID: Final = "data_source_id"
CONF_DATABASE_ID: Final = "database_id"
CONF_VIEW_ID: Final = "view_id"
CONF_COLUMNS: Final = "columns"
CONF_TODO_ENABLED: Final = "todo_enabled"
CONF_TITLE_PROPERTY: Final = "title_property"
CONF_DONE_PROPERTY: Final = "done_property"
CONF_DONE_VALUES: Final = "done_values"
CONF_OPEN_VALUE: Final = "open_value"
CONF_DUE_PROPERTY: Final = "due_property"
CONF_DESCRIPTION_PROPERTY: Final = "description_property"
CONF_ASSIGNEE_PROPERTY: Final = "assignee_property"
CONF_COMPLETED_DAYS: Final = "completed_days"
CONF_SHOW_CONTENT: Final = "show_content"

DEFAULT_DATABASE_SCAN_INTERVAL: Final = 60
# Row page content (v0.2): fetched for at most this many visible rows, each cut to
# this many characters. Notion's markdown endpoint costs one request per row.
CONTENT_MAX_ROWS: Final = 50
CONTENT_MAX_CHARS: Final = 6000
DEFAULT_COMPLETED_DAYS: Final = 1
MIN_SCAN_INTERVAL: Final = 15

# Page subentry
CONF_PAGE_ID: Final = "page_id"
CONF_SHOW_MARKDOWN: Final = "show_markdown"
CONF_PROPERTIES: Final = "properties"
CONF_PROPERTY_META: Final = "property_meta"

DEFAULT_PAGE_SCAN_INTERVAL: Final = 120

# Page metadata exposed as pseudo-properties (not real Notion property ids).
META_PREFIX: Final = "meta:"
META_CREATED_TIME: Final = "meta:created_time"
META_LAST_EDITED_TIME: Final = "meta:last_edited_time"
META_CREATED_BY: Final = "meta:created_by"
META_LAST_EDITED_BY: Final = "meta:last_edited_by"
META_PROPERTIES: Final = (
    META_CREATED_TIME,
    META_LAST_EDITED_TIME,
    META_CREATED_BY,
    META_LAST_EDITED_BY,
)

# Selector value used for "no property" in optional dropdowns.
NONE_VALUE: Final = "__none__"

# How often cached schemas/views are refreshed.
SCHEMA_REFRESH_SECONDS: Final = 3600
# Notion-hosted file URLs expire after an hour, refetch markdown before that.
MARKDOWN_FILE_REFRESH_SECONDS: Final = 45 * 60
# last_edited_time is rounded to the minute, so recent edits may hide more edits.
MARKDOWN_EDIT_GRACE_SECONDS: Final = 120

MAX_QUERY_ROWS: Final = 500

# 0.3.0
# Database subentry: filter built in the UI (see filters.py) and calendar date property.
CONF_FILTER: Final = "filter"
CONF_CALENDAR_PROPERTY: Final = "calendar_property"
# Page subentry: properties shown as editable entities instead of read-only sensors.
CONF_EDITABLE: Final = "editable_properties"

# Events: more changed rows than this in one refresh fire a single bulk_change event.
EVENT_BULK_THRESHOLD: Final = 20
EVENT_ITEM: Final = "notion_workspace_item_event"
EVENT_ITEM_ADDED: Final = "item_added"
EVENT_ITEM_REMOVED: Final = "item_removed"
EVENT_ITEM_COMPLETED: Final = "item_completed"
EVENT_ITEM_REOPENED: Final = "item_reopened"
EVENT_ITEM_CHANGED: Final = "item_changed"
EVENT_BULK_CHANGE: Final = "bulk_change"
EVENT_TYPES: Final = (
    EVENT_ITEM_ADDED,
    EVENT_ITEM_REMOVED,
    EVENT_ITEM_COMPLETED,
    EVENT_ITEM_REOPENED,
    EVENT_ITEM_CHANGED,
    EVENT_BULK_CHANGE,
)

# Calendar: timed events without an end get this length; window queries are cached this long.
CALENDAR_DEFAULT_MINUTES: Final = 60
CALENDAR_CACHE_SECONDS: Final = 60
# Rows with a date range can start before the requested window; query this much earlier.
CALENDAR_RANGE_LOOKBACK_DAYS: Final = 31

# Actions
SERVICE_SET_PROPERTY: Final = "set_property"
SERVICE_CREATE_ITEM: Final = "create_item"
