"""Change events between refreshes (v0.3.0)."""

from __future__ import annotations

from zoneinfo import ZoneInfo

from custom_components.notion_workspace.changes import diff, snapshots
from custom_components.notion_workspace.mapping import detect_todo_mapping, schema_properties
from tests.fixtures import DATA_SOURCE, OPT_DONE, OPT_IN_PROGRESS, ROW_ID_1, ROW_ID_2, USER_ID_2, row

CONFIG = detect_todo_mapping(schema_properties(DATA_SOURCE))
TZ = ZoneInfo("Europe/Stockholm")
NAMES = {USER_ID_2: "Prova Provsson"}


def snap(*pages):
    return snapshots(list(pages), CONFIG, tz=TZ, user_names=NAMES)


def events(before, after, **kwargs):
    return [(e.type, e.row_id) for e in diff(before, after, done_property_name="Status", **kwargs)]


def test_snapshot_fields() -> None:
    snapshot = snap(row())[ROW_ID_1]
    assert snapshot.title == "Byt lampa"
    assert snapshot.due == "2026-10-20"
    assert snapshot.assignees == (("55555555-5555-4555-8555-555555555555", "Testa Testsson"),)
    assert snapshot.completed is False
    assert "Skapad" in snapshot.values


def test_added_removed_unchanged() -> None:
    first = snap(row())
    assert events(first, first) == []
    second = snap(row(), row(ROW_ID_2, title="Rensa hängrännan"))
    assert events(first, second) == [("item_added", ROW_ID_2)]
    assert events(second, first) == [("item_removed", ROW_ID_2)]
    removed = diff(second, first)[0].as_dict()
    assert removed["title"] == "Rensa hängrännan"
    assert removed["url"].endswith(ROW_ID_2.replace("-", ""))


def test_completed_and_reopened() -> None:
    open_ = snap(row())
    done = snap(row(status=OPT_DONE, edited="2026-10-11T08:00:00.000Z"))
    assert events(open_, done) == [("item_completed", ROW_ID_1)]
    assert events(done, open_) == [("item_reopened", ROW_ID_1)]
    # Without a todo mapping only the change is reported (the status is a normal property then).
    assert [(e.type, e.changed) for e in diff(open_, done, todo=False)] == [("item_changed", ("Status",))]


def test_changed_with_property_names_and_added_assignees() -> None:
    before = snap(row())
    page = row(status=OPT_IN_PROGRESS, due="2026-11-01", edited="2026-10-11T08:00:00.000Z")
    page["properties"]["Ansvarig"]["people"].append({"object": "user", "id": USER_ID_2})
    [event] = diff(before, snap(page), done_property_name="Status")
    data = event.as_dict()
    assert data["type"] == "item_changed"
    assert data["changed_properties"] == ["Status", "Förfaller", "Ansvarig"]  # not done: a plain change
    assert data["added_assignees"] == ["Prova Provsson"]
    assert data["removed_assignees"] == []
    assert data["assignees"] == ["Testa Testsson", "Prova Provsson"]
    assert data["due"] == "2026-11-01"


def test_unchanged_edit_time_is_not_compared() -> None:
    """Formula and rollup values can change without an edit; rows are compared only after an edit."""
    before = snap(row())
    page = row()
    page["properties"]["Kostnad"]["number"] = 1
    assert events(before, snap(page)) == []


def test_properties_missing_on_one_side_are_ignored() -> None:
    """Query rows carry only the selected properties, write responses all of them."""
    narrow = row()
    for name in ("Taggar", "Kostnad"):
        narrow["properties"].pop(name)
    wide = row(edited="2026-10-11T08:00:00.000Z")
    assert events(snap(narrow), snap(wide)) == []


def test_bulk_change_above_threshold() -> None:
    before = snap()
    after = snap(*(row(f"44444444-4444-4444-8444-4444444445{i:02d}") for i in range(21)))
    [event] = diff(before, after)
    assert event.as_dict() == {"type": "bulk_change", "count": 21, "counts": {"item_added": 21}}
    assert len(diff(before, after, bulk_threshold=25)) == 21
