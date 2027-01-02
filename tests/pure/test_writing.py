"""Payloads for set_property / create_item (v0.3.0)."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.notion_workspace.mapping import SchemaProperty, schema_properties
from custom_components.notion_workspace.writing import (
    WriteContext,
    WriteError,
    find_property,
    markdown_blocks,
    normalize_id,
    properties_payload,
    property_payload,
)
from tests.fixtures import DATA_SOURCE, USER_ID, USER_ID_2

PROPS = schema_properties(DATA_SOURCE)
STOCKHOLM = ZoneInfo("Europe/Stockholm")
USERS = {USER_ID: "Testa Testsson", USER_ID_2: "Prova Provsson"}


def prop(name: str) -> SchemaProperty:
    return find_property(PROPS, name)


def test_find_property_by_id_name_and_case() -> None:
    assert prop("Status").id == "st%3A1"
    assert find_property(PROPS, "st%3A1").name == "Status"
    assert find_property(PROPS, "förfaller").id == "due%3F"
    with pytest.raises(WriteError) as err:
        find_property(PROPS, "Saknas")
    assert err.value.key == "unknown_property"
    assert err.value.placeholders == {"property": "Saknas"}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("44444444-4444-4444-8444-444444444441", "44444444-4444-4444-8444-444444444441"),
        ("44444444444444448444444444444441", "44444444-4444-4444-8444-444444444441"),
        (
            "https://www.notion.so/ws/Byt-lampa-44444444444444448444444444444441?pvs=4",
            "44444444-4444-4444-8444-444444444441",
        ),
        ("not an id", None),
        ("", None),
    ],
)
def test_normalize_id(value: str, expected: str | None) -> None:
    assert normalize_id(value) == expected


def test_text_number_checkbox_url() -> None:
    assert property_payload(prop("Uppgift"), "Byt lampa") == {
        "title": [{"type": "text", "text": {"content": "Byt lampa"}}]
    }
    assert property_payload(prop("Anteckningar"), None) == {"rich_text": []}
    assert property_payload(prop("Kostnad"), "12,5") == {"number": 12.5}
    assert property_payload(prop("Kostnad"), 3) == {"number": 3}
    assert property_payload(prop("Kostnad"), "") == {"number": None}
    with pytest.raises(WriteError, match="invalid_value"):
        property_payload(prop("Kostnad"), "många")
    with pytest.raises(WriteError, match="invalid_value"):
        property_payload(prop("Kostnad"), True)
    checkbox = SchemaProperty("cb", "Klar", "checkbox", {})
    assert property_payload(checkbox, "on") == {"checkbox": True}
    assert property_payload(checkbox, "ja") == {"checkbox": True}
    assert property_payload(checkbox, 0) == {"checkbox": False}
    with pytest.raises(WriteError, match="invalid_value"):
        property_payload(checkbox, "kanske")
    url = SchemaProperty("u", "Länk", "url", {})
    assert property_payload(url, " https://a.se ") == {"url": "https://a.se"}
    assert property_payload(url, "") == {"url": None}


def test_status_and_select_options() -> None:
    assert property_payload(prop("Status"), "pågår") == {"status": {"name": "Pågår"}}
    with pytest.raises(WriteError) as err:
        property_payload(prop("Status"), "Ny", WriteContext(create_options=True))
    assert err.value.key == "unknown_option"
    assert "Inte påbörjad" in err.value.placeholders["options"]
    with pytest.raises(WriteError, match="invalid_value"):
        property_payload(prop("Status"), "")

    select = SchemaProperty("sel", "Rum", "select", {"options": [{"id": "r1", "name": "Kök"}]})
    assert property_payload(select, "kök") == {"select": {"name": "Kök"}}
    assert property_payload(select, None) == {"select": None}
    with pytest.raises(WriteError, match="unknown_option"):
        property_payload(select, "Hall")
    # Only with create_options: Notion then adds the option.
    assert property_payload(select, "Hall", WriteContext(create_options=True)) == {"select": {"name": "Hall"}}


def test_multi_select() -> None:
    assert property_payload(prop("Taggar"), "el, vvs, El") == {
        "multi_select": [{"name": "El"}, {"name": "VVS"}]
    }
    assert property_payload(prop("Taggar"), ["VVS"]) == {"multi_select": [{"name": "VVS"}]}
    assert property_payload(prop("Taggar"), []) == {"multi_select": []}
    with pytest.raises(WriteError, match="unknown_option"):
        property_payload(prop("Taggar"), ["Måla"])
    assert property_payload(prop("Taggar"), ["Måla"], WriteContext(create_options=True)) == {
        "multi_select": [{"name": "Måla"}]
    }


def test_dates() -> None:
    due = prop("Förfaller")
    ctx = WriteContext(tz=STOCKHOLM)
    assert property_payload(due, "2026-12-24", ctx) == {"date": {"start": "2026-12-24"}}
    assert property_payload(due, date(2026, 12, 24), ctx) == {"date": {"start": "2026-12-24"}}
    assert property_payload(due, "2026-12-24T18:00", ctx) == {"date": {"start": "2026-12-24T18:00:00+01:00"}}
    assert property_payload(due, "2026-07-01T08:00:00Z", ctx) == {
        "date": {"start": "2026-07-01T08:00:00+00:00"}
    }
    assert property_payload(due, datetime(2026, 7, 1, 8, 0), ctx) == {  # noqa: DTZ001 (naive on purpose)
        "date": {"start": "2026-07-01T08:00:00+02:00"}
    }
    assert property_payload(due, {"start": "2026-12-24", "end": "2026-12-26"}, ctx) == {
        "date": {"start": "2026-12-24", "end": "2026-12-26"}
    }
    assert property_payload(due, None, ctx) == {"date": None}
    assert property_payload(due, "", ctx) == {"date": None}
    assert property_payload(due, {"start": None}, ctx) == {"date": None}
    with pytest.raises(WriteError, match="invalid_value"):
        property_payload(due, "julafton", ctx)
    with pytest.raises(WriteError, match="invalid_value"):
        property_payload(due, {"start": "2026-12-24", "end": "2026-12-26T10:00"}, ctx)


def test_people() -> None:
    people = prop("Ansvarig")
    ctx = WriteContext(users=USERS, me_id=USER_ID)
    assert property_payload(people, "me", ctx) == {"people": [{"id": USER_ID}]}
    assert property_payload(people, "prova provsson", ctx) == {"people": [{"id": USER_ID_2}]}
    assert property_payload(people, [USER_ID_2.replace("-", ""), "Testa Testsson"], ctx) == {
        "people": [{"id": USER_ID_2}, {"id": USER_ID}]
    }
    assert property_payload(people, [], ctx) == {"people": []}
    with pytest.raises(WriteError, match="unknown_user"):
        property_payload(people, "Okänd", ctx)
    with pytest.raises(WriteError, match="unknown_user"):
        property_payload(people, "me", WriteContext())
    twins = WriteContext(users={USER_ID: "Kim", USER_ID_2: "Kim"})
    with pytest.raises(WriteError, match="ambiguous_user"):
        property_payload(people, "Kim", twins)


@pytest.mark.parametrize(
    "ptype", ["formula", "rollup", "relation", "files", "created_time", "last_edited_by"]
)
def test_unsupported_types(ptype: str) -> None:
    with pytest.raises(WriteError) as err:
        property_payload(SchemaProperty("x", "Beräknad", ptype, {}), "1")
    assert err.value.key == "unsupported_type"
    assert err.value.placeholders == {"property": "Beräknad", "type": ptype}


def test_properties_payload_several_by_name_and_id() -> None:
    payload = properties_payload(
        PROPS, {"Status": "Klar", "due%3F": "2026-12-24", "Kostnad": 10}, WriteContext(tz=STOCKHOLM)
    )
    assert payload == {
        "st%3A1": {"status": {"name": "Klar"}},
        "due%3F": {"date": {"start": "2026-12-24"}},
        "cost": {"number": 10},
    }
    with pytest.raises(WriteError, match="duplicate_property"):
        properties_payload(PROPS, {"Status": "Klar", "st%3A1": "Pågår"})
    with pytest.raises(WriteError, match="unsupported_type"):
        properties_payload(PROPS, {"Skapad": "2026-01-01"})


def test_markdown_blocks() -> None:
    blocks = markdown_blocks(
        "# Steg\nSläck i elcentralen\noch vänta.\n\n- Lampa E27\n1. Skruva\n- [ ] Köp\n- [x] Klart\n> Obs\n---"
    )
    kinds = [b["type"] for b in blocks]
    assert kinds == [
        "heading_1",
        "paragraph",
        "bulleted_list_item",
        "numbered_list_item",
        "to_do",
        "to_do",
        "quote",
        "divider",
    ]
    assert blocks[1]["paragraph"]["rich_text"][0]["text"]["content"] == "Släck i elcentralen\noch vänta."
    assert blocks[4]["to_do"]["checked"] is False
    assert blocks[5]["to_do"]["checked"] is True
    assert markdown_blocks(None) == []
    long = markdown_blocks("x" * 4500)
    assert [len(r["text"]["content"]) for r in long[0]["paragraph"]["rich_text"]] == [2000, 2000, 500]
