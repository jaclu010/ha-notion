"""Helpers for Home Assistant tests."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigSubentryData
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.notion_workspace.const import (
    AUTH_TOKEN,
    CONF_API_TOKEN,
    CONF_AUTH_TYPE,
    CONF_COLUMNS,
    CONF_DATA_SOURCE_ID,
    CONF_DATABASE_ID,
    CONF_PAGE_ID,
    CONF_PROPERTIES,
    CONF_PROPERTY_META,
    CONF_SCAN_INTERVAL,
    CONF_SHOW_MARKDOWN,
    CONF_USER_ID,
    CONF_VIEW_ID,
    DOMAIN,
    META_CREATED_BY,
    META_LAST_EDITED_TIME,
    NOTION_API_BASE,
    SUBENTRY_DATABASE,
    SUBENTRY_PAGE,
)
from custom_components.notion_workspace.filters import subentry_unique_id
from custom_components.notion_workspace.mapping import detect_todo_mapping, schema_properties
from tests.fixtures import (
    DATA_SOURCE,
    DATA_SOURCE_ID,
    DATABASE_ID,
    MARKDOWN,
    PAGE,
    PAGE_ID,
    ROW_ID_1,
    ROW_MARKDOWN,
    USER,
    USER_2,
    USER_ID,
    USER_ID_2,
    USERS,
    row,
)

ME = {"object": "user", "id": USER_ID, "type": "person", "name": "Testa Testsson", "person": {}}


def database_subentry_data(**overrides: Any) -> dict[str, Any]:
    data = {
        CONF_DATA_SOURCE_ID: DATA_SOURCE_ID,
        CONF_DATABASE_ID: DATABASE_ID,
        CONF_VIEW_ID: None,
        CONF_COLUMNS: ["ppl", "tags"],
        CONF_SCAN_INTERVAL: 60,
        **detect_todo_mapping(schema_properties(DATA_SOURCE)),
    }
    data.update(overrides)
    return data


def page_subentry_data() -> dict[str, Any]:
    return {
        CONF_PAGE_ID: PAGE_ID,
        CONF_SHOW_MARKDOWN: True,
        CONF_PROPERTIES: [META_LAST_EDITED_TIME, META_CREATED_BY],
        CONF_PROPERTY_META: {
            META_LAST_EDITED_TIME: {
                "name": "Last edited",
                "type": META_LAST_EDITED_TIME,
                "kind": "timestamp",
            },
            META_CREATED_BY: {"name": "Created by", "type": META_CREATED_BY, "kind": "text"},
        },
        CONF_SCAN_INTERVAL: 120,
    }


def mock_entry(database: dict[str, Any] | None = None, **kwargs: Any) -> MockConfigEntry:
    """A config entry with one database and one page subentry; `database` overrides the database data.

    Created at the current config version (1.3) unless `minor_version` says otherwise; older
    versions get the database subentry unique id of their time (the data source id).
    """
    minor_version = kwargs.pop("minor_version", 3)
    database_data = database_subentry_data(**(database or {}))
    return MockConfigEntry(
        minor_version=minor_version,
        domain=DOMAIN,
        title="Testarbetsyta",
        unique_id=f"user-{USER_ID}",
        data={CONF_AUTH_TYPE: AUTH_TOKEN, CONF_API_TOKEN: "ntn_test", CONF_USER_ID: USER_ID},
        options=kwargs.pop("options", {}),
        subentries_data=[
            ConfigSubentryData(
                data=database_data,
                subentry_type=SUBENTRY_DATABASE,
                title="Household",
                unique_id=subentry_unique_id(database_data) if minor_version >= 3 else DATA_SOURCE_ID,
            ),
            ConfigSubentryData(
                data=page_subentry_data(),
                subentry_type=SUBENTRY_PAGE,
                title="House manual",
                unique_id=PAGE_ID,
            ),
        ],
        **kwargs,
    )


def mock_notion(aioclient_mock: AiohttpClientMocker, rows: list[dict[str, Any]] | None = None) -> None:
    aioclient_mock.get(f"{NOTION_API_BASE}/users/me", json=ME)
    aioclient_mock.get(f"{NOTION_API_BASE}/users/{USER_ID}", json=USER)
    aioclient_mock.get(f"{NOTION_API_BASE}/users/{USER_ID_2}", json=USER_2)
    aioclient_mock.get(f"{NOTION_API_BASE}/users?page_size=100", json=USERS)
    aioclient_mock.get(f"{NOTION_API_BASE}/data_sources/{DATA_SOURCE_ID}", json=DATA_SOURCE)
    aioclient_mock.post(
        f"{NOTION_API_BASE}/data_sources/{DATA_SOURCE_ID}/query",
        json={"object": "list", "results": rows if rows is not None else [row()], "has_more": False},
    )
    aioclient_mock.get(f"{NOTION_API_BASE}/pages/{PAGE_ID}/markdown", json=MARKDOWN)
    aioclient_mock.get(f"{NOTION_API_BASE}/pages/{PAGE_ID}", json=PAGE)
    aioclient_mock.get(f"{NOTION_API_BASE}/pages/{ROW_ID_1}/markdown", json=ROW_MARKDOWN)
