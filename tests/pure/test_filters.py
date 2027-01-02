"""Subentry filters → Notion query filters (v0.3.0)."""

from __future__ import annotations

from datetime import UTC, date, datetime

from custom_components.notion_workspace.const import (
    CONF_COMPLETED_DAYS,
    CONF_DATA_SOURCE_ID,
    CONF_DONE_VALUES,
    CONF_FILTER,
    CONF_VIEW_ID,
)
from custom_components.notion_workspace.filters import (
    combine_filters,
    filter_conditions,
    filter_depth,
    normalize_filter,
    row_matches,
    subentry_unique_id,
)
from custom_components.notion_workspace.mapping import (
    build_filter,
    detect_todo_mapping,
    filter_property_ids,
    schema_properties,
)
from tests.fixtures import (
    DATA_SOURCE,
    DATA_SOURCE_ID,
    OPT_ARCHIVED,
    OPT_DONE,
    OPT_IN_PROGRESS,
    OPT_NOT_STARTED,
    USER_ID,
    USER_ID_2,
    VIEW,
    row,
)

PROPS = schema_properties(DATA_SOURCE)
TODAY = date(2026, 12, 26)
NOW = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)


def test_normalize_drops_empty_and_sorts() -> None:
    assert normalize_filter(None) == {}
    assert normalize_filter({"options": {"st%3A1": []}, "people": {}, "checkbox": {"x": None}}) == {}
    assert normalize_filter({"options": {"st%3A1": [OPT_IN_PROGRESS, OPT_NOT_STARTED, OPT_IN_PROGRESS]}}) == {
        "options": {"st%3A1": [OPT_IN_PROGRESS, OPT_NOT_STARTED]}
    }
    assert normalize_filter({"date": {"property": "due%3F", "mode": "overdue", "days": 3}}) == {
        "date": {"property": "due%3F", "mode": "overdue"}
    }
    assert normalize_filter({"date": {"property": "due%3F", "mode": "bogus"}}) == {}


def test_conditions_for_every_kind() -> None:
    config = {
        "options": {"st%3A1": [OPT_NOT_STARTED, OPT_IN_PROGRESS]},
        "people": {"ppl": ["me", USER_ID_2]},
        "checkbox": {"cb": True},
        "date": {"property": "due%3F", "mode": "next_days", "days": 7},
    }
    props = [
        *PROPS,
        *schema_properties({"properties": {"Klar": {"id": "cb", "type": "checkbox", "checkbox": {}}}}),
    ]
    assert filter_conditions(config, props, today=TODAY, me_id=USER_ID) == [
        {
            "or": [  # sorted by option id
                {"property": "st%3A1", "status": {"equals": "Pågår"}},
                {"property": "st%3A1", "status": {"equals": "Inte påbörjad"}},
            ]
        },
        {
            "or": [
                {"property": "ppl", "people": {"contains": USER_ID_2}},
                {"property": "ppl", "people": {"contains": USER_ID}},  # "me"
            ]
        },
        {"property": "cb", "checkbox": {"equals": True}},
        # One day wider on each side; row_matches keeps the exact local days.
        {"property": "due%3F", "date": {"on_or_after": "2026-12-25"}},
        {"property": "due%3F", "date": {"on_or_before": "2027-01-03"}},
    ]


def test_date_modes_and_missing_properties() -> None:
    overdue = {"date": {"property": "due%3F", "mode": "overdue"}}
    assert filter_conditions(overdue, PROPS, today=TODAY, me_id=None) == [
        {"property": "due%3F", "date": {"on_or_before": "2026-12-26"}}
    ]
    no_date = {"date": {"property": "due%3F", "mode": "no_date"}}
    assert filter_conditions(no_date, PROPS, today=TODAY, me_id=None) == [
        {"property": "due%3F", "date": {"is_empty": True}}
    ]
    # Properties deleted in Notion are skipped; "me" without a known user is dropped.
    gone = {"options": {"gone": ["x"]}, "people": {"ppl": ["me"]}, "checkbox": {"st%3A1": True}}
    assert filter_conditions(gone, PROPS, today=TODAY, me_id=None) == []


def test_deleted_options_match_nothing() -> None:
    conditions = filter_conditions({"options": {"st%3A1": ["deleted"]}}, PROPS, today=TODAY, me_id=None)
    assert conditions == [{"property": "st%3A1", "status": {"equals": "\u2063"}}]


def test_depth_and_combine() -> None:
    leaf = {"property": "a", "checkbox": {"equals": True}}
    assert filter_depth(None) == 0
    assert filter_depth(leaf) == 0
    assert filter_depth({"and": [leaf, {"or": [leaf]}]}) == 2
    assert combine_filters(None, []) is None
    assert combine_filters(leaf, []) == leaf
    assert combine_filters({"and": [leaf, leaf]}, [leaf]) == {"and": [leaf, leaf, leaf]}
    assert combine_filters({"or": [leaf, {"and": [leaf, leaf]}]}, [leaf]) is False


