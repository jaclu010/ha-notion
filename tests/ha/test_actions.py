"""The set_property and create_item actions (v0.3.0)."""

from __future__ import annotations

import pytest
from homeassistant.components.todo import DOMAIN as TODO_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.notion_workspace.const import DOMAIN, NOTION_API_BASE
from tests.fixtures import (
    OPT_IN_PROGRESS,
    PAGE,
    PAGE_ID,
    ROW_ID_1,
    ROW_ID_2,
    USER_ID,
    USER_ID_2,
    clone,
    rich,
    row,
)
from tests.ha.common import mock_entry, mock_notion

OTHER_DS = "99999999-9999-4999-8999-999999999999"


async def _setup(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, **kwargs):
    mock_notion(aioclient_mock, kwargs.pop("rows", None))
    entry = mock_entry(**kwargs)
    entry.add_to_hass(hass)
    await hass.config.async_set_time_zone("Europe/Stockholm")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _patches(aioclient_mock: AiohttpClientMocker) -> list:
    return [c for c in aioclient_mock.mock_calls if c[0] == "PATCH"]


async def test_set_property_on_row_by_uid(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    await _setup(hass, aioclient_mock)
    written = row(status=OPT_IN_PROGRESS, due="2026-12-24", edited="2026-10-11T12:00:00.000Z")
    aioclient_mock.patch(f"{NOTION_API_BASE}/pages/{ROW_ID_1}", json=written)

    await hass.services.async_call(
        DOMAIN,
        "set_property",
        {
            "item": ROW_ID_1.replace("-", ""),
            "property": "Status",
            "value": "pågår",
            "properties": {
                "Förfaller": "2026-12-24T18:00",
                "Taggar": "El, VVS",
                "Ansvarig": "Prova Provsson",
            },
        },
        blocking=True,
    )
    [call] = _patches(aioclient_mock)
    assert call[2] == {
        "properties": {
            "due%3F": {"date": {"start": "2026-12-24T18:00:00+01:00"}},
            "tags": {"multi_select": [{"name": "El"}, {"name": "VVS"}]},
            "ppl": {"people": [{"id": USER_ID_2}]},
            "st%3A1": {"status": {"name": "Pågår"}},
        }
    }
    # The response is shown right away.
    result = await hass.services.async_call(
        TODO_DOMAIN, "get_items", {"entity_id": "todo.household"}, blocking=True, return_response=True
    )
    assert result["todo.household"]["items"][0]["due"] == "2026-12-24"


async def test_set_property_description_strips_generated_line(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A description copied from the todo item keeps the generated column line out of Notion."""
    await _setup(hass, aioclient_mock, database={"description_property": "note"})
    aioclient_mock.patch(f"{NOTION_API_BASE}/pages/{ROW_ID_1}", json=row(note="Ny text"))
    await hass.services.async_call(
        DOMAIN,
        "set_property",
        {
            "entity_id": "todo.household",
            "item": ROW_ID_1,
            "property": "Anteckningar",
            "value": "Ny text\n\n**Ansvarig:** Testa Testsson · **Taggar:** El",
        },
        blocking=True,
    )
    assert _patches(aioclient_mock)[0][2] == {
        "properties": {"note": {"rich_text": [{"type": "text", "text": {"content": "Ny text"}}]}}
    }


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"item": ROW_ID_1, "property": "Status", "value": "Påbörjad"}, "unknown_option"),
        ({"item": ROW_ID_1, "property": "Skapad", "value": "2026-01-01"}, "unsupported_type"),
        ({"item": ROW_ID_1, "property": "Saknas", "value": 1}, "unknown_property"),
        ({"item": ROW_ID_1, "property": "Kostnad", "value": "mycket"}, "invalid_value"),
        ({"item": ROW_ID_1, "property": "Ansvarig", "value": "Okänd Person"}, "unknown_user"),
        ({"item": ROW_ID_1}, "no_property"),
        ({"entity_id": "todo.household", "property": "Status", "value": "Klar"}, "item_required"),
        ({"property": "Status", "value": "Klar"}, "item_required"),
        ({"item": "inget id", "property": "Status", "value": "Klar"}, "invalid_item"),
        (
            {
                "entity_id": "sensor.house_manual_content",
                "item": ROW_ID_1,
                "property": "title",
                "value": "x",
            },
            "item_not_in_subentry",
        ),
    ],
)
async def test_set_property_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, data: dict, key: str
) -> None:
    await _setup(hass, aioclient_mock)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, "set_property", data, blocking=True)
    assert err.value.translation_key == key
    assert not _patches(aioclient_mock)


async def test_set_property_row_outside_subentries(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    await _setup(hass, aioclient_mock)
    stranger = row(ROW_ID_2)
    stranger["parent"] = {"type": "data_source_id", "data_source_id": OTHER_DS}
    aioclient_mock.get(f"{NOTION_API_BASE}/pages/{ROW_ID_2}", json=stranger)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "set_property", {"item": ROW_ID_2, "property": "Status", "value": "Klar"}, blocking=True
        )
    assert err.value.translation_key == "not_configured"


async def test_set_property_row_not_in_list_but_in_database(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A row hidden by the list (e.g. done long ago) is still found through its parent."""
    await _setup(hass, aioclient_mock)
    aioclient_mock.get(f"{NOTION_API_BASE}/pages/{ROW_ID_2}", json=row(ROW_ID_2))
    aioclient_mock.patch(f"{NOTION_API_BASE}/pages/{ROW_ID_2}", json=row(ROW_ID_2, title="Gammal"))
    await hass.services.async_call(
        DOMAIN, "set_property", {"item": ROW_ID_2, "property": "Kostnad", "value": 5}, blocking=True
    )
    assert _patches(aioclient_mock)[0][2] == {"properties": {"cost": {"number": 5}}}


async def test_set_property_on_page_subentry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    await _setup(hass, aioclient_mock)
    renamed = clone(PAGE)
    renamed["properties"]["title"]["title"] = rich("House manual v2")
    aioclient_mock.patch(f"{NOTION_API_BASE}/pages/{PAGE_ID}", json=renamed)
    await hass.services.async_call(
        DOMAIN,
        "set_property",
        {"entity_id": "sensor.house_manual_content", "property": "title", "value": "House manual v2"},
        blocking=True,
    )
    assert _patches(aioclient_mock)[0][2]["properties"]["title"]["title"][0]["text"]["content"] == (
        "House manual v2"
    )
    assert hass.states.get("sensor.house_manual_content").attributes["title"] == "House manual v2"


async def test_create_item(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    await _setup(hass, aioclient_mock)
    created = row(ROW_ID_2, title="Rensa hängrännan")
    aioclient_mock.post(f"{NOTION_API_BASE}/pages", json=created)

    response = await hass.services.async_call(
        DOMAIN,
        "create_item",
        {
            "entity_id": "todo.household",
            "title": "Rensa hängrännan",
            "properties": {"Ansvarig": "me", "Förfaller": "2026-12-28", "Status": "Pågår"},
            "content": "## Steg\n- Stege\n- Hink",
            "icon": "🍂",
        },
        blocking=True,
        return_response=True,
    )
    assert response == {"id": ROW_ID_2, "url": created["url"]}
    body = next(c for c in aioclient_mock.mock_calls if c[0] == "POST" and str(c[1]).endswith("/pages"))[2]
    assert body["icon"] == {"type": "emoji", "emoji": "🍂"}
    assert body["properties"] == {
        "title": {"title": [{"type": "text", "text": {"content": "Rensa hängrännan"}}]},
        "ppl": {"people": [{"id": USER_ID}]},
        "due%3F": {"date": {"start": "2026-12-28"}},
        "st%3A1": {"status": {"name": "Pågår"}},
    }
    assert [b["type"] for b in body["children"]] == ["heading_2", "bulleted_list_item", "bulleted_list_item"]
    assert hass.states.get("todo.household").state == "2"


async def test_create_item_by_database_and_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    entry = await _setup(hass, aioclient_mock)
    aioclient_mock.post(f"{NOTION_API_BASE}/pages", json=row(ROW_ID_2, title="Ny"))
    subentry_id = next(s.subentry_id for s in entry.subentries.values() if s.subentry_type == "database")
    await hass.services.async_call(
        DOMAIN, "create_item", {"database": subentry_id, "title": "Ny"}, blocking=True
    )
    await hass.services.async_call(
        DOMAIN, "create_item", {"database": "Household", "title": "Ny"}, blocking=True
    )

    for data, key in [
        ({"database": "Okänd", "title": "x"}, "database_not_found"),
        ({"title": "x"}, "database_required"),
        ({"entity_id": "sensor.house_manual_content", "title": "x"}, "not_a_database"),
        ({"database": "Household", "title": "x", "properties": {"Uppgift": "y"}}, "duplicate_property"),
        ({"database": "Household", "title": "x", "properties": {"Taggar": ["Måla"]}}, "unknown_option"),
    ]:
        with pytest.raises(ServiceValidationError) as err:
            await hass.services.async_call(DOMAIN, "create_item", data, blocking=True)
        assert err.value.translation_key == key, data

    # create_options lets Notion add a new multi-select option.
    await hass.services.async_call(
        DOMAIN,
        "create_item",
        {"database": "Household", "title": "x", "properties": {"Taggar": ["Måla"]}, "create_options": True},
        blocking=True,
    )
    posts = [c for c in aioclient_mock.mock_calls if c[0] == "POST" and str(c[1]).endswith("/pages")]
    assert len(posts) == 3
    assert posts[-1][2]["properties"]["tags"] == {"multi_select": [{"name": "Måla"}]}


def test_services_yaml_and_translations() -> None:
    """hassfest-like checks: services.yaml validates, every action and field is translated in en and sv."""
    import json
    from pathlib import Path

    from homeassistant.helpers.service import _SERVICES_SCHEMA
    from homeassistant.util.yaml import load_yaml

    base = Path(__file__).parents[2] / "custom_components" / DOMAIN
    services = _SERVICES_SCHEMA(load_yaml(base / "services.yaml"))
    assert set(services) == {"set_property", "create_item"}
    icons = json.loads((base / "icons.json").read_text())
    for lang in ("en", "sv"):
        translated = json.loads((base / "translations" / f"{lang}.json").read_text())["services"]
        for name, service in services.items():
            assert translated[name]["name"] and translated[name]["description"]
            assert set(translated[name]["fields"]) == set(service["fields"]), (lang, name)
            assert name in icons["services"]
