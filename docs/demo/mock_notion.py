"""A small stand-in for the Notion API with an invented demo workspace, for screenshots.

Everything here is made up (a household task board, a house manual, two people called
Alex and Sam). Dates are relative to the day the server starts, so the screenshots always
show upcoming tasks. Only what the integration uses is implemented, and only loosely:
queries return every row (the integration filters and hides old done rows itself).

    python docs/demo/mock_notion.py --port 8765
"""

from __future__ import annotations

import argparse
import copy
import itertools
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from aiohttp import web

TODAY = datetime.now(UTC).astimezone().date()
NOW = datetime.now(UTC).replace(microsecond=0)


def _iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:00.000Z")


def _day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


def _rich(text: str) -> list[dict[str, Any]]:
    return [{"type": "text", "text": {"content": text, "link": None}, "plain_text": text, "href": None}]


def _id(n: int) -> str:
    return str(uuid.UUID(int=0xDE40_0000_0000_4000_8000_0000_0000_0000 + n))


ALEX = {"object": "user", "id": _id(1), "type": "person", "name": "Alex", "avatar_url": None, "person": {}}
SAM = {"object": "user", "id": _id(2), "type": "person", "name": "Sam", "avatar_url": None, "person": {}}
BOT = {"object": "user", "id": _id(3), "type": "bot", "name": "Home Assistant", "bot": {}}
USERS = [ALEX, SAM, BOT]

HOUSEHOLD_DB, HOUSEHOLD = _id(10), _id(11)
SYSTEMS_DB, SYSTEMS = _id(20), _id(21)
SHOPPING_DB, SHOPPING = _id(30), _id(31)
RECIPES_DB, RECIPES = _id(40), _id(41)
VIEW_MINE, VIEW_ALL = _id(50), _id(51)
MANUAL, HEATING = _id(60), _id(61)


def _options(*names_colors: tuple[str, str]) -> list[dict[str, Any]]:
    return [
        {"id": f"opt-{name.lower().replace(' ', '-')}", "name": name, "color": color}
        for name, color in names_colors
    ]


STATUS_OPTIONS = _options(("Not started", "default"), ("In progress", "blue"), ("Done", "green"))
ROOM_OPTIONS = _options(
    ("Kitchen", "orange"),
    ("Garden", "green"),
    ("Bathroom", "blue"),
    ("Garage", "gray"),
    ("Living room", "yellow"),
)
TAG_OPTIONS = _options(("Safety", "red"), ("Plumbing", "blue"), ("Outdoor", "green"), ("Quick", "purple"))
MODE_OPTIONS = _options(("Comfort", "orange"), ("Eco", "green"), ("Away", "gray"))


def _schema(props: dict[str, tuple[str, str, dict[str, Any]]]) -> dict[str, Any]:
    return {
        name: {"id": pid, "name": name, "type": ptype, ptype: config}
        for name, (pid, ptype, config) in props.items()
    }


def _data_source(ds_id: str, db_id: str, title: str, icon: str, props: dict[str, Any]) -> dict[str, Any]:
    return {
        "object": "data_source",
        "id": ds_id,
        "title": _rich(title),
        "icon": {"type": "emoji", "emoji": icon},
        "parent": {"type": "database_id", "database_id": db_id},
        "created_time": _iso(NOW - timedelta(days=90)),
        "last_edited_time": _iso(NOW - timedelta(hours=2)),
        "in_trash": False,
        "properties": props,
        "url": f"https://www.notion.so/{db_id.replace('-', '')}",
    }


