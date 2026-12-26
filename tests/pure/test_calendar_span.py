"""Calendar spans from date properties (v0.3.0): all-day, timed, ranges, time zones and DST."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.notion_workspace.mapping import (
    calendar_description,
    calendar_span,
    detect_todo_mapping,
    schema_by_id,
    schema_properties,
)
from tests.fixtures import DATA_SOURCE, row

STOCKHOLM = ZoneInfo("Europe/Stockholm")


def page_with(start: str | None, end: str | None = None, time_zone: str | None = None) -> dict:
    page = row(due=None)
    page["properties"]["Förfaller"]["date"] = (
        {"start": start, "end": end, "time_zone": time_zone} if start else None
    )
    return page


def span(start, end=None, time_zone=None):
    return calendar_span(page_with(start, end, time_zone), "due%3F", tz=STOCKHOLM)


def test_no_date() -> None:
    assert span(None) is None
    assert calendar_span(row(), "missing", tz=STOCKHOLM) is None


def test_all_day_end_is_exclusive() -> None:
    single = span("2026-12-24")
    assert single.all_day
    assert (single.start, single.end) == (date(2026, 12, 24), date(2026, 12, 25))
    # Notion's end is inclusive: 24–26 December is three days, ending (exclusive) on the 27th.
    ranged = span("2026-12-24", "2026-12-26")
    assert (ranged.start, ranged.end) == (date(2026, 12, 24), date(2026, 12, 27))
    # An end before the start is treated as a single day.
    assert span("2026-12-24", "2026-12-20").end == date(2026, 12, 25)


def test_all_day_over_dst_change() -> None:
    """25 October 2026: Stockholm goes from +02:00 to +01:00; all-day stays a whole day."""
    result = span("2026-10-25")
    assert (result.start, result.end) == (date(2026, 10, 25), date(2026, 10, 26))


def test_timed_with_offset_and_default_duration() -> None:
    result = span("2026-12-24T15:00:00.000+01:00")
    assert not result.all_day
    assert result.start == datetime(2026, 12, 24, 15, 0, tzinfo=STOCKHOLM)
    assert result.end - result.start == timedelta(hours=1)
    assert calendar_span(
        page_with("2026-12-24T15:00:00.000+01:00"),
        "due%3F",
        tz=STOCKHOLM,
        default_duration=timedelta(minutes=15),
    ).end == datetime(2026, 12, 24, 15, 15, tzinfo=STOCKHOLM)


def test_timed_utc_converted_to_local() -> None:
    result = span("2026-07-01T06:30:00.000Z", "2026-07-01T08:00:00.000Z")
    assert result.start.utcoffset() == timedelta(hours=2)
    assert (result.start.hour, result.end.hour) == (8, 10)


def test_timed_range_over_dst() -> None:
    """01:30 → 03:30 local on 25 October 2026 is three hours (the clock goes back at 03:00)."""
    result = span("2026-10-25T01:30:00+02:00", "2026-10-25T03:30:00+01:00")
    # (Subtracting datetimes of the same zone gives wall time; compare in UTC.)
    assert result.end.astimezone(UTC) - result.start.astimezone(UTC) == timedelta(hours=3)
    assert (result.start.hour, result.end.hour) == (1, 3)


def test_naive_time_with_time_zone_field() -> None:
    result = span("2026-03-29T09:00:00.000", time_zone="Europe/Stockholm")
    assert result.start == datetime(2026, 3, 29, 9, 0, tzinfo=STOCKHOLM)
    assert result.start.utcoffset() == timedelta(hours=2)  # summer time from 29 March
    # Unknown zone: taken as UTC.
    assert span("2026-03-29T09:00:00", time_zone="Mars/Olympus").start.hour == 11


@pytest.mark.parametrize(("end"), ["2026-12-24T10:00:00+01:00", "2026-12-24T09:00:00+01:00"])
def test_timed_end_not_after_start(end: str) -> None:
    result = span("2026-12-24T10:00:00+01:00", end)
    assert result.end - result.start == timedelta(hours=1)


def test_mixed_range_is_all_day() -> None:
    result = span("2026-12-24", "2026-12-26T12:00:00+01:00")
    assert (result.start, result.end) == (date(2026, 12, 24), date(2026, 12, 27))


def test_description_without_page_content() -> None:
    props = schema_properties(DATA_SOURCE)
    config = {**detect_todo_mapping(props), "columns": ["ppl", "tags"]}
    page = row(note="Ta med stege")
    assert (
        calendar_description(page, config, tz=STOCKHOLM, schema=schema_by_id(props))
        == "Ta med stege\n\n**Ansvarig:** Testa Testsson · **Taggar:** El"
    )
