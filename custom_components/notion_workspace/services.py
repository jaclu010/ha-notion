"""Actions: set_property (edit fields of a row or page) and create_item (new row)."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

import probatio as vol
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .api import NotionAuthError, NotionClient, NotionError, NotionNotFound, truncate
from .const import (
    CONF_DESCRIPTION_PROPERTY,
    CONF_TITLE_PROPERTY,
    CONF_USER_ID,
    DOMAIN,
    SERVICE_CREATE_ITEM,
    SERVICE_SET_PROPERTY,
)
from .coordinator import NotionDatabaseCoordinator, NotionPageCoordinator
from .mapping import SchemaProperty, schema_by_id, schema_properties, strip_column_line, todo_fields
from .properties import rich_text_payload
from .writing import (
    WriteContext,
    WriteError,
    find_property,
    markdown_blocks,
    normalize_id,
    properties_payload,
)

if TYPE_CHECKING:
    from . import NotionConfigEntry, NotionRuntimeData

_LOGGER = logging.getLogger(__name__)

ATTR_ITEM = "item"
ATTR_ENTITY_ID = "entity_id"
ATTR_DATABASE = "database"
ATTR_PROPERTY = "property"
ATTR_VALUE = "value"
ATTR_PROPERTIES = "properties"
ATTR_CREATE_OPTIONS = "create_options"
ATTR_TITLE = "title"
ATTR_CONTENT = "content"
ATTR_ICON = "icon"

SET_PROPERTY_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ITEM): cv.string,
        vol.Optional(ATTR_ENTITY_ID): cv.entity_id,
        vol.Optional(ATTR_PROPERTY): cv.string,
        vol.Optional(ATTR_VALUE): vol.Any(None, str, int, float, bool, list, dict),
        vol.Optional(ATTR_PROPERTIES): dict,
        vol.Optional(ATTR_CREATE_OPTIONS, default=False): cv.boolean,
    }
)

CREATE_ITEM_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ENTITY_ID): cv.entity_id,
        vol.Optional(ATTR_DATABASE): cv.string,
        vol.Required(ATTR_TITLE): cv.string,
        vol.Optional(ATTR_PROPERTIES): dict,
        vol.Optional(ATTR_CONTENT): cv.string,
        vol.Optional(ATTR_ICON): cv.string,
        vol.Optional(ATTR_CREATE_OPTIONS, default=False): cv.boolean,
    }
)


def _invalid(key: str, **placeholders: Any) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={k: str(v) for k, v in placeholders.items()},
    )


def _write_failed(err: NotionError) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="write_failed",
        translation_placeholders={"error": str(err)},
    )


def _write_error(
    err: NotionError, props: list[SchemaProperty], payload: Mapping[str, Any]
) -> HomeAssistantError:
    """The error for a rejected write.

    From API version 2026-12-01 Notion rejects more than one person or file in a property that is
    limited to one. The schema does not say which properties are, so a validation error on a write
    that set several is reported as that.
    """
    if err.code == "validation_error":
        by_id = schema_by_id(props)
        for key, value in payload.items():
            if isinstance(value, dict) and any(
                len(value.get(kind) or []) > 1 for kind in ("people", "files")
            ):
                prop = by_id.get(key)
                return _invalid("single_entry_property", property=prop.name if prop else key, error=str(err))
    return _write_failed(err)


def _loaded_entries(hass: HomeAssistant) -> list[NotionConfigEntry]:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise _invalid("integration_not_loaded")
    return entries


def _runtime(entry: NotionConfigEntry) -> NotionRuntimeData:
    return entry.runtime_data


def _coordinator_for_entity(
    hass: HomeAssistant, entity_id: str
) -> tuple[NotionConfigEntry, NotionDatabaseCoordinator | NotionPageCoordinator]:
    """The subentry coordinator an entity of this integration belongs to."""
    entity = er.async_get(hass).async_get(entity_id)
    if entity is None or entity.platform != DOMAIN or not entity.config_subentry_id:
        raise _invalid("not_notion_entity", entity_id=entity_id)
    for entry in _loaded_entries(hass):
        if entry.entry_id == entity.config_entry_id:
            coordinator = _runtime(entry).coordinators.get(entity.config_subentry_id)
            if coordinator is not None:
                return entry, coordinator
    raise _invalid("not_notion_entity", entity_id=entity_id)


def _context(
    entry: NotionConfigEntry, coordinator: NotionDatabaseCoordinator | NotionPageCoordinator, create: bool
) -> WriteContext:
    return WriteContext(
        tz=dt_util.get_default_time_zone(),
        users=_runtime(entry).client.known_users(),
        me_id=_me_id(entry),
        create_options=create,
    )


def _me_id(entry: NotionConfigEntry) -> str | None:
    return entry.data.get(CONF_USER_ID)


async def _ensure_users(
    entry: NotionConfigEntry, values: Mapping[str, Any], props: list[SchemaProperty]
) -> None:
    """Load the workspace's users when a people property is written by name."""
    for key in values:
        try:
            prop = find_property(props, key)
        except WriteError:
            continue
        if prop.type == "people":
            await _runtime(entry).client.list_users()
            return


