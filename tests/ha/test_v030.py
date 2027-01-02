"""Events, filters with several subentries per database, the 1.3 migration, calendars and editable page
properties (v0.3.0)."""

from __future__ import annotations

from datetime import date

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.notion_workspace.const import (
    AUTH_TOKEN,
    CONF_API_TOKEN,
    CONF_AUTH_TYPE,
    CONF_CALENDAR_PROPERTY,
    CONF_EDITABLE,
    CONF_FILTER,
    CONF_PAGE_ID,
    CONF_PROPERTIES,
    CONF_PROPERTY_META,
    CONF_SCAN_INTERVAL,
    CONF_SHOW_MARKDOWN,
    CONF_USER_ID,
    DOMAIN,
    EVENT_ITEM,
    NOTION_API_BASE,
    SUBENTRY_DATABASE,
    SUBENTRY_PAGE,
)
from custom_components.notion_workspace.coordinator import NotionDatabaseCoordinator
from custom_components.notion_workspace.filters import subentry_unique_id
from tests.fixtures import (
    DATA_SOURCE,
    DATA_SOURCE_ID,
    OPT_DONE,
    OPT_IN_PROGRESS,
    ROW_ID_1,
    ROW_ID_2,
    USER_ID,
    USER_ID_2,
    clone,
    row,
)
from tests.ha.common import database_subentry_data, mock_entry, mock_notion


def _just_now() -> str:
    """A last_edited_time from now: done rows older than completed_days (default 1) leave the list,
    so a fixed date makes these tests fail from the next day on (seen on 27 Dec 2026)."""
    return dt_util.utcnow().strftime("%Y-%m-%dT%H:%M:%S.000Z")


async def _start(hass: HomeAssistant, entry: MockConfigEntry) -> MockConfigEntry:
    entry.add_to_hass(hass)
    await hass.config.async_set_time_zone("Europe/Stockholm")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _database(entry: MockConfigEntry, title: str | None = None) -> NotionDatabaseCoordinator:
    return next(
        c
        for c in entry.runtime_data.coordinators.values()
        if isinstance(c, NotionDatabaseCoordinator) and (title is None or c.subentry.title == title)
    )


def _set_rows(aioclient_mock: AiohttpClientMocker, rows: list) -> None:
    aioclient_mock.clear_requests()
    mock_notion(aioclient_mock, rows)


def _queries(aioclient_mock: AiohttpClientMocker) -> list[dict]:
    return [c[2] for c in aioclient_mock.mock_calls if c[0] == "POST" and "/query" in str(c[1])]


# Events