DATA_SOURCES = {
    HOUSEHOLD: _data_source(
        HOUSEHOLD,
        HOUSEHOLD_DB,
        "Household",
        "🏠",
        _schema(
            {
                "Task": ("title", "title", {}),
                "Status": (
                    "st%3Ax",
                    "status",
                    {
                        "options": STATUS_OPTIONS,
                        "groups": [
                            {"id": "g-todo", "name": "To-do", "option_ids": ["opt-not-started"]},
                            {"id": "g-prog", "name": "In progress", "option_ids": ["opt-in-progress"]},
                            {"id": "g-done", "name": "Complete", "option_ids": ["opt-done"]},
                        ],
                    },
                ),
                "Due": ("due%3D", "date", {}),
                "Assignee": ("ppl", "people", {}),
                "Room": ("room", "select", {"options": ROOM_OPTIONS}),
                "Tags": ("tags", "multi_select", {"options": TAG_OPTIONS}),
                "Notes": ("note", "rich_text", {}),
                "Cost": ("cost", "number", {"format": "euro"}),
            }
        ),
    ),
    SYSTEMS: _data_source(
        SYSTEMS,
        SYSTEMS_DB,
        "Home systems",
        "🔧",
        _schema(
            {
                "Name": ("title", "title", {}),
                "Mode": ("mode", "select", {"options": MODE_OPTIONS}),
                "Target temperature": ("temp", "number", {"format": "number"}),
                "Next service": ("svc", "date", {}),
                "Filter replaced": ("filt", "checkbox", {}),
                "Notes": ("note", "rich_text", {}),
            }
        ),
    ),
    SHOPPING: _data_source(
        SHOPPING,
        SHOPPING_DB,
        "Shopping list",
        "🛒",
        _schema({"Item": ("title", "title", {}), "Bought": ("b", "checkbox", {})}),
    ),
    RECIPES: _data_source(
        RECIPES,
        RECIPES_DB,
        "Recipes",
        "🍲",
        _schema({"Recipe": ("title", "title", {}), "Tried": ("t", "checkbox", {})}),
    ),
}

VIEWS = {
    VIEW_ALL: {
        "object": "view",
        "id": VIEW_ALL,
        "name": "All tasks",
        "type": "table",
        "filter": None,
        "sorts": [],
    },
    VIEW_MINE: {
        "object": "view",
        "id": VIEW_MINE,
        "name": "My tasks",
        "type": "board",
        "filter": {"property": "ppl", "people": {"contains": ALEX["id"]}},
        "sorts": [{"property": "due%3D", "direction": "ascending"}],
    },
}

_row_ids = itertools.count(100)


def _option(options: list[dict[str, Any]], name: str | None) -> dict[str, Any] | None:
    return next((o for o in options if o["name"] == name), None)


def _household_row(
    title: str,
    status: str,
    *,
    due: str | None = None,
    due_end: str | None = None,
    who: dict[str, Any] | None = None,
    room: str | None = None,
    tags: tuple[str, ...] = (),
    note: str = "",
    cost: float | None = None,
    edited: datetime | None = None,
) -> dict[str, Any]:
    page_id = _id(next(_row_ids))
    return {
        "object": "page",
        "id": page_id,
        "created_time": _iso(NOW - timedelta(days=14)),
        "last_edited_time": _iso(edited or NOW - timedelta(days=2)),
        "created_by": {"object": "user", "id": ALEX["id"]},
        "last_edited_by": {"object": "user", "id": SAM["id"]},
        "parent": {"type": "data_source_id", "data_source_id": HOUSEHOLD, "database_id": HOUSEHOLD_DB},
        "in_trash": False,
        "icon": None,
        "url": f"https://www.notion.so/{page_id.replace('-', '')}",
        "properties": {
            "Task": {"id": "title", "type": "title", "title": _rich(title)},
            "Status": {"id": "st%3Ax", "type": "status", "status": _option(STATUS_OPTIONS, status)},
            "Due": {
                "id": "due%3D",
                "type": "date",
                "date": {"start": due, "end": due_end, "time_zone": None} if due else None,
            },
            "Assignee": {"id": "ppl", "type": "people", "people": [who] if who else []},
            "Room": {"id": "room", "type": "select", "select": _option(ROOM_OPTIONS, room)},
            "Tags": {
                "id": "tags",
                "type": "multi_select",
                "multi_select": [_option(TAG_OPTIONS, t) for t in tags],
            },
            "Notes": {"id": "note", "type": "rich_text", "rich_text": _rich(note) if note else []},
            "Cost": {"id": "cost", "type": "number", "number": cost},
        },
    }