async def _locate_row(
    hass: HomeAssistant, page_id: str, scope: NotionDatabaseCoordinator | None
) -> tuple[NotionConfigEntry, NotionDatabaseCoordinator | NotionPageCoordinator, dict[str, Any] | None]:
    """Find the subentry a page id belongs to: a page subentry, or a database it is a row of."""
    entries = _loaded_entries(hass)
    for entry in entries:
        for coordinator in _runtime(entry).coordinators.values():
            if scope is not None and coordinator is not scope:
                continue
            if isinstance(coordinator, NotionPageCoordinator) and coordinator.page_id == page_id:
                return entry, coordinator, None
            if isinstance(coordinator, NotionDatabaseCoordinator) and (row := coordinator.row(page_id)):
                return entry, coordinator, row
    # Not shown right now (filtered out, or an old completed row): ask Notion for its parent.
    for entry in entries:
        databases = [
            c
            for c in _runtime(entry).coordinators.values()
            if isinstance(c, NotionDatabaseCoordinator) and (scope is None or c is scope)
        ]
        if not databases:
            continue
        try:
            page = await _runtime(entry).client.retrieve_page(page_id)
        except NotionAuthError as err:
            raise _write_failed(err) from err
        except NotionNotFound:
            continue
        except NotionError as err:
            raise _write_failed(err) from err
        parent = (page.get("parent") or {}).get("data_source_id")
        for coordinator in databases:
            if coordinator.data_source_id == parent:
                return entry, coordinator, None
    raise _invalid("not_configured", item=page_id)


def _schema(coordinator: NotionDatabaseCoordinator | NotionPageCoordinator) -> list[SchemaProperty]:
    data = coordinator.data
    if data is None:
        raise _invalid("not_loaded_subentry", name=coordinator.subentry.title)
    if isinstance(coordinator, NotionDatabaseCoordinator):
        return data.props
    if data.data_source:
        return schema_properties(data.data_source)
    # A standalone page: its own properties (usually just the title).
    return [
        SchemaProperty(prop["id"], name, prop.get("type", ""), {})
        for name, prop in (data.page.get("properties") or {}).items()
        if "id" in prop
    ]


def apply_written_page(hass: HomeAssistant, page: dict[str, Any]) -> None:
    """Show a written page right away in every subentry that has it."""
    parent = (page.get("parent") or {}).get("data_source_id")
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        for coordinator in _runtime(entry).coordinators.values():
            if (
                isinstance(coordinator, NotionDatabaseCoordinator)
                and coordinator.data_source_id == parent
                or isinstance(coordinator, NotionPageCoordinator)
                and coordinator.page_id == page.get("id")
            ):
                coordinator.apply_written_page(page)


