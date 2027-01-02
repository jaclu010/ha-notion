# Notion Workspace for Home Assistant

Your Notion databases and pages in Home Assistant: task lists you can check off from the dashboard, a calendar of due dates, page content in a markdown card, and automations that react when something changes in Notion.

<p>
  <img src="docs/images/todo-list.png" alt="A Notion database as a todo list" width="32%">
  <img src="docs/images/calendar.png" alt="Due dates in a calendar" width="32%">
  <img src="docs/images/page-content.png" alt="A Notion page in a markdown card" width="32%">
</p>

*The screenshots show an invented demo workspace.*

## Features

- **Two-way todo lists.** Check off, add, rename or reschedule an item in Home Assistant and the row changes in Notion; change it in Notion and the list follows.
- **Table sensor** per database with the columns you pick, ready for a markdown card or templates.
- **Calendar** of a date property, such as due dates.
- **Pages** as markdown, with their properties as sensors or as **editable** select, number, switch, date and text entities.
- **Change events** when rows are added, completed, reopened, removed or changed, including who was assigned.
- **Actions** to create rows and change any property from automations.
- **Filters** per database (status, person, checkbox, due within days, overdue), or reuse a Notion view. Add the same database twice to get one list per person.
- **Set up entirely in the UI.** With a personal access token you don't have to share pages with an integration inside Notion.
- **Repairs** tell you when a database or page can no longer be read; the entities come back by themselves when access returns.
- Nothing is ever deleted or archived in Notion from Home Assistant.

See [docs/features.md](docs/features.md) for the full list and its limits.

## Installation

Requires Home Assistant 2026.9 or newer.

### Marketplace (Home Assistant 2026.11 or newer)

1. *Settings → Marketplace →* **Add from link**, enter `jaclu010/ha-notion` and select **Add**.
2. Install **Notion Workspace**.

On 2026.9 and 2026.10, add the same repository in HACS as a custom repository of type *Integration* and restart.

### Manual

Copy `custom_components/notion_workspace` from the [latest release](https://github.com/jaclu010/ha-notion/releases/latest) into `config/custom_components/` and restart Home Assistant.

## Setup

1. Create a **personal access token** at [notion.so/developers/tokens](https://www.notion.so/developers/tokens). It acts as you, so everything you can open in Notion can be picked.
2. *Settings → Devices & services → Add integration →* **Notion Workspace**, and paste the token.
3. Pick the **databases** you want.
4. Pick **pages** (type a word and submit to search).
5. For each database, choose the columns, the todo list fields (done status, due date, description) and optionally a calendar and a filter.

<img src="docs/images/config-flow.png" alt="Picking databases during setup" width="480">

Add more later with **Add database** and **Add page** on the integration page. Internal integration secrets and OAuth work too: see [Signing in](docs/reference.md#signing-in).

## What you get

| For | Entity | Shows |
|---|---|---|
| Each database | `todo.household` | the rows as a todo list (state: open items) |
| | `sensor.household_table` | the rows and columns (state: row count; `markdown` attribute) |
| | `event.household_changes` | the last change in Notion |
| | `calendar.household_calendar` | rows on a date property (optional) |
| Each page | `sensor.house_manual_content` | the page as markdown |
| | `sensor.…` / `binary_sensor.…` | the properties you picked |
| | `select.…`, `number.…`, `switch.…`, `date.…`, `datetime.…`, `text.…` | the properties you marked editable |

<p>
  <img src="docs/images/table.png" alt="A database as a table" width="48%">
  <img src="docs/images/page-properties.png" alt="Editable page properties" width="48%">
</p>

## Examples

### Notify me when a task is assigned to me

```yaml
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
  - action: notify.notify
    data:
      message: "New task for you: {{ trigger.event.data.title }}"
```

<img src="docs/images/automation.png" alt="The automation in the editor" width="640">

### Create a task

```yaml
action: notion_workspace.create_item
data:
  entity_id: todo.household
  title: Replace the fan filter
  properties:
    Assignee: me
    Due: "{{ (now() + timedelta(days=7)).date() }}"
  icon: "🔧"
```

### A calendar of due dates on a dashboard

Turn on **Calendar** in the database's settings and pick the due date property, then:

```yaml
type: calendar
entities:
  - calendar.household_calendar
initial_view: listWeek
```

More in [docs/actions.md](docs/actions.md), [docs/events.md](docs/events.md) and [the dashboard examples](docs/reference.md#dashboard-examples).

## Troubleshooting

**A database or page is missing from the list, or a repair says it can't be read.**
With a personal access token you see what you can open in Notion. With an internal integration secret, share the page or database with the integration in Notion (*••• → Connections*). A repair also appears when it was moved to the trash; restore it and the entities come back on the next refresh.

**Changes take a while to show up.**
Databases are polled every 60 seconds by default (*Update interval* in the database settings). Notion allows about three requests per second per integration; the integration waits and retries when Notion says it is busy. Many databases with short intervals, or "Show page content" on large databases, use more of that budget.

**Something looks wrong.**
Turn on **Debug mode** under *Configure* on the integration page. It logs every Notion request, sync differences and writes (tokens are never logged). Turn it off again when done. *Download diagnostics* on the integration page gives a redacted summary for an issue report.

**Home Assistant asks me to sign in again.**
Personal access tokens expire. Create a new one and paste it in the re-authentication dialog.

## Documentation

- [Features](docs/features.md): what it does and doesn't do
- [Reference](docs/reference.md): sign-in, every setting, entities, filters, limits, the Notion API version
- [Actions](docs/actions.md) and [events](docs/events.md)
- [What 1.0 keeps stable](docs/stability.md)
- [Changelog](CHANGELOG.md)

Not affiliated with or endorsed by Notion Labs. MIT licensed.