def _timed(offset: int, hour: int, minute: int = 0) -> str:
    """A local time on a day, written with the server's UTC offset (good enough for a demo)."""
    local = datetime.combine(TODAY + timedelta(days=offset), datetime.min.time()).replace(
        hour=hour, minute=minute
    )
    return local.astimezone().isoformat(timespec="minutes")


ROWS: dict[str, list[dict[str, Any]]] = {
    HOUSEHOLD: [
        _household_row(
            "Fix the dripping tap",
            "Not started",
            due=_day(-1),
            who=ALEX,
            room="Bathroom",
            tags=("Plumbing",),
            note="New washer is in the drawer",
            cost=4.5,
        ),
        _household_row(
            "Water the plants", "Not started", due=_day(0), who=SAM, room="Living room", tags=("Quick",)
        ),
        _household_row(
            "Replace smoke detector batteries",
            "Not started",
            due=_day(1),
            who=ALEX,
            room="Living room",
            tags=("Safety", "Quick"),
            cost=12,
        ),
        _household_row(
            "Clean the gutters",
            "In progress",
            due=_day(3),
            who=SAM,
            room="Garden",
            tags=("Outdoor",),
            note="Borrow the long ladder from next door",
        ),
        _household_row("Book the chimney sweep", "Not started", due=_timed(5, 10), who=SAM, tags=("Safety",)),
        _household_row("Defrost the freezer", "Not started", due=_day(8), who=ALEX, room="Kitchen"),
        _household_row(
            "Oil the garden furniture",
            "Not started",
            due=_day(11),
            due_end=_day(12),
            who=SAM,
            room="Garden",
            tags=("Outdoor",),
            cost=18,
        ),
        _household_row("Sort the garage shelves", "Not started", who=ALEX, room="Garage"),
        _household_row(
            "Change the furnace filter",
            "Done",
            due=_day(-2),
            who=ALEX,
            room="Garage",
            edited=NOW - timedelta(hours=3),
            cost=22,
        ),
    ],
    SYSTEMS: [],
    SHOPPING: [],
    RECIPES: [],
}

HEATING_PAGE = {
    "object": "page",
    "id": HEATING,
    "created_time": _iso(NOW - timedelta(days=60)),
    "last_edited_time": _iso(NOW - timedelta(hours=5)),
    "created_by": {"object": "user", "id": ALEX["id"]},
    "last_edited_by": {"object": "user", "id": ALEX["id"]},
    "parent": {"type": "data_source_id", "data_source_id": SYSTEMS, "database_id": SYSTEMS_DB},
    "in_trash": False,
    "icon": {"type": "emoji", "emoji": "🔥"},
    "url": f"https://www.notion.so/{HEATING.replace('-', '')}",
    "properties": {
        "Name": {"id": "title", "type": "title", "title": _rich("Heating")},
        "Mode": {"id": "mode", "type": "select", "select": _option(MODE_OPTIONS, "Eco")},
        "Target temperature": {"id": "temp", "type": "number", "number": 20.5},
        "Next service": {
            "id": "svc",
            "type": "date",
            "date": {"start": _day(24), "end": None, "time_zone": None},
        },
        "Filter replaced": {"id": "filt", "type": "checkbox", "checkbox": True},
        "Notes": {"id": "note", "type": "rich_text", "rich_text": _rich("Bleed the radiators in autumn")},
    },
}
ROWS[SYSTEMS].append(HEATING_PAGE)

MANUAL_PAGE = {
    "object": "page",
    "id": MANUAL,
    "created_time": _iso(NOW - timedelta(days=200)),
    "last_edited_time": _iso(NOW - timedelta(days=1)),
    "created_by": {"object": "user", "id": ALEX["id"]},
    "last_edited_by": {"object": "user", "id": SAM["id"]},
    "parent": {"type": "workspace", "workspace": True},
    "in_trash": False,
    "icon": {"type": "emoji", "emoji": "📘"},
    "url": f"https://www.notion.so/{MANUAL.replace('-', '')}",
    "properties": {"title": {"id": "title", "type": "title", "title": _rich("House manual")}},
}

