"""Set up a throw-away Home Assistant with this integration against the mock Notion API.

Used for the screenshots in docs/images (see screenshots.py). Needs a venv with
`homeassistant` and `home-assistant-frontend` installed, and aiohttp for the mock:

    python docs/demo/setup_demo.py --hass /path/to/venv/bin/hass --config /tmp/demo-config

It copies the integration into the config directory with the API base URL pointed at the
mock (the integration itself is not changed), starts both, onboards a user "demo" and adds
the integration with the demo databases and pages through the config flow API. It writes
the access token to <config>/demo_token.json and leaves both processes running.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "docs" / "demo"))
import mock_notion as demo

HA = "http://127.0.0.1:8123"
CLIENT_ID = f"{HA}/"
MOCK_PORT = 8765

CONFIGURATION = """
homeassistant:
  name: Home
  time_zone: Europe/Stockholm
  country: SE
  language: en
  unit_system: metric
  currency: EUR
  latitude: 59.33
  longitude: 18.07
  elevation: 20
frontend:
config:
http:
history:
logbook:
recorder:
  purge_keep_days: 1
automation: !include automations.yaml
logger:
  default: warning
  logs:
    custom_components.notion_workspace: info
"""

DASHBOARD = {
    "views": [
        {
            "title": "Tasks",
            "path": "tasks",
            "cards": [{"type": "todo-list", "entity": "todo.household", "title": "Household"}],
        },
        {
            "title": "Calendar",
            "path": "calendar",
            "cards": [
                {"type": "calendar", "entities": ["calendar.household_calendar"], "initial_view": "listWeek"}
            ],
        },
        {
            "title": "Table",
            "path": "table",
            "cards": [
                {
                    "type": "markdown",
                    "title": "Household",
                    "content": "{{ state_attr('sensor.household_table', 'markdown') }}",
                }
            ],
        },
        {
            "title": "Manual",
            "path": "manual",
            "cards": [
                {
                    "type": "markdown",
                    "title": "📘 House manual",
                    "content": "{{ state_attr('sensor.house_manual_content', 'markdown') }}",
                }
            ],
        },
        {
            "title": "Heating",
            "path": "heating",
            "cards": [
                {
                    "type": "entities",
                    "title": "🔥 Heating",
                    "entities": [
                        {"entity": "select.heating_mode", "name": "Mode"},
                        {"entity": "number.heating_target_temperature", "name": "Target temperature"},
                        {"entity": "date.heating_next_service", "name": "Next service"},
                        {"entity": "switch.heating_filter_replaced", "name": "Filter replaced"},
                        {"entity": "text.heating_notes", "name": "Notes"},
                    ],
                }
            ],
        },
    ]
}

AUTOMATIONS = """
- id: notify_assigned_task
  alias: Tell Alex about new tasks
  description: When a task in Notion is assigned to Alex
  triggers:
    - trigger: event
      event_type: notion_workspace_item_event
      event_data:
        type: item_changed
        subentry_title: Household
  conditions:
    - condition: template
      value_template: "{{ 'Alex' in trigger.event.data.added_assignees }}"
  actions:
    - action: persistent_notification.create
      data:
        title: New task for you
        message: "{{ trigger.event.data.title }}"
