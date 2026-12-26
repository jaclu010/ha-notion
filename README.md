# Notion Workspace for Home Assistant

Show Notion in Home Assistant:

- **Databases** as **todo lists with two-way sync** (check an item in HA and the status changes in Notion, and the other way around) and as a **table sensor** with the columns you pick.
- **Pages** as **markdown** (for the Markdown card) and their **properties as sensors** (created by, dates, status, numbers, checkboxes …).
- Everything is picked **in the Home Assistant UI**. With a personal access token you never have to share pages with an integration inside Notion.

> For troubleshooting, turn on **debug mode** under *Settings → Devices & services → Notion Workspace → Configure*. It logs every Notion API call, sync differences and writes.

## Installation

Requires Home Assistant 2026.9 or newer.

### Marketplace (Home Assistant 2026.11 or newer)

1. *Settings → Marketplace →* **Add from link**, enter `jaclu010/ha-notion` and select **Add**. The first time, Home Assistant asks you to connect GitHub.
2. Install **Notion Workspace**. A first install loads without a restart.
3. *Settings → Devices & services → Add integration → Notion Workspace*.

Installed earlier through HACS? The Marketplace takes the install over when you upgrade to 2026.11, so there is nothing to do.

### HACS (Home Assistant 2026.9 and 2026.10)

1. HACS → ⋮ → *Custom repositories* → add `https://github.com/jaclu010/ha-notion` as type *Integration*.
2. Install **Notion Workspace** and restart Home Assistant.
3. *Settings → Devices & services → Add integration → Notion Workspace*.

## Signing in

### Personal access token (recommended)