def test_done_filter_combined_within_two_levels() -> None:
    """Two done values make "open" an "and"; with a user filter it is rewritten as "is one of the others"."""
    config = detect_todo_mapping(PROPS)
    assert sorted(config[CONF_DONE_VALUES]) == sorted([OPT_DONE, OPT_ARCHIVED])
    conditions = filter_conditions({"people": {"ppl": [USER_ID, USER_ID_2]}}, PROPS, today=TODAY, me_id=None)
    nested = build_filter(config, PROPS, NOW)
    assert filter_depth(nested) == 2
    assert combine_filters(nested, conditions) is False
    flat = build_filter(config, PROPS, NOW, flat=True)
    assert flat == {
        "or": [
            {"property": "st%3A1", "status": {"equals": "Inte påbörjad"}},
            {"property": "st%3A1", "status": {"equals": "Pågår"}},
            {
                "timestamp": "last_edited_time",
                "last_edited_time": {"on_or_after": "2026-12-25T09:00:00+00:00"},
            },
        ]
    }
    combined = combine_filters(flat, conditions)
    assert combined == {"and": [flat, conditions[0]]}
    assert filter_depth(combined) == 2
    # Done items hidden right away: just "open".
    assert build_filter({**config, CONF_COMPLETED_DAYS: 0}, PROPS, NOW, flat=True) == {"or": flat["or"][:2]}


def test_view_filter_is_combined() -> None:
    conditions = filter_conditions(
        {"checkbox": {}, "options": {"st%3A1": [OPT_NOT_STARTED]}}, PROPS, today=TODAY, me_id=None
    )
    assert combine_filters(VIEW["filter"], conditions) == {
        "and": [VIEW["filter"], {"property": "st%3A1", "status": {"equals": "Inte påbörjad"}}]
    }


def test_row_matches_client_side() -> None:
    page = row(status=OPT_IN_PROGRESS, due="2026-12-20")
    kwargs = {"today": TODAY, "me_id": USER_ID}
    assert row_matches(page, {}, PROPS, **kwargs)
    assert row_matches(page, {"options": {"st%3A1": [OPT_IN_PROGRESS]}}, PROPS, **kwargs)
    assert not row_matches(page, {"options": {"st%3A1": [OPT_NOT_STARTED]}}, PROPS, **kwargs)
    assert row_matches(page, {"people": {"ppl": ["me"]}}, PROPS, **kwargs)
    assert not row_matches(page, {"people": {"ppl": [USER_ID_2]}}, PROPS, **kwargs)
    assert row_matches(page, {"date": {"property": "due%3F", "mode": "overdue"}}, PROPS, **kwargs)
    assert not row_matches(page, {"date": {"property": "due%3F", "mode": "no_date"}}, PROPS, **kwargs)
    assert not row_matches(
        page, {"date": {"property": "due%3F", "mode": "next_days", "days": 7}}, PROPS, **kwargs
    )
    assert row_matches(row(due=None), {"date": {"property": "due%3F", "mode": "no_date"}}, PROPS, **kwargs)
    assert row_matches(
        row(due="2027-01-02"),
        {"date": {"property": "due%3F", "mode": "next_days", "days": 7}},
        PROPS,
        **kwargs,
    )


def test_unique_id_depends_on_view_and_filter() -> None:
    base = {CONF_DATA_SOURCE_ID: DATA_SOURCE_ID, CONF_VIEW_ID: None}
    plain = subentry_unique_id(base)
    assert plain.startswith(f"{DATA_SOURCE_ID}_") and len(plain) == len(DATA_SOURCE_ID) + 9
    assert subentry_unique_id({**base, CONF_FILTER: {}}) == plain
    mine = subentry_unique_id({**base, CONF_FILTER: {"people": {"ppl": ["me"]}}})
    theirs = subentry_unique_id({**base, CONF_FILTER: {"people": {"ppl": [USER_ID_2]}}})
    assert len({plain, mine, theirs, subentry_unique_id({**base, CONF_VIEW_ID: "v"})}) == 4
    # Order does not matter.
    assert subentry_unique_id({**base, CONF_FILTER: {"people": {"ppl": ["a", "b"]}}}) == subentry_unique_id(
        {**base, CONF_FILTER: {"people": {"ppl": ["b", "a"]}}}
    )


def test_filter_properties_are_fetched() -> None:
    config = {
        **detect_todo_mapping(PROPS),
        CONF_FILTER: {"people": {"ppl": ["me"]}, "date": {"property": "ct", "mode": "overdue"}},
        "calendar_property": "due%3F",
    }
    ids = filter_property_ids(config)
    assert {"ppl", "ct", "due%3F"} <= set(ids)


def test_timed_values_near_midnight_use_local_days() -> None:
    """00:30 in Stockholm is the previous day in UTC: the (wider) server filter includes it and the
    local check decides; 23:30 local yesterday is overdue, not due today."""
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("Europe/Stockholm")
    kwargs = {"today": TODAY, "me_id": None, "tz": tz}
    next_days = {"date": {"property": "due%3F", "mode": "next_days", "days": 0}}
    overdue = {"date": {"property": "due%3F", "mode": "overdue"}}
    just_after_midnight = row(due="2026-12-25T23:30:00.000Z")  # 00:30 on the 26th locally
    assert row_matches(just_after_midnight, next_days, PROPS, **kwargs)
    assert not row_matches(just_after_midnight, overdue, PROPS, **kwargs)
    late_yesterday = row(due="2026-12-25T22:30:00.000Z")  # 23:30 on the 25th locally
    assert not row_matches(late_yesterday, next_days, PROPS, **kwargs)
    assert row_matches(late_yesterday, overdue, PROPS, **kwargs)
    # The server-side conditions cover both (in UTC days).
    conditions = filter_conditions(next_days, PROPS, today=TODAY, me_id=None)
    assert conditions[0]["date"]["on_or_after"] <= "2026-12-25"
