"""Validate values from Home Assistant and build Notion property payloads.

Used by the set_property and create_item actions and by the editable page entities.
No Home Assistant imports, so this module is unit tested on its own; errors carry a
translation key that the callers turn into a ServiceValidationError.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from typing import Any

from .mapping import SchemaProperty, status_options
from .properties import rich_text_payload

# Property types the actions can write.
WRITABLE_TYPES = frozenset(
    {
        "title",
        "rich_text",
        "number",
        "select",
        "multi_select",
        "status",
        "date",
        "checkbox",
        "url",
        "email",
        "phone_number",
        "people",
    }
)
# Text-like types shown as a text entity on pages.
TEXT_TYPES = frozenset({"title", "rich_text", "url", "email", "phone_number"})
# Page property types that have an editable entity (select, number, switch, date/datetime, text).
# multi_select and people are writable with the set_property action only.
EDITABLE_ENTITY_TYPES = TEXT_TYPES | {"select", "status", "number", "checkbox", "date"}

ME = "me"
TRUE_STRINGS = frozenset({"true", "on", "yes", "1", "checked", "ja", "sant"})
FALSE_STRINGS = frozenset({"false", "off", "no", "0", "unchecked", "nej", "falskt", ""})

_UUID_RE = re.compile(
    r"([0-9a-f]{8})-?([0-9a-f]{4})-?([0-9a-f]{4})-?([0-9a-f]{4})-?([0-9a-f]{12})", re.IGNORECASE
)


class WriteError(ValueError):
    """A value that cannot be written; `key` is a translation key under exceptions."""

    def __init__(self, key: str, **placeholders: Any) -> None:
        """Initialize the error."""
        super().__init__(f"{key}: {placeholders}")
        self.key = key
        self.placeholders = {k: str(v) for k, v in placeholders.items()}


def normalize_id(value: str | None) -> str | None:
    """Return a dashed lowercase UUID from an id, a dashless id or a Notion URL; None if there is none."""
    if not value:
        return None
    text = str(value).strip().lower()
    # In a URL the id is the last 32 hex characters of the path (after the page slug).
    path = text.split("?", 1)[0].split("#", 1)[0].rstrip("/")
    matches = list(_UUID_RE.finditer(path))
    if not matches:
        return None
    return "-".join(matches[-1].groups())


def find_property(props: Sequence[SchemaProperty], key: str) -> SchemaProperty:
    """Find a schema property by id or name (exact, then case-insensitive)."""
    key = str(key)
    for prop in props:
        if prop.id == key:
            return prop
    for prop in props:
        if prop.name == key:
            return prop
    folded = key.strip().casefold()
    for prop in props:
        if prop.name.casefold() == folded:
            return prop
    raise WriteError("unknown_property", property=key)


@dataclass(slots=True)
class WriteContext:
    """What value conversion needs beyond the schema."""

    tz: tzinfo | None = None
    # Users the integration knows: id -> display name.
    users: Mapping[str, str] | None = None
    me_id: str | None = None
    # Allow select/multi_select option names that do not exist yet (Notion then creates them).
    create_options: bool = False


def _option_name(prop: SchemaProperty, name: str, ctx: WriteContext) -> str:
    """Return the schema's spelling of an option name, or raise for unknown ones."""
    options = [o.get("name") for o in status_options(prop) if o.get("name")]
    if name in options:
        return name
    folded = name.casefold()
    for option in options:
        if option.casefold() == folded:
            return option
    if prop.type != "status" and ctx.create_options:
        return name
    raise WriteError(
        "unknown_option",
        property=prop.name,
        value=name,
        options=", ".join(options) or "–",
    )


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [v.strip() for v in str(value).split(",")]