async def test_events_on_changes(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    mock_notion(aioclient_mock)
    entry = await _start(hass, mock_entry())
    events = async_capture_events(hass, EVENT_ITEM)
    state = hass.states.get("event.household_changes")
    assert state.state == "unknown"  # the first refresh is only the baseline
    assert state.attributes["event_types"] == [
        "item_added",
        "item_removed",
        "item_completed",
        "item_reopened",
        "item_changed",
        "bulk_change",
    ]

    coordinator = _database(entry)
    await coordinator.async_refresh()  # nothing changed
    await hass.async_block_till_done()
    assert events == []

    changed = row(status=OPT_IN_PROGRESS, due="2026-12-24", edited="2026-10-12T08:00:00.000Z")
    changed["properties"]["Ansvarig"]["people"].append({"object": "user", "id": USER_ID_2})
    _set_rows(aioclient_mock, [changed, row(ROW_ID_2, title="Rensa hängrännan")])
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert [(e.data["type"], e.data["id"]) for e in events] == [
        ("item_changed", ROW_ID_1),
        ("item_added", ROW_ID_2),
    ]
    data = events[0].data
    assert data["changed_properties"] == ["Status", "Förfaller", "Ansvarig"]
    assert data["added_assignees"] == ["Prova Provsson"]
    assert data["due"] == "2026-12-24"
    assert data["subentry_title"] == "Household"
    assert data["subentry_id"] == coordinator.subentry.subentry_id
    assert data["config_entry_id"] == entry.entry_id

    state = hass.states.get("event.household_changes")
    assert state.attributes["event_type"] == "item_added"
    assert state.attributes["title"] == "Rensa hängrännan"

    # Completed, then removed.
    _set_rows(aioclient_mock, [row(status=OPT_DONE, edited=_just_now())])
    events.clear()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    # Status changed to done (reported as completed), due date changed back: also a change.
    assert [(e.data["type"], e.data["id"]) for e in events] == [
        ("item_completed", ROW_ID_1),
        ("item_changed", ROW_ID_1),
        ("item_removed", ROW_ID_2),
    ]
    assert events[1].data["changed_properties"] == ["Förfaller", "Ansvarig"]
    assert events[1].data["removed_assignees"] == ["Prova Provsson"]
    assert hass.states.get("event.household_changes").attributes["event_type"] == "item_removed"


async def test_bulk_change_and_no_events_after_reload(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_notion(aioclient_mock)
    entry = await _start(hass, mock_entry())
    events = async_capture_events(hass, EVENT_ITEM)
    many = [row(f"44444444-4444-4444-8444-4444444445{i:02d}", title=f"Rad {i}") for i in range(25)]
    _set_rows(aioclient_mock, many)
    await _database(entry).async_refresh()
    await hass.async_block_till_done()
    assert events[0].data["type"] == "bulk_change"
    assert events[0].data["count"] == 26  # 25 added, 1 removed
    assert events[0].data["counts"] == {"item_added": 25, "item_removed": 1}
    assert hass.states.get("event.household_changes").attributes["count"] == 26

    # A reload takes a new baseline.
    events.clear()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert events == []


async def test_write_from_ha_fires_on_next_refresh(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Changes made from HA also fire (the origin of a change is not known)."""
    mock_notion(aioclient_mock)
    entry = await _start(hass, mock_entry())
    events = async_capture_events(hass, EVENT_ITEM)
    done = row(status=OPT_DONE, edited=_just_now())
    aioclient_mock.patch(f"{NOTION_API_BASE}/pages/{ROW_ID_1}", json=done)
    await hass.services.async_call(
        "todo",
        "update_item",
        {"entity_id": "todo.household", "item": ROW_ID_1, "status": "completed"},
        blocking=True,
    )
    assert events == []  # the optimistic update does not fire
    _set_rows(aioclient_mock, [done])
    await _database(entry).async_refresh()
    await hass.async_block_till_done()
    assert [e.data["type"] for e in events] == ["item_completed"]


# Filters and several subentries per database


def _two_lists() -> MockConfigEntry:
    mine = database_subentry_data(**{CONF_FILTER: {"people": {"ppl": ["me"]}}})
    theirs = database_subentry_data(
        **{CONF_FILTER: {"people": {"ppl": [USER_ID_2]}, "date": {"property": "due%3F", "mode": "overdue"}}}
    )
    return MockConfigEntry(
        domain=DOMAIN,
        title="Testarbetsyta",
        unique_id=f"user-{USER_ID}",
        minor_version=3,
        data={CONF_AUTH_TYPE: AUTH_TOKEN, CONF_API_TOKEN: "ntn_test", CONF_USER_ID: USER_ID},
        subentries_data=[
            ConfigSubentryData(
                data=mine,
                subentry_type=SUBENTRY_DATABASE,
                title="Household",
                unique_id=subentry_unique_id(mine),
            ),
            ConfigSubentryData(
                data=theirs,
                subentry_type=SUBENTRY_DATABASE,
                title="Household Prova",
                unique_id=subentry_unique_id(theirs),
            ),
        ],
    )


async def test_two_subentries_for_one_database(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_notion(aioclient_mock)
    entry = await _start(hass, _two_lists())
    assert hass.states.get("todo.household") is not None
    assert hass.states.get("todo.household_prova") is not None
    filters = [q["filter"] for q in _queries(aioclient_mock)]
    assert len(filters) == 2
    mine = next(f for f in filters if {"property": "ppl", "people": {"contains": USER_ID}} in f["and"])
    # The done logic (two done values) is written flat to stay within Notion's nesting limit.
    assert mine["and"][0]["or"][0] == {"property": "st%3A1", "status": {"equals": "Inte påbörjad"}}
    theirs = next(f for f in filters if f is not mine)
    assert {"property": "ppl", "people": {"contains": USER_ID_2}} in theirs["and"]
    assert any("on_or_before" in (c.get("date") or {}) for c in theirs["and"])
    assert {_database(entry, "Household").filter_mode, _database(entry, "Household Prova").filter_mode} == {
        "server"
    }


async def test_created_row_only_added_to_matching_list(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_notion(aioclient_mock)
    await _start(hass, _two_lists())
    # The mock answers every query with the same row; it is not assigned to Prova, so the
    # local check (applied after the server filter since 1.0) keeps it out of that list.
    assert hass.states.get("todo.household_prova").state == "0"
    mine = row(ROW_ID_2, title="Min")  # assigned to USER_ID ("me"), not overdue
    aioclient_mock.post(f"{NOTION_API_BASE}/pages", json=mine)
    await hass.services.async_call(
        "todo", "add_item", {"entity_id": "todo.household", "item": "Min"}, blocking=True
    )
    assert hass.states.get("todo.household").state == "2"
    assert hass.states.get("todo.household_prova").state == "0"


async def test_view_filter_too_deep_falls_back_to_client_side(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    deep_view = {
        "object": "view",
        "id": "v",
        "name": "Djup",
        "filter": {"or": [{"and": [{"property": "cost", "number": {"greater_than": 1}}]}]},
    }
    aioclient_mock.get(f"{NOTION_API_BASE}/views/v", json=deep_view)
    mock_notion(aioclient_mock, [row(), row(ROW_ID_2, status=OPT_IN_PROGRESS)])
    entry = await _start(
        hass,
        mock_entry(database={"view_id": "v", CONF_FILTER: {"options": {"st%3A1": [OPT_IN_PROGRESS]}}}),
    )
    assert _queries(aioclient_mock)[0]["filter"] == deep_view["filter"]
    assert _database(entry).filter_mode == "client"
    assert [r["id"] for r in _database(entry).data.rows] == [ROW_ID_2]


async def test_add_same_database_with_filter(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    from tests.ha.test_config_flow import mock_search

    mock_notion(aioclient_mock)
    mock_search(aioclient_mock)
    entry = await _start(hass, mock_entry())

    async def add(filter_section: dict):
        result = await hass.config_entries.subentries.async_init(
            (entry.entry_id, SUBENTRY_DATABASE), context={"source": SOURCE_USER}
        )
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"], {"data_source_id": DATA_SOURCE_ID}
        )
        schema = result["data_schema"].schema
        filter_fields = schema["filter"].schema.schema
        assert {str(k) for k in filter_fields} >= {
            "filter_options",
            "filter_people",
            "filter_date_property",
            "filter_date_mode",
            "filter_date_days",
        }
        people = next(v for k, v in filter_fields.items() if str(k) == "filter_people").config["options"]
        assert [o["value"] for o in people] == [
            "ppl|me",
            f"ppl|{USER_ID_2}",
            f"ppl|{USER_ID}",
        ]  # bots left out
        return await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            {
                "name": "Household Prova",
                "columns": [],
                "todo": {"todo_enabled": False, "completed_days": 1},
                "filter": filter_section,
                "scan_interval": 60,
            },
        )

    # Same view and no filter as the existing subentry... but todo off: the unique id ignores todo settings.
    result = await add({})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "duplicate_filter"}
    result = await add(
        {
            "filter_people": [f"ppl|{USER_ID_2}"],
            "filter_date_property": "due%3F",
            "filter_date_mode": "next_days",
            "filter_date_days": 14,
        }
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    added = next(s for s in entry.subentries.values() if s.title == "Household Prova")
    assert added.data[CONF_FILTER] == {
        "people": {"ppl": [USER_ID_2]},
        "date": {"property": "due%3F", "mode": "next_days", "days": 14},
    }
    assert added.unique_id == subentry_unique_id(added.data)
    assert hass.states.get("todo.household") is not None


# Migration 1.2 -> 1.3


async def test_migration_to_1_3_keeps_entities(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    mock_notion(aioclient_mock)
    entry = mock_entry(minor_version=2)
    database = next(s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_DATABASE)
    assert database.unique_id == DATA_SOURCE_ID
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    # Entities as 0.2.x created them (one renamed by the user).
    todo = registry.async_get_or_create(
        "todo",
        DOMAIN,
        f"{database.subentry_id}_todo",
        config_entry=entry,
        config_subentry_id=database.subentry_id,
        suggested_object_id="mina_sysslor",
    )
    table = registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{database.subentry_id}_table",
        config_entry=entry,
        config_subentry_id=database.subentry_id,
        suggested_object_id="household_table",
    )
    await _start(hass, entry)

    assert entry.minor_version == 3
    migrated = entry.subentries[database.subentry_id]
    assert migrated.unique_id == subentry_unique_id(migrated.data)
    assert migrated.unique_id.startswith(f"{DATA_SOURCE_ID}_")
    page = next(s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_PAGE)
    assert page.unique_id == page.data[CONF_PAGE_ID]  # page subentries are unchanged
    assert registry.async_get(todo.entity_id).unique_id == f"{database.subentry_id}_todo"
    assert hass.states.get("todo.mina_sysslor").state == "1"
    assert hass.states.get(table.entity_id).state == "1"


# Calendar


async def test_calendar(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    timed = row(ROW_ID_2, title="Elektriker", due=None)
    timed["properties"]["Förfaller"]["date"] = {
        "start": "2026-10-21T09:00:00.000+02:00",
        "end": "2026-10-21T10:30:00.000+02:00",
        "time_zone": None,
    }
    ranged = row("44444444-4444-4444-8444-444444444443", title="Semester", due=None, status=OPT_DONE)
    ranged["properties"]["Förfaller"]["date"] = {
        "start": "2026-10-10",
        "end": "2026-10-19",
        "time_zone": None,
    }
    mock_notion(aioclient_mock, [row(), timed, ranged, row("44444444-4444-4444-8444-444444444444", due=None)])
    await _start(hass, mock_entry(database={CONF_CALENDAR_PROPERTY: "due%3F", "columns": ["ppl"]}))
    assert hass.states.get("calendar.household_calendar") is not None
    aioclient_mock.mock_calls.clear()

    result = await hass.services.async_call(
        "calendar",
        "get_events",
        {
            "entity_id": "calendar.household_calendar",
            "start_date_time": "2026-10-19T00:00:00+02:00",
            "end_date_time": "2026-10-26T00:00:00+01:00",
        },
        blocking=True,
        return_response=True,
    )
    events = result["calendar.household_calendar"]["events"]
    assert events == [
        {
            "start": "2026-10-20",
            "end": "2026-10-21",  # all-day: end is the day after
            "summary": "Byt lampa",
            "description": "Ansvarig: Testa Testsson",
        },
        {
            "start": "2026-10-21T09:00:00+02:00",
            "end": "2026-10-21T10:30:00+02:00",
            "summary": "Elektriker",
            "description": "Ansvarig: Testa Testsson",
        },
        {
            # A completed row is still on the calendar; Notion's inclusive end 19 Oct -> 20 Oct.
            "start": "2026-10-10",
            "end": "2026-10-20",
            "summary": "Semester",
            "description": "Ansvarig: Testa Testsson",
        },
    ]
    [query] = _queries(aioclient_mock)
    assert {"property": "due%3F", "date": {"on_or_before": "2026-10-27"}} in query["filter"]["and"]
    assert {"property": "due%3F", "date": {"on_or_after": "2026-09-18"}} in query["filter"]["and"]
    assert query["sorts"] == [{"property": "due%3F", "direction": "ascending"}]

    # Cached for a short while.
    await hass.services.async_call(
        "calendar",
        "get_events",
        {
            "entity_id": "calendar.household_calendar",
            "start_date_time": "2026-10-19T00:00:00+02:00",
            "end_date_time": "2026-10-26T00:00:00+01:00",
        },
        blocking=True,
        return_response=True,
    )
    assert len(_queries(aioclient_mock)) == 1


async def test_no_calendar_by_default(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    mock_notion(aioclient_mock)
    await _start(hass, mock_entry())
    assert hass.states.get("calendar.household_calendar") is None


# Editable page properties


def _row_page_entry(editable: list[str]) -> MockConfigEntry:
    meta = {
        "st%3A1": {"name": "Status", "type": "status", "kind": "enum"},
        "cost": {"name": "Kostnad", "type": "number", "kind": "number"},
        "pct": {"name": "Andel", "type": "number", "kind": "number"},
        "due%3F": {"name": "Förfaller", "type": "date", "kind": "date"},
        "note": {"name": "Anteckningar", "type": "rich_text", "kind": "text"},
        "klar": {"name": "Klar", "type": "checkbox", "kind": "binary"},
    }
    return MockConfigEntry(
        domain=DOMAIN,
        title="Testarbetsyta",
        unique_id=f"user-{USER_ID}",
        minor_version=3,
        data={CONF_AUTH_TYPE: AUTH_TOKEN, CONF_API_TOKEN: "ntn_test", CONF_USER_ID: USER_ID},
        subentries_data=[
            ConfigSubentryData(
                data={
                    CONF_PAGE_ID: ROW_ID_1,
                    CONF_SHOW_MARKDOWN: False,
                    CONF_PROPERTIES: ["cost", "klar"],
                    CONF_EDITABLE: editable,
                    CONF_PROPERTY_META: meta,
                    CONF_SCAN_INTERVAL: 120,
                },
                subentry_type=SUBENTRY_PAGE,
                title="Byt lampa",
                unique_id=ROW_ID_1,
            )
        ],
    )


def _row_with_checkbox(**kwargs) -> dict:
    page = row(note="Kolla säkringen", **kwargs)
    page["properties"]["Klar"] = {"id": "klar", "type": "checkbox", "checkbox": False}
    return page


@pytest.fixture
def row_page(aioclient_mock: AiohttpClientMocker) -> None:
    source = clone(DATA_SOURCE)
    source["properties"]["Klar"] = {"id": "klar", "name": "Klar", "type": "checkbox", "checkbox": {}}
    aioclient_mock.get(f"{NOTION_API_BASE}/data_sources/{DATA_SOURCE_ID}", json=source)
    aioclient_mock.get(f"{NOTION_API_BASE}/pages/{ROW_ID_1}", json=_row_with_checkbox())
    mock_notion(aioclient_mock)


async def test_editable_entities(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, row_page: None
) -> None:
    registry = er.async_get(hass)
    entry = _row_page_entry(["st%3A1", "cost", "pct", "due%3F", "note", "klar"])
    entry.add_to_hass(hass)
    subentry_id = next(iter(entry.subentries))
    # A read-only sensor from before the property was made editable is removed.
    old = registry.async_get_or_create(
        "sensor", DOMAIN, f"{subentry_id}_prop_cost", config_entry=entry, config_subentry_id=subentry_id
    )
    await _start(hass, entry)
    assert registry.async_get(old.entity_id) is None

    select = hass.states.get("select.byt_lampa_status")
    assert select.state == "Inte påbörjad"
    assert select.attributes["options"] == ["Inte påbörjad", "Pågår", "Klar", "Arkiverad"]
    assert hass.states.get("number.byt_lampa_kostnad").state == "129.5"
    andel = hass.states.get("number.byt_lampa_andel")
    assert (andel.state, andel.attributes["unit_of_measurement"]) == ("25.0", "%")
    assert hass.states.get("date.byt_lampa_forfaller").state == "2026-10-20"
    assert hass.states.get("text.byt_lampa_anteckningar").state == "Kolla säkringen"
    assert hass.states.get("switch.byt_lampa_klar").state == "off"
    assert hass.states.get("binary_sensor.byt_lampa_klar") is None

    aioclient_mock.patch(
        f"{NOTION_API_BASE}/pages/{ROW_ID_1}",
        json=_row_with_checkbox(status=OPT_IN_PROGRESS, due="2026-12-24"),
    )
    calls = [
        ("select", "select_option", "select.byt_lampa_status", {"option": "Pågår"}),
        ("number", "set_value", "number.byt_lampa_kostnad", {"value": 200}),
        ("number", "set_value", "number.byt_lampa_andel", {"value": 50}),
        ("date", "set_value", "date.byt_lampa_forfaller", {"date": date(2026, 12, 24)}),
        ("text", "set_value", "text.byt_lampa_anteckningar", {"value": "Byt säkring"}),
        ("switch", "turn_on", "switch.byt_lampa_klar", {}),
    ]
    for domain, service, entity_id, data in calls:
        await hass.services.async_call(domain, service, {"entity_id": entity_id, **data}, blocking=True)
    bodies = [c[2]["properties"] for c in aioclient_mock.mock_calls if c[0] == "PATCH"]
    assert bodies == [
        {"st%3A1": {"status": {"name": "Pågår"}}},
        {"cost": {"number": 200}},
        {"pct": {"number": 0.5}},
        {"due%3F": {"date": {"start": "2026-12-24"}}},
        {"note": {"rich_text": [{"type": "text", "text": {"content": "Byt säkring"}}]}},
        {"klar": {"checkbox": True}},
    ]
    # The write response is shown right away.
    assert hass.states.get("select.byt_lampa_status").state == "Pågår"
    assert hass.states.get("date.byt_lampa_forfaller").state == "2026-12-24"


async def test_not_editable_without_option(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, row_page: None
) -> None:
    await _start(hass, _row_page_entry([]))
    assert hass.states.get("sensor.byt_lampa_kostnad").state == "129.5"
    assert hass.states.get("binary_sensor.byt_lampa_klar").state == "off"
    assert hass.states.get("number.byt_lampa_kostnad") is None


async def test_diagnostics_show_filter_and_events(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    from custom_components.notion_workspace.diagnostics import async_get_config_entry_diagnostics

    mock_notion(aioclient_mock)
    entry = await _start(hass, _two_lists())
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert "ntn_test" not in str(diagnostics)
    info = next(v for v in diagnostics["subentries"].values() if v["title"] == "Household")
    assert (info["filter_mode"], info["events_fired"], info["last_events"]) == ("server", 0, [])
    assert info["data"][CONF_FILTER] == {"people": {"ppl": ["me"]}}
