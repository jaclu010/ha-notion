"""1.0: repairs for databases and pages Notion no longer lets us read, no orphaned devices or
entities, and editable page properties limited to types that have an entity."""

from __future__ import annotations

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.notion_workspace.const import (
    CONF_EDITABLE,
    CONF_PROPERTIES,
    CONF_PROPERTY_META,
    DOMAIN,
    NOTION_API_BASE,
    SUBENTRY_DATABASE,
    SUBENTRY_PAGE,
)
from custom_components.notion_workspace.coordinator import inaccessible_issue_id
from tests.fixtures import DATA_SOURCE, DATA_SOURCE_ID, PAGE, PAGE_ID, ROW_ID_1, clone
from tests.ha.common import mock_entry, mock_notion, page_subentry_data

NOT_FOUND = {"object": "error", "status": 404, "code": "object_not_found", "message": "Could not find"}
RESTRICTED = {"object": "error", "status": 403, "code": "restricted_resource", "message": "No access"}


async def _start(hass: HomeAssistant, entry: MockConfigEntry) -> MockConfigEntry:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _subentry_id(entry: MockConfigEntry, subentry_type: str) -> str:
    return next(s.subentry_id for s in entry.subentries.values() if s.subentry_type == subentry_type)


async def _refresh(hass: HomeAssistant, entry: MockConfigEntry, subentry_id: str) -> None:
    await entry.runtime_data.coordinators[subentry_id].async_refresh()
    await hass.async_block_till_done()


async def test_database_unshared_raises_repair_and_recovers(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_notion(aioclient_mock)
    entry = await _start(hass, mock_entry())
    database = _subentry_id(entry, SUBENTRY_DATABASE)
    coordinator = entry.runtime_data.coordinators[database]
    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, inaccessible_issue_id(database)) is None

    # The database is no longer shared: the query answers 404 (the cached schema is still used).
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{NOTION_API_BASE}/data_sources/{DATA_SOURCE_ID}/query", status=404, json=NOT_FOUND)
    mock_notion(aioclient_mock)
    await _refresh(hass, entry, database)
    issue = issues.async_get_issue(DOMAIN, inaccessible_issue_id(database))
    assert issue is not None
    assert issue.translation_key == "inaccessible_database"
    assert issue.translation_placeholders == {"name": "Household"}
    assert hass.states.get("todo.household").state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.household_table").state == STATE_UNAVAILABLE
    # The page of the same entry is not affected, and no reauth is started.
    assert hass.states.get("sensor.house_manual_content").state != STATE_UNAVAILABLE
    assert not list(entry.async_get_active_flows(hass, {"reauth"}))
    assert coordinator.last_exception.translation_key == "inaccessible"

    # Shared again: the issue goes away and the entities come back.
    aioclient_mock.clear_requests()
    mock_notion(aioclient_mock)
    await _refresh(hass, entry, database)
    assert issues.async_get_issue(DOMAIN, inaccessible_issue_id(database)) is None
    assert hass.states.get("todo.household").state != STATE_UNAVAILABLE


async def test_restricted_page_raises_repair(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{NOTION_API_BASE}/pages/{PAGE_ID}", status=403, json=RESTRICTED)
    mock_notion(aioclient_mock)
    entry = await _start(hass, mock_entry())
    page = _subentry_id(entry, SUBENTRY_PAGE)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, inaccessible_issue_id(page))
    assert issue is not None and issue.translation_key == "inaccessible_page"
    assert hass.states.get("sensor.house_manual_content").state == STATE_UNAVAILABLE
    # The database of the same entry still works.
    assert hass.states.get("todo.household").state != STATE_UNAVAILABLE