async def write_properties(
    hass: HomeAssistant,
    entry: NotionConfigEntry,
    coordinator: NotionDatabaseCoordinator | NotionPageCoordinator,
    page_id: str,
    values: Mapping[str, Any],
    *,
    create_options: bool = False,
    row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate, write one PATCH and apply the result. Shared by the action and the page entities."""
    props = _schema(coordinator)
    await _ensure_users(entry, values, props)
    try:
        payload = properties_payload(props, values, _context(entry, coordinator, create_options))
    except WriteError as err:
        raise _invalid(err.key, **err.placeholders) from err
    if isinstance(coordinator, NotionDatabaseCoordinator) and row is not None:
        _strip_generated_description(coordinator, row, values, props, payload)
    _LOGGER.debug("%s: set %s -> %s", coordinator.subentry.title, page_id, truncate(payload))
    try:
        page = await _runtime(entry).client.update_page(page_id, payload)
    except NotionError as err:
        raise _write_error(err, props, payload) from err
    apply_written_page(hass, page)
    return page


def _strip_generated_description(
    coordinator: NotionDatabaseCoordinator,
    row: dict[str, Any],
    values: Mapping[str, Any],
    props: list[SchemaProperty],
    payload: dict[str, Any],
) -> None:
    """A todo description copied from HA includes the generated column line: keep it out of Notion."""
    desc_id = coordinator.config.get(CONF_DESCRIPTION_PROPERTY)
    data = coordinator.data
    if not desc_id or desc_id not in payload or data is None:
        return
    key = next(k for k in values if find_property(props, k).id == desc_id)
    old = todo_fields(
        row,
        coordinator.config,
        tz=dt_util.get_default_time_zone(),
        user_names=data.user_names,
        schema=schema_by_id(props),
    )
    text = strip_column_line(str(values[key] or ""), old.column_line)
    payload[desc_id] = properties_payload(props, {desc_id: text})[desc_id]


async def _async_set_property(call: ServiceCall) -> None:
    hass = call.hass
    data = call.data
    values: dict[str, Any] = dict(data.get(ATTR_PROPERTIES) or {})
    if ATTR_PROPERTY in data:
        if data[ATTR_PROPERTY] in values:
            raise _invalid("duplicate_property", property=data[ATTR_PROPERTY])
        values[data[ATTR_PROPERTY]] = data.get(ATTR_VALUE)
    if not values:
        raise _invalid("no_property")

    scope: NotionDatabaseCoordinator | None = None
    item = data.get(ATTR_ITEM)
    if ATTR_ENTITY_ID in data:
        entry, coordinator = _coordinator_for_entity(hass, data[ATTR_ENTITY_ID])
        if isinstance(coordinator, NotionPageCoordinator):
            page_id = normalize_id(item) if item else coordinator.page_id
            if page_id != coordinator.page_id:
                raise _invalid("item_not_in_subentry", item=item, name=coordinator.subentry.title)
            await write_properties(
                hass, entry, coordinator, page_id, values, create_options=data[ATTR_CREATE_OPTIONS]
            )
            return
        scope = coordinator
        if not item:
            raise _invalid("item_required")
    if not item:
        raise _invalid("item_required")
    page_id = normalize_id(item)
    if page_id is None:
        raise _invalid("invalid_item", item=item)
    entry, coordinator, row = await _locate_row(hass, page_id, scope)
    await write_properties(
        hass, entry, coordinator, page_id, values, create_options=data[ATTR_CREATE_OPTIONS], row=row
    )


def _database_for_call(
    hass: HomeAssistant, data: Mapping[str, Any]
) -> tuple[NotionConfigEntry, NotionDatabaseCoordinator]:
    if ATTR_ENTITY_ID in data:
        entry, coordinator = _coordinator_for_entity(hass, data[ATTR_ENTITY_ID])
        if not isinstance(coordinator, NotionDatabaseCoordinator):
            raise _invalid("not_a_database", name=coordinator.subentry.title)
        return entry, coordinator
    key = str(data.get(ATTR_DATABASE) or "").strip()
    if not key:
        raise _invalid("database_required")
    wanted = normalize_id(key)
    for entry in _loaded_entries(hass):
        for subentry_id, coordinator in _runtime(entry).coordinators.items():
            if not isinstance(coordinator, NotionDatabaseCoordinator):
                continue
            if key in (subentry_id, coordinator.subentry.title) or (
                wanted and wanted == coordinator.data_source_id
            ):
                return entry, coordinator
    raise _invalid("database_not_found", database=key)


async def _async_create_item(call: ServiceCall) -> ServiceResponse:
    hass = call.hass
    data = call.data
    entry, coordinator = _database_for_call(hass, data)
    props = _schema(coordinator)
    values: dict[str, Any] = dict(data.get(ATTR_PROPERTIES) or {})
    await _ensure_users(entry, values, props)
    title_id = coordinator.config.get(CONF_TITLE_PROPERTY) or "title"
    title_prop = schema_by_id(props).get(title_id) or next((p for p in props if p.type == "title"), None)
    title_key = title_prop.id if title_prop is not None else title_id
    try:
        payload = properties_payload(props, values, _context(entry, coordinator, data[ATTR_CREATE_OPTIONS]))
    except WriteError as err:
        raise _invalid(err.key, **err.placeholders) from err
    if title_key in payload:
        raise _invalid("duplicate_property", property=title_prop.name if title_prop else title_key)
    payload = {title_key: {"title": rich_text_payload(data[ATTR_TITLE])}, **payload}
    children = markdown_blocks(data.get(ATTR_CONTENT))
    _LOGGER.debug(
        "%s: create item %r -> %s (+%s blocks)",
        coordinator.subentry.title,
        data[ATTR_TITLE],
        truncate(payload),
        len(children),
    )
    client: NotionClient = _runtime(entry).client
    try:
        page = await client.create_page(
            coordinator.data_source_id, payload, children=children, icon=data.get(ATTR_ICON) or None
        )
    except NotionError as err:
        raise _write_error(err, props, payload) from err
    apply_written_page(hass, page)
    return {"id": page.get("id"), "url": page.get("url")}


def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions (once, for all entries)."""
    hass.services.async_register(
        DOMAIN, SERVICE_SET_PROPERTY, _async_set_property, schema=SET_PROPERTY_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CREATE_ITEM,
        _async_create_item,
        schema=CREATE_ITEM_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