MARKDOWN = {  # Notion-flavored Markdown (markdown_version=v2)
    MANUAL: (
        "## Water\n\n"
        '<callout icon="💡" color="yellow_bg">\nThe main water valve is under the kitchen sink, behind the bin.\n</callout>\n\n'
        "- Turn **clockwise** to close\n- Open the garden tap to drain the pipes in winter\n\n"
        "## Electricity\n\n"
        "The fuse box is in the hallway cupboard.\n\n"
        '<table header-row="true">\n<tr>\n<td>Fuse</td>\n<td>Circuit</td>\n</tr>\n<tr>\n<td>1</td>\n<td>Kitchen</td>\n</tr>\n'
        "<tr>\n<td>2</td>\n<td>Living room and hallway</td>\n</tr>\n<tr>\n<td>3</td>\n<td>Bathroom (floor heating)</td>\n</tr>\n"
        "<tr>\n<td>4</td>\n<td>Garage and garden</td>\n</tr>\n</table>\n\n"
        "## Bins\n\n"
        "- [x] Food waste: Mondays\n- [ ] Paper and plastic: every other Thursday\n"
    ),
    HEATING: "Serviced every autumn. Bleed the radiators before the first cold week.",
}
ROW_MARKDOWN = {
    "Fix the dripping tap": "## Steps\n\n1. Close the valve under the sink\n2. Replace the washer\n3. Check for drips",
    "Clean the gutters": "- Ladder from next door\n- Gloves and a bucket\n- Check the downpipe at the corner",
}

PAGES = {MANUAL: MANUAL_PAGE, HEATING: HEATING_PAGE}


def _all_pages() -> dict[str, dict[str, Any]]:
    pages = dict(PAGES)
    for rows in ROWS.values():
        pages.update({row["id"]: row for row in rows})
    return pages


def _title(obj: dict[str, Any]) -> str:
    if obj.get("object") == "data_source":
        return "".join(t["plain_text"] for t in obj["title"])
    for prop in obj["properties"].values():
        if prop["type"] == "title":
            return "".join(t["plain_text"] for t in prop["title"])
    return ""


def _list(results: list[dict[str, Any]]) -> web.Response:
    return web.json_response({"object": "list", "results": results, "has_more": False, "next_cursor": None})


def _not_found() -> web.Response:
    return web.json_response(
        {"object": "error", "status": 404, "code": "object_not_found", "message": "Not found"}, status=404
    )


async def users_me(request: web.Request) -> web.Response:
    # A second token belongs to another user, so the setup flow can be shown again for screenshots.
    if request.headers.get("Authorization", "").endswith("ntn_second"):
        return web.json_response(SAM)
    return web.json_response(ALEX)


async def users(request: web.Request) -> web.Response:
    return _list(USERS)


async def user(request: web.Request) -> web.Response:
    found = next((u for u in USERS if u["id"] == request.match_info["id"]), None)
    return web.json_response(found) if found else _not_found()


async def search(request: web.Request) -> web.Response:
    body = await request.json()
    query = (body.get("query") or "").casefold()
    kind = (body.get("filter") or {}).get("value")
    objects: list[dict[str, Any]] = []
    if kind in (None, "data_source"):
        objects += list(DATA_SOURCES.values())
    if kind in (None, "page"):
        objects += list(_all_pages().values())
    return _list([o for o in objects if query in _title(o).casefold()])


async def data_source(request: web.Request) -> web.Response:
    found = DATA_SOURCES.get(request.match_info["id"])
    return web.json_response(found) if found else _not_found()


def _due_key(row: dict[str, Any]) -> str:
    value = next((p.get("date") for p in row["properties"].values() if p["type"] == "date"), None)
    return (value or {}).get("start") or "9999"


async def query(request: web.Request) -> web.Response:
    rows = ROWS.get(request.match_info["id"])
    if rows is None:
        return _not_found()
    return _list(sorted((copy.deepcopy(r) for r in rows), key=_due_key))


async def views(request: web.Request) -> web.Response:
    if request.query.get("database_id") == HOUSEHOLD_DB:
        return _list([{"object": "view", "id": view_id} for view_id in VIEWS])
    return _list([])