def _as_bool(prop: SchemaProperty, value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().casefold() if value is not None else ""
    if text in TRUE_STRINGS:
        return True
    if text in FALSE_STRINGS:
        return False
    raise WriteError("invalid_value", property=prop.name, value=value, expected="true/false")


def _as_number(prop: SchemaProperty, value: Any) -> float | int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise WriteError("invalid_value", property=prop.name, value=value, expected="number")
    if isinstance(value, (int, float)):
        return value
    try:
        number = float(str(value).strip().replace(",", ".").replace(" ", ""))
    except ValueError as err:
        raise WriteError("invalid_value", property=prop.name, value=value, expected="number") from err
    return int(number) if number.is_integer() else number


def _date_value(prop: SchemaProperty, value: Any, tz: tzinfo | None) -> str:
    """One date or datetime as a Notion ISO string; naive datetimes are taken in tz."""
    if isinstance(value, datetime):
        parsed: date | datetime = value
    elif isinstance(value, date):
        return value.isoformat()
    else:
        text = str(value).strip()
        try:
            if len(text) == 10:
                return date.fromisoformat(text).isoformat()
            parsed = datetime.fromisoformat(text)
        except ValueError as err:
            raise WriteError(
                "invalid_value", property=prop.name, value=value, expected="YYYY-MM-DD or ISO datetime"
            ) from err
    assert isinstance(parsed, datetime)
    if parsed.tzinfo is None and tz is not None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed.isoformat()


def date_value_payload(prop: SchemaProperty, value: Any, tz: tzinfo | None = None) -> dict[str, Any]:
    """A date property value: a date, a datetime, {start, end} or None (clears it)."""
    if value is None or value == "":
        return {"date": None}
    if isinstance(value, Mapping):
        if not value.get("start"):
            if value.get("end"):
                raise WriteError("invalid_value", property=prop.name, value=value, expected="start")
            return {"date": None}
        payload = {"start": _date_value(prop, value["start"], tz)}
        if value.get("end"):
            payload["end"] = _date_value(prop, value["end"], tz)
            if (len(payload["start"]) == 10) != (len(payload["end"]) == 10):
                raise WriteError(
                    "invalid_value",
                    property=prop.name,
                    value=value,
                    expected="start and end of the same kind",
                )
        return {"date": payload}
    return {"date": {"start": _date_value(prop, value, tz)}}


def _user_id(prop: SchemaProperty, value: Any, ctx: WriteContext) -> str:
    text = str(value).strip()
    if text.casefold() == ME:
        if not ctx.me_id:
            raise WriteError("unknown_user", property=prop.name, value=text)
        return ctx.me_id
    user_id = normalize_id(text)
    if user_id and len(text.replace("-", "")) == 32:
        return user_id
    users = ctx.users or {}
    matches = [uid for uid, name in users.items() if name == text]
    if not matches:
        matches = [uid for uid, name in users.items() if name.casefold() == text.casefold()]
    if len(matches) == 1:
        return matches[0]
    raise WriteError(
        "ambiguous_user" if matches else "unknown_user",
        property=prop.name,
        value=text,
    )


def property_payload(prop: SchemaProperty, value: Any, ctx: WriteContext | None = None) -> dict[str, Any]:
    """Validate a value for a property and return its Notion payload ({type: value})."""
    ctx = ctx or WriteContext()
    ptype = prop.type
    if ptype not in WRITABLE_TYPES:
        raise WriteError("unsupported_type", property=prop.name, type=ptype)
    if ptype in ("title", "rich_text"):
        return {ptype: rich_text_payload("" if value is None else str(value))}
    if ptype in ("url", "email", "phone_number"):
        text = "" if value is None else str(value).strip()
        return {ptype: text or None}
    if ptype == "number":
        return {"number": _as_number(prop, value)}
    if ptype == "checkbox":
        return {"checkbox": _as_bool(prop, value)}
    if ptype in ("select", "status"):
        if value is None or str(value).strip() == "":
            if ptype == "status":
                raise WriteError("invalid_value", property=prop.name, value="", expected="a status option")
            return {"select": None}
        return {ptype: {"name": _option_name(prop, str(value).strip(), ctx)}}
    if ptype == "multi_select":
        names: list[str] = []
        for item in _as_list(value):
            name = str(item).strip()
            if name:
                name = _option_name(prop, name, ctx)
                if name not in names:
                    names.append(name)
        return {"multi_select": [{"name": name} for name in names]}
    if ptype == "date":
        return date_value_payload(prop, value, ctx.tz)
    # people
    ids: list[str] = []
    for item in _as_list(value):
        if str(item).strip():
            user_id = _user_id(prop, item, ctx)
            if user_id not in ids:
                ids.append(user_id)
    return {"people": [{"id": user_id} for user_id in ids]}


def properties_payload(
    props: Sequence[SchemaProperty], values: Mapping[str, Any], ctx: WriteContext | None = None
) -> dict[str, Any]:
    """Payload for several properties given by name or id: {property id: value payload}."""
    payload: dict[str, Any] = {}
    for key, value in values.items():
        prop = find_property(props, key)
        if prop.id in payload:
            raise WriteError("duplicate_property", property=prop.name)
        payload[prop.id] = property_payload(prop, value, ctx)
    return payload


# Page content for create_item: a small markdown subset turned into blocks.

_HEADING_RE = re.compile(r"^(#{1,3})\s+(.*)$")
_TODO_RE = re.compile(r"^[-*+]\s+\[( |x|X)\]\s+(.*)$")
_BULLET_RE = re.compile(r"^[-*+]\s+(.*)$")
_NUMBERED_RE = re.compile(r"^\d+[.)]\s+(.*)$")


def _block(kind: str, text: str, **extra: Any) -> dict[str, Any]:
    return {"object": "block", "type": kind, kind: {"rich_text": rich_text_payload(text), **extra}}


def markdown_blocks(markdown: str | None) -> list[dict[str, Any]]:
    """Blocks for page content: headings (#–###), bullet, numbered and to-do lists, quotes,
    dividers and paragraphs (consecutive lines join into one). Inline formatting stays as text."""
    blocks: list[dict[str, Any]] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            blocks.append(_block("paragraph", "\n".join(paragraph)))
            paragraph.clear()

    for raw in (markdown or "").splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue
        if line in ("---", "***", "___"):
            flush()
            blocks.append({"object": "block", "type": "divider", "divider": {}})
        elif match := _HEADING_RE.match(line):
            flush()
            blocks.append(_block(f"heading_{len(match.group(1))}", match.group(2)))
        elif match := _TODO_RE.match(line):
            flush()
            blocks.append(_block("to_do", match.group(2), checked=match.group(1) != " "))
        elif match := _BULLET_RE.match(line):
            flush()
            blocks.append(_block("bulleted_list_item", match.group(1)))
        elif match := _NUMBERED_RE.match(line):
            flush()
            blocks.append(_block("numbered_list_item", match.group(1)))
        elif line.startswith(">"):
            flush()
            blocks.append(_block("quote", line.lstrip("> ").strip()))
        else:
            paragraph.append(line)
    flush()
    return blocks
