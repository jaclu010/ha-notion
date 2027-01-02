"""Per-database filters built in the UI, turned into Notion query filters (no HA imports).

The stored form (subentry data under CONF_FILTER):

    {
        "options": {property id: [option id, ...]},   # status/select is one of
        "people": {property id: [user id or "me", ...]},  # people contains any of
        "checkbox": {property id: true/false},
        "date": {"property": property id, "mode": "next_days"|"overdue"|"no_date", "days": N},
    }

All parts are AND-combined; the values of one property are OR-combined. Option ids are
stored (not names) so renaming an option in Notion keeps the filter working.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta, tzinfo
from typing import Any

from .const import CONF_DATA_SOURCE_ID, CONF_FILTER, CONF_VIEW_ID
from .mapping import SchemaProperty, option_name, schema_by_id
from .properties import parse_notion_date

FILTER_OPTIONS = "options"
FILTER_PEOPLE = "people"
FILTER_CHECKBOX = "checkbox"
FILTER_DATE = "date"

DATE_NEXT_DAYS = "next_days"
DATE_OVERDUE = "overdue"
DATE_NO_DATE = "no_date"
DATE_MODES = (DATE_NEXT_DAYS, DATE_OVERDUE, DATE_NO_DATE)
DEFAULT_DATE_DAYS = 7

ME = "me"
# Extra day asked for on each side of a date condition (see filter_conditions).
DATE_MARGIN = timedelta(days=1)
# Notion allows compound filters nested at most two levels deep.
MAX_FILTER_DEPTH = 2


def normalize_filter(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """Drop empty parts and sort lists, so equal filters compare (and hash) equal."""
    raw = raw or {}
    result: dict[str, Any] = {}
    options = {k: sorted(set(v)) for k, v in (raw.get(FILTER_OPTIONS) or {}).items() if v}
    if options:
        result[FILTER_OPTIONS] = dict(sorted(options.items()))
    people = {k: sorted(set(v)) for k, v in (raw.get(FILTER_PEOPLE) or {}).items() if v}
    if people:
        result[FILTER_PEOPLE] = dict(sorted(people.items()))
    checkbox = {k: bool(v) for k, v in (raw.get(FILTER_CHECKBOX) or {}).items() if v is not None}
    if checkbox:
        result[FILTER_CHECKBOX] = dict(sorted(checkbox.items()))
    date_part = raw.get(FILTER_DATE) or {}
    if date_part.get("property") and date_part.get("mode") in DATE_MODES:
        result[FILTER_DATE] = {"property": date_part["property"], "mode": date_part["mode"]}
        if date_part["mode"] == DATE_NEXT_DAYS:
            result[FILTER_DATE]["days"] = int(date_part.get("days", DEFAULT_DATE_DAYS))
    return result


def _any_of(conds: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not conds:
        return None
    return conds[0] if len(conds) == 1 else {"or": conds}


def filter_conditions(
    filter_config: Mapping[str, Any] | None,
    props: Sequence[SchemaProperty],
    *,
    today: date,
    me_id: str | None,
) -> list[dict[str, Any]]:
    """The filter as a list of Notion conditions to AND together (each a leaf or an "or").

    Date conditions are a little wider than the filter (see DATE_MARGIN): apply row_matches()
    to the result for the exact filter.
    """
    config = normalize_filter(filter_config)
    by_id = schema_by_id(props)
    conditions: list[dict[str, Any]] = []
    for prop_id, option_ids in config.get(FILTER_OPTIONS, {}).items():
        prop = by_id.get(prop_id)
        if prop is None or prop.type not in ("status", "select"):
            continue
        names = [n for n in (option_name(prop, oid) for oid in option_ids) if n]
        if not names:
            # Every chosen option was deleted in Notion: match nothing rather than everything.
            names = ["\u2063"]
        cond = _any_of([{"property": prop_id, prop.type: {"equals": name}} for name in names])
        if cond:
            conditions.append(cond)
    for prop_id, users in config.get(FILTER_PEOPLE, {}).items():
        prop = by_id.get(prop_id)
        if prop is None or prop.type != "people":
            continue
        ids = [me_id if u == ME else u for u in users]
        cond = _any_of([{"property": prop_id, "people": {"contains": uid}} for uid in ids if uid])
        if cond:
            conditions.append(cond)
    for prop_id, checked in config.get(FILTER_CHECKBOX, {}).items():
        prop = by_id.get(prop_id)
        if prop is not None and prop.type == "checkbox":
            conditions.append({"property": prop_id, "checkbox": {"equals": checked}})
    date_part = config.get(FILTER_DATE)
    if date_part:
        prop = by_id.get(date_part["property"])
        if prop is not None and prop.type == "date":
            prop_id = prop.id
            # Notion compares dates with a time in its own way (UTC or the value's zone), Home
            # Assistant in its local time zone: the query asks for one day more on each side and
            # row_matches() then keeps the exact local days (DATE_MARGIN).
            first = today - DATE_MARGIN
            if date_part["mode"] == DATE_NEXT_DAYS:
                until = today + timedelta(days=max(0, date_part.get("days", DEFAULT_DATE_DAYS))) + DATE_MARGIN
                conditions.append({"property": prop_id, "date": {"on_or_after": first.isoformat()}})
                conditions.append({"property": prop_id, "date": {"on_or_before": until.isoformat()}})
            elif date_part["mode"] == DATE_OVERDUE:
                conditions.append({"property": prop_id, "date": {"on_or_before": today.isoformat()}})
            else:
                conditions.append({"property": prop_id, "date": {"is_empty": True}})
    return conditions


def filter_depth(filter_: Mapping[str, Any] | None) -> int:
    """Nesting depth of compound filters (a single condition is 0)."""
    if not filter_:
        return 0
    for key in ("and", "or"):
        if key in filter_:
            return 1 + max((filter_depth(child) for child in filter_[key]), default=0)
    return 0


def combine_filters(base: Mapping[str, Any] | None, conditions: Sequence[Mapping[str, Any]]) -> Any:
    """AND a base filter (done logic or a view's filter) with filter conditions.

    Nested "and"s are flattened. Returns None when there is nothing to filter on, and
    False when the result would be nested deeper than Notion allows.
    """
    parts: list[Mapping[str, Any]] = []
    for part in [base, *conditions]:
        if not part:
            continue
        if "and" in part and len(part) == 1:
            parts.extend(part["and"])
        else:
            parts.append(part)
    if not parts:
        return None
    combined = dict(parts[0]) if len(parts) == 1 else {"and": list(parts)}
    if filter_depth(combined) > MAX_FILTER_DEPTH:
        return False
    return combined


def _page_prop(page: Mapping[str, Any], prop_id: str) -> Mapping[str, Any] | None:
    for prop in (page.get("properties") or {}).values():
        if prop.get("id") == prop_id:
            return prop
    return None


def row_matches(
    page: Mapping[str, Any],
    filter_config: Mapping[str, Any] | None,
    props: Sequence[SchemaProperty],
    *,
    today: date,
    me_id: str | None,
    tz: tzinfo | None = None,
) -> bool:
    """Client-side version of the filter, for when it cannot be sent to Notion."""
    config = normalize_filter(filter_config)
    by_id = schema_by_id(props)
    for prop_id, option_ids in config.get(FILTER_OPTIONS, {}).items():
        prop = by_id.get(prop_id)
        value = _page_prop(page, prop_id)
        if prop is None or value is None:
            continue
        current = (value.get(value.get("type", "")) or {}).get("id")
        if current not in option_ids:
            return False
    for prop_id, users in config.get(FILTER_PEOPLE, {}).items():
        value = _page_prop(page, prop_id)
        if prop_id not in by_id or value is None:
            continue
        wanted = {me_id if u == ME else u for u in users} - {None}
        present = {user.get("id") for user in value.get("people") or []}
        if not wanted & present:
            return False
    for prop_id, checked in config.get(FILTER_CHECKBOX, {}).items():
        value = _page_prop(page, prop_id)
        if prop_id in by_id and value is not None and bool(value.get("checkbox")) != checked:
            return False
    date_part = config.get(FILTER_DATE)
    if date_part and date_part["property"] in by_id:
        value = _page_prop(page, date_part["property"])
        if value is not None:
            start = parse_notion_date((value.get("date") or {}).get("start"), tz)
            day = start.date() if isinstance(start, datetime) else start
            mode = date_part["mode"]
            if mode == DATE_NO_DATE:
                if day is not None:
                    return False
            elif (
                day is None
                or (mode == DATE_OVERDUE and not day < today)
                or (
                    mode == DATE_NEXT_DAYS
                    and not today
                    <= day
                    <= today + timedelta(days=max(0, date_part.get("days", DEFAULT_DATE_DAYS)))
                )
            ):
                return False
    return True


def subentry_unique_id(data: Mapping[str, Any]) -> str:
    """Unique id of a database subentry: data source id plus a short hash of view and filter.

    Since 0.3.0 one database can be added several times with different filters (or views);
    adding it twice with the same filter and view is refused as a duplicate.
    """
    key = json.dumps(
        {"view": data.get(CONF_VIEW_ID), "filter": normalize_filter(data.get(CONF_FILTER))},
        sort_keys=True,
    )
    return f"{data[CONF_DATA_SOURCE_ID]}_{hashlib.sha256(key.encode()).hexdigest()[:8]}"
