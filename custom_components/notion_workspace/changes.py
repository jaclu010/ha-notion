"""Detect changes between two refreshes of a database (no HA imports).

Each refresh takes a small snapshot per row (title, completion, assignees, due date and a
hash per property value). Comparing it with the previous snapshot gives the events
item_added, item_removed, item_completed, item_reopened and item_changed.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, tzinfo
from typing import Any

from .api import object_title
from .const import (
    CONF_ASSIGNEE_PROPERTY,
    CONF_DUE_PROPERTY,
    EVENT_BULK_CHANGE,
    EVENT_BULK_THRESHOLD,
    EVENT_ITEM_ADDED,
    EVENT_ITEM_CHANGED,
    EVENT_ITEM_COMPLETED,
    EVENT_ITEM_REMOVED,
    EVENT_ITEM_REOPENED,
)
from .mapping import is_completed
from .properties import parse_notion_date, user_name

# Values that change without anyone editing the row, or with every edit.
IGNORED_TYPES = frozenset({"last_edited_time", "last_edited_by", "formula", "rollup"})


@dataclass(frozen=True, slots=True)
class RowSnapshot:
    """What is remembered of a row between refreshes."""

    title: str
    url: str | None
    edited: str | None
    completed: bool
    due: str | None
    assignees: tuple[tuple[str, str], ...]  # (user id, name)
    values: Mapping[str, int] = field(default_factory=dict)  # property name -> hash of its value


@dataclass(frozen=True, slots=True)
class RowEvent:
    """One change of a row, or a bulk change summary."""

    type: str
    row_id: str | None = None
    title: str = ""
    url: str | None = None
    changed: tuple[str, ...] = ()
    assignees: tuple[str, ...] = ()
    added_assignees: tuple[str, ...] = ()
    removed_assignees: tuple[str, ...] = ()
    due: str | None = None
    completed: bool = False
    count: int = 0
    counts: Mapping[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """Event data (also the event entity's attributes, without "type")."""
        if self.type == EVENT_BULK_CHANGE:
            return {"type": self.type, "count": self.count, "counts": dict(self.counts)}
        return {
            "type": self.type,
            "id": self.row_id,
            "title": self.title,
            "url": self.url,
            "changed_properties": list(self.changed),
            "assignees": list(self.assignees),
            "added_assignees": list(self.added_assignees),
            "removed_assignees": list(self.removed_assignees),
            "due": self.due,
            "completed": self.completed,
        }


def _due(page: Mapping[str, Any], prop_id: str | None, tz: tzinfo | None) -> str | None:
    for prop in (page.get("properties") or {}).values():
        if prop_id and prop.get("id") == prop_id and prop.get("type") == "date":
            value = parse_notion_date((prop.get("date") or {}).get("start"), tz)
            return value.isoformat() if isinstance(value, (date, datetime)) else None
    return None


def _assignees(
    page: Mapping[str, Any], prop_id: str | None, user_names: Mapping[str, str]
) -> tuple[tuple[str, str], ...]:
    for prop in (page.get("properties") or {}).values():
        if prop_id and prop.get("id") == prop_id and prop.get("type") == "people":
            return tuple(
                (user.get("id", ""), user_name(user, user_names) or user.get("id", ""))
                for user in prop.get("people") or []
            )
    return ()


def snapshot(
    page: Mapping[str, Any],
    config: Mapping[str, Any],
    *,
    tz: tzinfo | None = None,
    user_names: Mapping[str, str] | None = None,
) -> RowSnapshot:
    """Snapshot of one row."""
    values = {
        name: hash(json.dumps(prop.get(prop.get("type", "")), sort_keys=True, ensure_ascii=False))
        for name, prop in (page.get("properties") or {}).items()
        if prop.get("type") not in IGNORED_TYPES
    }
    return RowSnapshot(
        title=object_title(dict(page)),
        url=page.get("url"),
        edited=page.get("last_edited_time"),
        completed=is_completed(page, config),
        due=_due(page, config.get(CONF_DUE_PROPERTY), tz),
        assignees=_assignees(page, config.get(CONF_ASSIGNEE_PROPERTY), user_names or {}),
        values=values,
    )


def snapshots(
    pages: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any],
    *,
    tz: tzinfo | None = None,
    user_names: Mapping[str, str] | None = None,
) -> dict[str, RowSnapshot]:
    """Snapshots of all rows by row id."""
    return {page["id"]: snapshot(page, config, tz=tz, user_names=user_names) for page in pages}


def _event(kind: str, row_id: str, snap: RowSnapshot, **extra: Any) -> RowEvent:
    return RowEvent(
        type=kind,
        row_id=row_id,
        title=snap.title,
        url=snap.url,
        assignees=tuple(name for _, name in snap.assignees),
        due=snap.due,
        completed=snap.completed,
        **extra,
    )


def diff(
    previous: Mapping[str, RowSnapshot],
    current: Mapping[str, RowSnapshot],
    *,
    todo: bool = True,
    done_property_name: str | None = None,
    bulk_threshold: int = EVENT_BULK_THRESHOLD,
) -> list[RowEvent]:
    """Events between two refreshes, in row order; one bulk_change above the threshold.

    Completion events need a todo mapping (`todo`). A row whose last_edited_time did not
    change is not compared further, which keeps this cheap and ignores values that change
    on their own.
    """
    events: list[RowEvent] = []
    for row_id, snap in current.items():
        before = previous.get(row_id)
        if before is None:
            events.append(_event(EVENT_ITEM_ADDED, row_id, snap))
            continue
        if before.edited == snap.edited and before.completed == snap.completed:
            continue
        completion = todo and before.completed != snap.completed
        if completion:
            events.append(
                _event(EVENT_ITEM_COMPLETED if snap.completed else EVENT_ITEM_REOPENED, row_id, snap)
            )
        # Query rows carry only the selected properties, write responses all of them. The done
        # property is left out when its change is already reported as completed/reopened.
        skip = done_property_name if completion else None
        changed = tuple(
            name
            for name, value in snap.values.items()
            if name in before.values and before.values[name] != value and name != skip
        )
        if changed:
            old_ids = {uid for uid, _ in before.assignees}
            new_ids = {uid for uid, _ in snap.assignees}
            events.append(
                _event(
                    EVENT_ITEM_CHANGED,
                    row_id,
                    snap,
                    changed=changed,
                    added_assignees=tuple(name for uid, name in snap.assignees if uid not in old_ids),
                    removed_assignees=tuple(name for uid, name in before.assignees if uid not in new_ids),
                )
            )
    for row_id, snap in previous.items():
        if row_id not in current:
            events.append(_event(EVENT_ITEM_REMOVED, row_id, snap))
    if len(events) > bulk_threshold:
        counts: dict[str, int] = {}
        for event in events:
            counts[event.type] = counts.get(event.type, 0) + 1
        return [RowEvent(type=EVENT_BULK_CHANGE, count=len(events), counts=counts)]
    return events