Create a token at [notion.so/developers/tokens](https://www.notion.so/developers/tokens) (capability *Notion API*). The token acts as you, so every page and database you can open is listed in Home Assistant. Tokens expire (at most after one year). Home Assistant then asks for a new one.

On the Free plan only workspace owners can create tokens. On Business/Enterprise an admin may have to allow it.

### Internal integration secret

A secret from an internal integration (`notion.so/profile/integrations`) also works in the same field. Only pages and databases shared with that integration (*••• → Connections*) are listed.

### OAuth (public integration)

1. Create a **public** integration in Notion with the redirect URI `https://my.home-assistant.io/redirect/oauth`.
2. In Home Assistant: *Settings → Devices & services → ⋮ → Application credentials → Add*, choose Notion Workspace and paste the OAuth client id and secret.
3. Add the integration and pick *Sign in with Notion*. Notion asks which pages to share.

## Setup flow

1. Pick the **databases** to add.
2. Pick **pages**. The list shows recently edited pages. Type a search term and submit to find more, including database rows.
3. Settings per database:
   - **Notion view**: reuse the filter and sort order of a view, for example "My tasks".
   - **Extra columns**: shown under each todo item and in the table sensor.
   - **Show page content**: fetches each row's page content as markdown into the table sensor's rows (`content`), for dashboards, for example a popup per row. It is not shown in the todo list. It is fetched only for new or changed rows, for the first 50 visible rows, each cut to 6000 characters.
   - **Todo list**: done property (status or checkbox), which status values mean *done*, the value used when un-checking, due date, description, "assign new items to me", and for how many days done items stay visible.
   - **Calendar**: a date property shown as a calendar entity (off by default). See [Calendar](#calendar).
   - **Filter**: only rows that match (see [Filters](#filters)).
4. Settings per page: show content as markdown, which properties become entities, and which of them are **editable** (see [Editing fields](#editing-fields)).

Add or change databases and pages later with **Add database** / **Add page** and the ⋮ menu on each entry on the integration page.

Deleting items is not supported from Home Assistant on purpose. Items are only created, edited and checked off (also with the actions below).

## Entities

| Entity | State | Attributes |
|---|---|---|
| `todo.<database>` | number of open items | items with summary, status, due date and description (+ extra columns) |
| `sensor.<database>_table` | number of rows | `columns`, `rows` (per row: `id`, `url`, `title`, `cells`, `values`; `due` and `done` with the todo list; `content` with "Show page content"), `markdown` (GFM table) |
| `sensor.<page>_content` | last edited time | `markdown`, `title`, `url`, `truncated` |
| `sensor.<page>_<property>` | property value | `notion_type`, plus lists, user ids, end dates, `full_text` for long text |
| `binary_sensor.<page>_<property>` | checkbox | |
| `event.<database>_changes` | time of the last change | `event_type` and the change (see [Events](#events)) |
| `calendar.<database>_calendar` | on during an event | the current or next event (with **Calendar** set) |
| `select` / `number` / `switch` / `date` / `datetime` / `text` `.<page>_<property>` | property value | editable page properties (see [Editing fields](#editing-fields)) |

Large attributes (`markdown`, `rows`) are not stored in the recorder.

## Dashboard examples

Todo list:

```yaml
type: todo-list
entity: todo.hemmafix
```

Database as a table:

```yaml
type: markdown
content: "{{ state_attr('sensor.hemmafix_table', 'markdown') }}"
```

Page content:

```yaml
type: markdown
title: "{{ state_attr('sensor.husets_manual_content', 'title') }}"
content: "{{ state_attr('sensor.husets_manual_content', 'markdown') }}"
```

Custom rendering of rows:

```yaml
type: markdown
content: >
  {% for row in state_attr('sensor.hemmafix_table', 'rows') %}
  - [{{ row.title }}]({{ row.url }}) – {{ row.cells.get('Status', '') }}
  {% endfor %}
```

Rows you can tap to read (needs "Show page content"). Each title opens its page content:

```yaml
type: markdown
content: |
  {% for row in state_attr('sensor.hemmafix_table', 'rows') %}
  <details><summary>{{ row.title }}</summary>

  {{ row.content or '*No content*' }}

  </details>
  {% endfor %}
```

## Editing fields

### The `notion_workspace.set_property` action

Changes one or more properties of a database row or a page, in one request.

- **Which row**: `item` is the row's Notion page id (with or without dashes), the todo item's uid (the same id) or a Notion link. The row must belong to a database you added, or be a page you added; anything else is refused. Rows that the todo list doesn't show right now (filtered out, done long ago) are found too.
- `entity_id` (optional): the todo list the row belongs to, or any entity of a page. For a page, `item` is not needed.
- `property` + `value`, and/or `properties` (name → value) for several at once. Properties are given by name or id.

| Type | Value |
|---|---|
| title, text, url, email, phone | a string (empty clears url/email/phone) |
| number | a number (`12.5` or `"12,5"`); empty clears |
| checkbox | `true`/`false` (also `on`/`off`, `yes`/`no`) |
| select, status | the option name (case does not matter) |
| multi-select | a list or a comma separated string |
| date | `2026-12-24`, `2026-12-24T18:00` (taken in Home Assistant's time zone), `{start: …, end: …}`, or empty/`null` to clear |
| people | a list of names (as shown in Notion), user ids or `me` (the user the token belongs to) |

Formula, rollup, relation, files, created/edited time and by, unique id and button properties can't be changed; the action says so.

**Select options**: an option name that does not exist is refused, with the list of options, so a typo does not add a new option. With `create_options: true`, select and multi-select values that are not options yet are sent anyway and Notion adds them. Status options are never created (Notion does not allow it).

A description copied from a todo item includes the generated column line; it is stripped, as when editing the todo item.

```yaml
action: notion_workspace.set_property
data:
  item: "{{ trigger.event.data.id }}"
  properties:
    Status: Pågår
    Förfaller: "{{ (now() + timedelta(days=7)).date() }}"
    Ansvarig: me
```

```yaml
action: notion_workspace.set_property
data:
  entity_id: todo.hemmafix
  item: 44444444-4444-4444-8444-444444444441
  property: Taggar
  value: [El, VVS]
```

### Editable page properties

In a page's settings, pick **Editable properties**. Each one becomes an entity you can change, instead of a read-only sensor: select (select and status), number (percent numbers as 0–100 %), switch (checkbox), date (date properties without a time), date and time (with a time), and text (text, url, email, phone; texts over 255 characters show as unknown with the whole text in `full_text`). Writes go to Notion right away. Setting a date replaces a date range with a single date.

Database rows don't get entities per row (a database can have hundreds); use the action for them.

## Creating rows

The `notion_workspace.create_item` action creates a row with fields set. Target the database with `entity_id` (its todo list or another entity of it) or `database` (its name or id in the integration, or the data source id).

- `title` (required), `properties` (as for `set_property`), `content` (page content as simple markdown: headings `#`–`###`, `-` and `1.` lists, `- [ ]` to-dos, `>` quotes, `---`, paragraphs; inline formatting is kept as text), `icon` (an emoji), `create_options`.
- With `response_variable` it returns `id` and `url` of the new row.

```yaml
action: notion_workspace.create_item
data:
  entity_id: todo.hemmafix
  title: Byt filter i fläkten
  icon: 🔧
  properties:
    Ansvarig: me
    Förfaller: "2026-12-28"
    Taggar: VVS
  content: |
    ## Steg
    - Stäng av fläkten
    - Byt filtret
response_variable: created
```

## Events

Each database gets an event entity (`event.<database>_changes`), and the same changes are fired on the event bus as `notion_workspace_item_event`, so YAML automations can filter on them.

| `event_type` / `type` | When |
|---|---|
| `item_added` | a row appeared in the list (new in Notion, or it now matches the view/filter) |
| `item_removed` | a row left the list (deleted or archived in Notion, no longer matching the view/filter, or a done item older than "show done items for") |
| `item_completed` / `item_reopened` | the row was checked off or un-checked (needs the todo list) |
| `item_changed` | other properties changed |
| `bulk_change` | more than 20 changes in one refresh (e.g. after a bulk edit): one event with `count` and `counts` per type instead |

Data: `id`, `title`, `url`, `changed_properties` (names), `assignees` (names), `added_assignees`, `removed_assignees`, `due`, `completed`; the bus event also has `config_entry_id`, `subentry_id` and `subentry_title`. Assignees are read from the todo list's "assign new items to me" property.

- Changes are found by comparing two refreshes, so they come with the poll interval. Nothing fires on the first refresh after setup or a reload: that is the baseline.
- A row is only compared when its last edited time changed, so formulas and rollups that change on their own don't fire.
- Changes made from Home Assistant fire too (on the next refresh): the integration can't tell who made a change.

```yaml
triggers:
  - trigger: event
    event_type: notion_workspace_item_event
    event_data:
      type: item_changed
      subentry_title: Hemmafix
conditions:
  - condition: template
    value_template: "{{ 'Testa Testsson' in trigger.event.data.added_assignees }}"
actions:
  - action: notify.notify
    data:
      message: "Ny uppgift till dig: {{ trigger.event.data.title }}"
```

```yaml
triggers:
  - trigger: state
    entity_id: event.hemmafix_changes
conditions:
  - condition: state
    entity_id: event.hemmafix_changes
    attribute: event_type
    state: item_completed
actions:
  - action: notify.notify
    data:
      message: "Klart: {{ state_attr('event.hemmafix_changes', 'title') }}"
```

## Filters

In a database's settings, the **Filter** section limits the rows to those that match all of:

- **Status or select is** one of the picked options (options of one property are OR-ed),
- **People contains** one of the picked people (`me` is the user the token belongs to),
- **Checkbox is** checked or not checked,
- a **date property** within the next N days, overdue (before today), or without a date.

The filter is sent to Notion with the query, together with the done logic (or the view's filter) and the sort order. When a view's own filter is nested too deeply to combine (Notion allows two levels), the view's filter is sent and this filter is applied in Home Assistant instead.

**The same database more than once**: add it again with **Add database** and another filter or view, for example one todo list per person. Each gets its own device and entities. Adding it twice with the same view and filter is refused.

## Calendar

Pick a date property under **Calendar** in a database's settings to get `calendar.<database>_calendar`:

- one event per row with a date; all-day for dates, timed for dates with a time (1 hour when there is no end time); date ranges use their end (Notion's end day is included, so an all-day range 24–26 December ends on the 27th in Home Assistant terms),
- summary is the title, description the description property and extra columns (not the page content), uid the row's page id,
- the database filter and view apply; done items are shown too,
- read-only: events can't be created or changed from the calendar.

When the calendar view asks for a period, Notion is queried for rows dated in that period (sorted by date, at most 500 rows per period, kept for a minute), so the calendar is not limited to the rows of the todo list. Rows with a range that starts more than 31 days before the period are not found. The entity's state (current or next event) uses the todo list's rows.

## How syncing works

- Databases are polled (default every 60 s). Only the selected properties are downloaded.
- Without a Notion view, rows are sorted by due date (rows without a date last) when the todo list has a due date property, else by creation time.
- Writes from Home Assistant show up right away. Changes made in Notion show up on the next poll.
- With "Show page content", a row's content is downloaded only when the row changed (or its file links are about to expire), not on every poll.
- Pages are checked every 2 minutes with a cheap request. The content is only downloaded when the page changed, or when links to files hosted by Notion (valid for one hour) are about to expire.
- Requests are throttled to Notion's limit of about 3 per second, and `429` responses are retried.
- A database query returns at most 500 rows; page content is fetched for the first 50.

## Development

```bash
uv venv .venv --python 3.14
uv pip install --python .venv/bin/python pytest-homeassistant-custom-component
# Pin the plugin's transitive dependencies to the ones Home Assistant itself uses:
uv pip install --python .venv/bin/python pytest-homeassistant-custom-component \
  -c "$(.venv/bin/python -c 'import homeassistant, os; print(os.path.dirname(homeassistant.__file__))')/package_constraints.txt"
.venv/bin/python -m pytest
```