"""


def _wait(url: str, timeout: float = 240) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            requests.get(url, timeout=2)
            return
        except requests.RequestException:
            time.sleep(1)
    raise TimeoutError(url)


def prepare(config: Path) -> None:
    if config.exists():
        shutil.rmtree(config)
    (config / ".storage").mkdir(parents=True)
    (config / "configuration.yaml").write_text(CONFIGURATION)
    (config / "automations.yaml").write_text(AUTOMATIONS)
    target = config / "custom_components" / "notion_workspace"
    shutil.copytree(
        ROOT / "custom_components" / "notion_workspace", target, ignore=shutil.ignore_patterns("__pycache__")
    )
    const = target / "const.py"
    const.write_text(
        const.read_text().replace('"https://api.notion.com/v1"', f'"http://127.0.0.1:{MOCK_PORT}/v1"', 1)
    )
    (config / ".storage" / "lovelace").write_text(
        json.dumps({"version": 1, "minor_version": 1, "key": "lovelace", "data": {"config": DASHBOARD}})
    )


async def _save_dashboard(access_token: str) -> None:
    import aiohttp

    async with (
        aiohttp.ClientSession() as session,
        session.ws_connect(f"{HA.replace('http', 'ws')}/api/websocket") as ws,
    ):
        await ws.receive_json()
        await ws.send_json({"type": "auth", "access_token": access_token})
        await ws.receive_json()
        await ws.send_json({"id": 1, "type": "lovelace/config/save", "config": DASHBOARD})
        result = await ws.receive_json()
        assert result.get("success"), result


def save_dashboard(access_token: str) -> None:
    """Store the demo dashboard (also when Home Assistant is already running)."""
    import asyncio

    asyncio.run(_save_dashboard(access_token))


def onboard() -> dict:
    resp = requests.post(
        f"{HA}/api/onboarding/users",
        json={
            "client_id": CLIENT_ID,
            "name": "Demo",
            "username": "demo",
            "password": "demo-demo",
            "language": "en",
        },
        timeout=30,
    )
    resp.raise_for_status()
    code = resp.json()["auth_code"]
    tokens = requests.post(
        f"{HA}/auth/token",
        data={"grant_type": "authorization_code", "code": code, "client_id": CLIENT_ID},
        timeout=30,
    ).json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    for step, body in (
        ("core_config", {}),
        ("analytics", {}),
        ("integration", {"client_id": CLIENT_ID, "redirect_uri": f"{HA}/?auth_callback=1"}),
    ):
        requests.post(f"{HA}/api/onboarding/{step}", json=body, headers=headers, timeout=30)
    return tokens


def _flow(headers: dict, path: str, body: dict) -> dict:
    resp = requests.post(f"{HA}/api/config/config_entries/{path}", json=body, headers=headers, timeout=60)
    resp.raise_for_status()
    result = resp.json()
    if result.get("errors"):
        raise RuntimeError(result)
    return result


def add_integration(tokens: dict) -> None:
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    flow = _flow(headers, "flow", {"handler": "notion_workspace"})
    fid = flow["flow_id"]
    _flow(headers, f"flow/{fid}", {"next_step_id": "token"})
    _flow(headers, f"flow/{fid}", {"api_token": "ntn_demo"})
    _flow(headers, f"flow/{fid}", {"databases": [demo.HOUSEHOLD]})
    # Database rows are listed after a search; submitting the same search again continues.
    _flow(headers, f"flow/{fid}", {"pages": [demo.MANUAL], "search": "Heating"})
    _flow(headers, f"flow/{fid}", {"pages": [demo.MANUAL, demo.HEATING], "search": "Heating"})
    _flow(
        headers,
        f"flow/{fid}",
        {
            "name": "Household",
            "columns": ["ppl", "room"],
            "show_content": True,
            "todo": {
                "todo_enabled": True,
                "done_property": "st%3Ax",
                "done_values": ["st%3Ax|opt-done"],
                "open_value": "st%3Ax|opt-not-started",
                "due_property": "due%3D",
                "description_property": "note",
                "assignee_property": "ppl",
                "completed_days": 1,
            },
            "calendar_property": "due%3D",
            "filter": {},
            "scan_interval": 15,
        },
    )
    _flow(
        headers,
        f"flow/{fid}",
        {
            "name": "House manual",
            "show_markdown": True,
            "properties": ["meta:last_edited_time"],
            "scan_interval": 30,
        },
    )
    result = _flow(
        headers,
        f"flow/{fid}",
        {
            "name": "Heating",
            "show_markdown": False,
            "properties": ["meta:last_edited_by"],
            "editable_properties": ["mode", "temp", "svc", "filt", "note"],
            "scan_interval": 30,
        },
    )
    assert result["type"] == "create_entry", result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hass", required=True, help="path to the hass executable of a venv")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--dashboard-only", action="store_true", help="only update the dashboard")
    args = parser.parse_args()
    if args.dashboard_only:
        save_dashboard(json.loads((args.config / "demo_token.json").read_text())["access_token"])
        return
    prepare(args.config)
    env = {**os.environ, "TZ": "Europe/Stockholm"}
    log = open(args.config / "processes.log", "w")  # noqa: SIM115
    subprocess.Popen(
        [sys.executable, str(ROOT / "docs" / "demo" / "mock_notion.py"), "--port", str(MOCK_PORT)],
        stdout=log,
        stderr=log,
        env=env,
    )
    subprocess.Popen([args.hass, "-c", str(args.config)], stdout=log, stderr=log, env=env)
    _wait(f"http://127.0.0.1:{MOCK_PORT}/v1/users/me")
    _wait(f"{HA}/api/onboarding")
    time.sleep(3)
    tokens = onboard()
    add_integration(tokens)
    save_dashboard(tokens["access_token"])
    (args.config / "demo_token.json").write_text(json.dumps(tokens))
    print("Home Assistant is ready at", HA)


if __name__ == "__main__":
    main()