async def view(request: web.Request) -> web.Response:
    found = VIEWS.get(request.match_info["id"])
    return web.json_response(found) if found else _not_found()


async def page(request: web.Request) -> web.Response:
    found = _all_pages().get(request.match_info["id"])
    return web.json_response(found) if found else _not_found()


async def markdown(request: web.Request) -> web.Response:
    if request.query.get("markdown_version") != "v2":
        # Like API version 2026-12-01: enhanced markdown (v1) is rejected.
        return web.json_response(
            {
                "object": "error",
                "status": 400,
                "code": "validation_error",
                "message": "markdown_version must be v2",
            },
            status=400,
        )
    found = _all_pages().get(request.match_info["id"])
    if not found:
        return _not_found()
    text = MARKDOWN.get(found["id"]) or ROW_MARKDOWN.get(_title(found), "")
    return web.json_response(
        {"object": "page_markdown", "markdown": text, "truncated": False, "unknown_block_ids": []}
    )


def _schema_for(page_obj: dict[str, Any]) -> dict[str, Any]:
    parent = page_obj.get("parent") or {}
    return (DATA_SOURCES.get(parent.get("data_source_id")) or {}).get("properties") or {}


def _apply(page_obj: dict[str, Any], updates: dict[str, Any]) -> None:
    schema = _schema_for(page_obj)
    by_id = {p["id"]: (name, p) for name, p in page_obj["properties"].items()}
    for key, value in updates.items():
        name, prop = by_id.get(key) or (key, page_obj["properties"].get(key))
        if prop is None:
            continue
        ptype = prop["type"]
        new = value.get(ptype)
        if ptype in ("select", "status") and new:
            options = (schema.get(name) or {}).get(ptype, {}).get("options", [])
            wanted = new.get("name") or next((o["name"] for o in options if o["id"] == new.get("id")), None)
            new = _option(options, wanted) or {"id": f"opt-{wanted}", "name": wanted, "color": "default"}
        elif ptype in ("title", "rich_text"):
            new = [_rich(part["text"]["content"])[0] for part in new or []]
        elif ptype == "people":
            new = [next((u for u in USERS if u["id"] == p["id"]), p) for p in new or []]
        elif ptype == "multi_select":
            options = (schema.get(name) or {}).get("multi_select", {}).get("options", [])
            new = [_option(options, o["name"]) or {"name": o["name"], "color": "default"} for o in new or []]
        prop[ptype] = new
    page_obj["last_edited_time"] = _iso(datetime.now(UTC))


async def update_page(request: web.Request) -> web.Response:
    found = _all_pages().get(request.match_info["id"])
    if not found:
        return _not_found()
    _apply(found, (await request.json()).get("properties") or {})
    return web.json_response(found)


async def create_page(request: web.Request) -> web.Response:
    body = await request.json()
    ds_id = body["parent"]["data_source_id"]
    if ds_id != HOUSEHOLD:
        return _not_found()
    new = _household_row("", "Not started", edited=datetime.now(UTC))
    _apply(new, body.get("properties") or {})
    ROWS[HOUSEHOLD].append(new)
    return web.json_response(new)


async def append_children(request: web.Request) -> web.Response:
    return _list([])


def make_app() -> web.Application:
    app = web.Application()
    app.router.add_get("/v1/users/me", users_me)
    app.router.add_get("/v1/users", users)
    app.router.add_get("/v1/users/{id}", user)
    app.router.add_post("/v1/search", search)
    app.router.add_get("/v1/data_sources/{id}", data_source)
    app.router.add_post("/v1/data_sources/{id}/query", query)
    app.router.add_get("/v1/views", views)
    app.router.add_get("/v1/views/{id}", view)
    app.router.add_get("/v1/pages/{id}/markdown", markdown)
    app.router.add_get("/v1/pages/{id}", page)
    app.router.add_patch("/v1/pages/{id}", update_page)
    app.router.add_post("/v1/pages", create_page)
    app.router.add_patch("/v1/blocks/{id}/children", append_children)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    web.run_app(make_app(), host="127.0.0.1", port=parser.parse_args().port)