async def test_page_in_trash_raises_repair(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """A page moved to the trash can still be read; it is treated like a removed page."""
    aioclient_mock.get(f"{NOTION_API_BASE}/pages/{PAGE_ID}", json={**clone(PAGE), "in_trash": True})
    mock_notion(aioclient_mock)
    entry = await _start(hass, mock_entry())
    page = _subentry_id(entry, SUBENTRY_PAGE)
    assert ir.async_get(hass).async_get_issue(DOMAIN, inaccessible_issue_id(page)) is not None
    assert hass.states.get("sensor.house_manual_content").state == STATE_UNAVAILABLE


async def test_database_in_trash_raises_repair(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(
        f"{NOTION_API_BASE}/data_sources/{DATA_SOURCE_ID}", json={**clone(DATA_SOURCE), "in_trash": True}
    )
    mock_notion(aioclient_mock)
    entry = await _start(hass, mock_entry())
    database = _subentry_id(entry, SUBENTRY_DATABASE)
    assert ir.async_get(hass).async_get_issue(DOMAIN, inaccessible_issue_id(database)) is not None
    assert hass.states.get("todo.household").state == STATE_UNAVAILABLE


async def test_other_errors_raise_no_repair(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(
        f"{NOTION_API_BASE}/data_sources/{DATA_SOURCE_ID}/query",
        status=400,
        json={"object": "error", "status": 400, "code": "validation_error", "message": "bad filter"},
    )
    mock_notion(aioclient_mock)
    entry = await _start(hass, mock_entry())
    database = _subentry_id(entry, SUBENTRY_DATABASE)
    assert ir.async_get(hass).async_get_issue(DOMAIN, inaccessible_issue_id(database)) is None
    assert hass.states.get("todo.household").state == STATE_UNAVAILABLE


async def test_removing_subentry_removes_device_entities_and_issue(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{NOTION_API_BASE}/pages/{PAGE_ID}", status=404, json=NOT_FOUND)
    mock_notion(aioclient_mock)
    entry = await _start(hass, mock_entry())
    page = _subentry_id(entry, SUBENTRY_PAGE)
    devices, entities = dr.async_get(hass), er.async_get(hass)
    device = devices.async_get_device_by_identifier((DOMAIN, page), entry.entry_id)
    assert device is not None
    assert er.async_entries_for_device(entities, device.id)
    assert ir.async_get(hass).async_get_issue(DOMAIN, inaccessible_issue_id(page)) is not None

    assert hass.config_entries.async_remove_subentry(entry, page)
    await hass.async_block_till_done()
    assert devices.async_get_device_by_identifier((DOMAIN, page), entry.entry_id) is None
    assert not [
        e for e in er.async_entries_for_config_entry(entities, entry.entry_id) if e.config_subentry_id == page
    ]
    # The reload after the removal cleans up the repair issue of the removed page.
    assert ir.async_get(hass).async_get_issue(DOMAIN, inaccessible_issue_id(page)) is None
    assert hass.states.get("todo.household").state != STATE_UNAVAILABLE


async def test_removing_entry_removes_issues(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{NOTION_API_BASE}/pages/{PAGE_ID}", status=404, json=NOT_FOUND)
    mock_notion(aioclient_mock)
    entry = await _start(hass, mock_entry())
    page = _subentry_id(entry, SUBENTRY_PAGE)
    assert ir.async_get(hass).async_get_issue(DOMAIN, inaccessible_issue_id(page)) is not None
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, inaccessible_issue_id(page)) is None


async def test_stale_devices_and_entities_removed_at_setup(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Left-overs (a device of a subentry removed while HA was stopped, a property that is no longer
    selected, a calendar turned off) are removed when the entry is set up."""
    mock_notion(aioclient_mock)
    entry = mock_entry()
    entry.add_to_hass(hass)
    page = _subentry_id(entry, SUBENTRY_PAGE)
    database = _subentry_id(entry, SUBENTRY_DATABASE)
    devices, entities = dr.async_get(hass), er.async_get(hass)
    ghost = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, "01GHOST")})
    kept_device = devices.async_get_or_create(
        config_entry_id=entry.entry_id, config_subentry_id=page, identifiers={(DOMAIN, page)}
    )
    old_property = entities.async_get_or_create(
        "sensor", DOMAIN, f"{page}_prop_meta:created_time", config_entry=entry, config_subentry_id=page
    )
    old_calendar = entities.async_get_or_create(
        "calendar", DOMAIN, f"{database}_calendar", config_entry=entry, config_subentry_id=database
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert devices.async_get(ghost.id) is None
    assert devices.async_get(kept_device.id) is not None
    assert entities.async_get(old_property.entity_id) is None
    assert entities.async_get(old_calendar.entity_id) is None
    # Current entities stay.
    assert hass.states.get("sensor.house_manual_created_by") is not None
    assert hass.states.get("todo.household") is not None


async def test_multi_select_marked_editable_stays_a_sensor(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Multi-select and people have no editable entity: a property picked as editable anyway (possible in
    0.3) stays a read-only sensor instead of disappearing."""
    page_data = page_subentry_data()
    page_data[CONF_PROPERTIES] = [*page_data[CONF_PROPERTIES], "tags"]
    page_data[CONF_EDITABLE] = ["tags"]
    page_data[CONF_PROPERTY_META] = {
        **page_data[CONF_PROPERTY_META],
        "tags": {"name": "Taggar", "type": "multi_select", "kind": "text"},
    }
    page_obj = clone(PAGE)
    page_obj["properties"]["Taggar"] = {
        "id": "tags",
        "type": "multi_select",
        "multi_select": [{"name": "El"}],
    }
    aioclient_mock.get(f"{NOTION_API_BASE}/pages/{PAGE_ID}", json=page_obj)
    mock_notion(aioclient_mock)
    entry = _entry_with_page_data(mock_entry(), page_data)
    await _start(hass, entry)
    assert hass.states.get("sensor.house_manual_taggar").state == "El"


def _entry_with_page_data(entry: MockConfigEntry, page_data: dict) -> MockConfigEntry:
    from homeassistant.config_entries import ConfigSubentryData

    subentries = []
    for subentry in entry.subentries.values():
        subentries.append(
            ConfigSubentryData(
                data=page_data if subentry.subentry_type == SUBENTRY_PAGE else dict(subentry.data),
                subentry_type=subentry.subentry_type,
                title=subentry.title,
                unique_id=subentry.unique_id,
            )
        )
    return MockConfigEntry(
        domain=DOMAIN,
        title=entry.title,
        unique_id=entry.unique_id,
        minor_version=entry.minor_version,
        data=dict(entry.data),
        subentries_data=subentries,
    )


async def test_deleted_due_and_calendar_property_keep_the_list_working(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The due date (also the calendar's date) is deleted in Notion: the query no longer sorts on it
    or asks for it, the list keeps working and the calendar is empty instead of failing."""
    from datetime import timedelta

    from homeassistant.util import dt as dt_util

    source = clone(DATA_SOURCE)
    del source["properties"]["Förfaller"]
    aioclient_mock.get(f"{NOTION_API_BASE}/data_sources/{DATA_SOURCE_ID}", json=source)
    mock_notion(aioclient_mock)
    entry = await _start(hass, mock_entry({"calendar_property": "due%3F"}))
    assert hass.states.get("todo.household").state == "1"
    query = next(c for c in aioclient_mock.mock_calls if c[0] == "POST" and "/query" in str(c[1]))
    assert "due%3F" not in str(query[1])
    assert all(sort.get("property") != "due%3F" for sort in query[2].get("sorts", []))
    database = _subentry_id(entry, SUBENTRY_DATABASE)
    start = dt_util.now()
    rows, _ = await entry.runtime_data.coordinators[database].async_calendar_rows(
        start, start + timedelta(days=7)
    )
    assert rows == []


async def test_single_entry_people_property_gets_a_clear_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """API 2026-12-01 readiness: more than one person in a one-person property is explained."""
    mock_notion(aioclient_mock)
    entry = mock_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    aioclient_mock.patch(
        f"{NOTION_API_BASE}/pages/{ROW_ID_1}",
        status=400,
        json={"code": "validation_error", "message": "Property is limited to one person."},
    )
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "set_property",
            {"item": ROW_ID_1, "property": "Ansvarig", "value": ["Testa Testsson", "Prova Provsson"]},
            blocking=True,
        )
    assert err.value.translation_key == "single_entry_property"
    assert err.value.translation_placeholders["property"] == "Ansvarig"

    # A validation error on a write with one person stays the general error.
    aioclient_mock.clear_requests()
    mock_notion(aioclient_mock)
    aioclient_mock.patch(
        f"{NOTION_API_BASE}/pages/{ROW_ID_1}", status=400, json={"code": "validation_error", "message": "bad"}
    )
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN,
            "set_property",
            {"item": ROW_ID_1, "property": "Ansvarig", "value": "Prova Provsson"},
            blocking=True,
        )
    assert err.value.translation_key == "write_failed"
