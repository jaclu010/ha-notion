# Reference

Everything the integration can be set up to do, and how it works. The [README](../README.md) has the short version. See also [actions](actions.md), [events](events.md) and [what stays stable](stability.md).

- [Signing in](#signing-in)
- [Setup flow](#setup-flow)
- [Database settings](#database-settings)
- [Filters](#filters)
- [Page settings](#page-settings)
- [Entities](#entities)
- [Calendar](#calendar)
- [Dashboard examples](#dashboard-examples)
- [How syncing works](#how-syncing-works)
- [Limits](#limits)
- [Problems and repairs](#problems-and-repairs)
- [Debug mode and diagnostics](#debug-mode-and-diagnostics)
- [Notion API version](#notion-api-version)
- [Development](#development)

## Signing in

### Personal access token (recommended)

Create a token at [notion.so/developers/tokens](https://www.notion.so/developers/tokens) (capability *Notion API*). The token acts as you, so every page and database you can open is listed in Home Assistant. Tokens expire (at most after one year); Home Assistant then asks for a new one.

On the Free plan only workspace owners can create tokens. On Business and Enterprise an admin may have to allow it.

### Internal integration secret

A secret from an internal integration (`notion.so/profile/integrations`) also works in the same field. Only pages and databases shared with that integration are listed: in Notion, open the page or database, then *•••* → *Connections* → your integration. Sharing a page also shares the pages and databases inside it.

### OAuth (public integration)

1. Create a **public** integration in Notion with the redirect URI `https://my.home-assistant.io/redirect/oauth`.
2. In Home Assistant: *Settings → Devices & services → ⋮ → Application credentials → Add*, choose Notion Workspace and paste the OAuth client id and secret.
3. Add the integration and pick *Sign in with Notion*. Notion asks which pages to share.

One workspace can be added once. When the token stops working, Home Assistant asks you to sign in again (reauthentication); a token for another workspace is refused.

## Setup flow

1. Pick the **databases** to add.
2. Pick **pages**. The list shows recently edited pages. Type a search term and submit to find more, including database rows. Picks are kept while you search.
3. Settings for each database, then each page (below).

Add more later with **Add database** / **Add page** on the integration page; change one with its ⋮ menu → *Reconfigure*; delete one with ⋮ → *Delete* (its device and entities go too). Deleting in Home Assistant never deletes anything in Notion.

## Database settings

| Setting | |
|---|---|
| Name | Name of the device (and so of the entities). |
| Notion view | Reuse the filter and sort order of a view, for example "My tasks". Empty: all rows. |
| Extra columns | Shown under each todo item and in the table sensor. |
| Show page content | Fetches each row's page content as markdown into the table sensor's rows (`content`), for dashboards. Not shown in the todo list. Fetched only for new or changed rows, for the first 50 visible rows, each cut to 6000 characters. |
| Todo list | Create a todo list (needs a status or checkbox property). |
| – Done property | Status or checkbox property that marks an item as done. |
| – Values that mean done | For a status: the options that count as done (default: the *Complete* group). |
| – Value when un-checking | For a status: the option set when an item is un-checked (default: first *To-do* option). |
| – Due date property | Optional date property. |
| – Description property | Optional text property, editable from Home Assistant. |
| – Assign new items to me | Optional people property set to you on items added in Home Assistant, so they show in views filtered on you. Also the source of `assignees` in events. |
| – Show done items for (days) | Done items edited longer ago are hidden. 0 hides them at once. |
| Calendar | A date property shown as a calendar entity. Empty: no calendar. |
| Filter | See [Filters](#filters). |
| Update interval | How often Notion is polled (15–3600 s, default 60). |

Without a view, rows are sorted by due date (rows without a date last) when the todo list has a due date, else by creation time.

The same database can be added more than once with another filter or view, for example one todo list per person. Each gets its own device and entities. Adding it twice with the same view and filter is refused.

## Filters

The **Filter** section of a database limits the rows to those that match all of:

- **Status or select is** one of the picked options (options of one property are OR-ed),
- **People contains** one of the picked people (`me` is the user the token belongs to),
- **Checkbox is** checked or not checked,
- a **date property** within the next N days (0 = today only), overdue (before today), or without a date.

Options are stored by id, so renaming an option in Notion keeps the filter working. If every picked option is deleted in Notion, the list is empty (not unfiltered).

The filter is sent to Notion with the query, together with the done logic (or the view's filter). Date conditions ask Notion for one day more on each side, and Home Assistant then keeps the rows whose date falls on the right local day: Notion compares dates with a time in UTC or the date's own time zone, Home Assistant in its own. When a view's filter is nested too deeply to combine (Notion allows two levels), the view's filter is sent and this filter is applied in Home Assistant instead (diagnostics show `filter_mode: client`).

## Page settings

| Setting | |
|---|---|
| Name | Name of the device. |
| Show content as markdown | Adds the content sensor. |
| Properties as entities | Each becomes a sensor (checkboxes become binary sensors). Page metadata (created, last edited, created by, last edited by) can be picked too. |
| Editable properties | These become entities you can change instead of read-only sensors: select (select and status), number (percent numbers as 0–100 %), switch (checkbox), date (dates without a time), date and time (with a time) and text (title, text, url, email, phone). Multi-select and people can be changed with the `set_property` action. |
| Update interval | How often the page is checked (30 s to 1 day, default 120 s). |

Setting a date replaces a date range with a single date. Texts longer than 255 characters show as unknown, with the whole text in `full_text`.

Database rows don't get entities per row (a database can have hundreds); add a row as a page, or use the [actions](actions.md).

## Entities

| Entity | State | Attributes |
|---|---|---|
| `todo.<database>` | number of open items | items with summary, status, due date and description (+ extra columns) |
| `sensor.<database>_table` | number of rows | `title`, `icon_emoji`, `columns`, `rows` (per row: `id`, `url`, `title`, `cells`, `values`; `due` and `done` with a todo list; `content` with *Show page content*), `markdown` (a table) |
| `event.<database>_changes` | time of the last change | `event_type` and the change (see [events](events.md)) |
| `calendar.<database>_calendar` | on during an event | the current or next event (with *Calendar* set) |
| `sensor.<page>_content` | last edited time | `markdown`, `title`, `icon_emoji`, `url`, `truncated` |
| `sensor.<page>_<property>` | property value | `notion_type`, plus lists, user ids, end dates, `full_text` for long text |
| `binary_sensor.<page>_<property>` | checkbox | |
| `select` / `number` / `switch` / `date` / `datetime` / `text` `.<page>_<property>` | property value | editable page properties |

Large attributes (`markdown`, `rows`, `columns`) are not stored in the recorder. Entities of a database or page that Notion no longer lets the integration read are unavailable (see [Problems and repairs](#problems-and-repairs)).

## Calendar

Pick a date property under **Calendar** in a database's settings to get `calendar.<database>_calendar`:

<img src="images/calendar-dark.png" alt="The calendar card in the dark theme" width="420">

- one event per row with a date: all-day for dates, timed for dates with a time (1 hour when there is no end); date ranges use their end (Notion's end day is included, so an all-day range from 24 to 26 December ends on the 27th in Home Assistant terms),
- summary is the title, description the description property and extra columns as plain text, uid the row's page id,
- the database's filter and view apply; done items are shown too,
- read-only: events can't be created or changed from the calendar.

When a calendar card asks for a period, Notion is queried for rows dated in that period (at most 500 rows, kept for a minute), so the calendar is not limited to the rows of the todo list. Rows with a range that starts more than 31 days before the period are not found. The entity's state (current or next event) uses the todo list's rows. If the date property is deleted in Notion the calendar is empty.

## Dashboard examples

```yaml
type: todo-list
entity: todo.household
```

```yaml
type: calendar
entities:
  - calendar.household_calendar
initial_view: dayGridMonth
```

The database as a table:

```yaml
type: markdown
content: "{{ state_attr('sensor.household_table', 'markdown') }}"
```

A page:

```yaml
type: markdown
title: "{{ state_attr('sensor.house_manual_content', 'title') }}"
content: "{{ state_attr('sensor.house_manual_content', 'markdown') }}"
```

Rows you can tap to read (needs *Show page content*):

```yaml
type: markdown
content: |
  {% for row in state_attr('sensor.household_table', 'rows') %}
  <details><summary>{{ row.title }}</summary>

  {{ row.content or '*No content*' }}

  </details>
  {% endfor %}
```

The next three open items:

```yaml
type: markdown
content: >
  {% for row in state_attr('sensor.household_table', 'rows')
       | rejectattr('done') | selectattr('due') | sort(attribute='due') %}
  {%- if loop.index <= 3 %}
  - **{{ row.title }}** ({{ row.due }})
  {%- endif %}
  {% endfor %}
```

## How syncing works

- Databases are polled (default every 60 s). Only the selected properties are downloaded.
- Writes from Home Assistant show up right away (the response is used), also in other lists of the same database whose filter the row matches. Changes made in Notion show up on the next poll.
- With *Show page content*, a row's content is downloaded only when the row changed, was edited just before the last download (Notion rounds edit times to the minute), or its file links are about to expire.
- Pages are checked every 2 minutes with a cheap request. The content is only downloaded when the page changed, or when links to files hosted by Notion (valid for one hour) are about to expire.
- Requests are throttled to Notion's limit of about 3 per second. Rate-limited (`429`) answers are retried after Notion's `Retry-After`; reads are also retried after server errors and timeouts. Creating a row is not retried after a server error or timeout, so it is never created twice.

## Limits

- A database query returns at most 500 rows (the first 500 in the sort order); the calendar queries at most 500 rows per period.
- Page content is fetched for the first 50 visible rows of a database, each cut to 6000 characters.
- The database picker lists up to 300 databases, the page picker 100 pages per search, and people filters list up to 500 users.
- Notion's markdown conversion decides what page content looks like; blocks it can't export (for example some embeds) are left out.

## Problems and repairs

| What you see | Why | What to do |
|---|---|---|
| A repair *Notion database/page … can't be read*, its entities unavailable | It was deleted or moved to the trash, is no longer shared with the integration, or (for a database) its view was removed | Restore it, or share it again (*•••* → *Connections*), or delete it in Home Assistant. The repair goes away by itself once it can be read again. |
| *Sign in to Notion again* | The token expired or was revoked | Paste a new token for the same workspace (or sign in with Notion again). |
| A database or page is not in the picker | With an internal integration secret, only what is shared with it is listed | Share it with the integration, or use a personal access token. |
| Entities unavailable for a while, no repair | Notion was unreachable or answered with an error | They come back by themselves; debug mode shows the errors. |
| Changes from Notion show up late | Polling | Lower the update interval (at least 15 s for databases); mind the rate limit with many databases. |

## Debug mode and diagnostics

Debug mode (*Settings → Devices & services → Notion Workspace → Configure*) is off by default. When on, every Notion API call, sync differences and writes are logged, and diagnostics include the last 50 API calls (method, path, status, duration; no tokens or bodies). Diagnostics (*⋮ → Download diagnostics*) never contain the token, and the token owner's name, email and workspace name are redacted.

## Notion API version

The integration sends `Notion-Version: 2026-03-11`, and reads page content as **Notion-flavored Markdown** (`markdown_version=v2`).

Notion's newest version (as of 1.0) is `2026-12-01`. On it, markdown endpoints default to v2 and refuse the older enhanced markdown (v1), and Notion plans to retire v1 on every API version. So 1.0 already asks for v2 on `2026-03-11`: nothing about page content changes when the header moves. The converter follows Notion's Notion-flavored Markdown specification and is tested construct by construct (`tests/pure/test_markdown.py`).

The header itself stays on `2026-03-11` for 1.0, because the other changes in `2026-12-01` could not be checked against a live workspace before the release. The integration is already prepared for them:

| Change in `2026-12-01` | Status in 1.0 |
|---|---|
| Markdown endpoints default to v2 and refuse v1 | Done: v2 is requested explicitly. |
| A person's `name` can be `null` | Done: the person's email is shown instead (names are redacted in diagnostics, emails too). |
| More than one person or file in a property limited to one is refused | Done: reported as a clear error naming the property. |
| Search and data source queries return only the title unless `filter_properties` is passed | Queries always pass `filter_properties` with the properties the integration uses. Search is only used for titles and icons in the pickers. Check below. |
| Status `equals` matches option names only | Filters are built with option names. Check below. |
| `pages.updateMarkdown` and `insert_content` changes | Not used. |

Checklist for switching the header to `2026-12-01`:

1. Change `NOTION_VERSION` in `const.py` and the header test in `tests/pure/test_api.py`.
2. Against a test workspace, check each endpoint below with the new header: the setup flow's database and page pickers, a database with and without extra columns, a status filter, a people filter with "me", a page with properties, and page content.
3. Check that search results still carry titles and icons for the pickers, and that a row found by searching (as a page) still loads all its properties.
4. Run the tests, then note the change in the changelog. Entity ids, settings and events are not affected.

Endpoints used: `users/me`, `users`, `search`, `data_sources/{id}`, `data_sources/{id}/query`, `views`, `views/{id}`, `pages` (create), `pages/{id}` (read, update properties), `pages/{id}/markdown` (read, v2), `blocks/{id}/children` (append, for long content of new rows). Never: deleting, archiving or moving pages, blocks or databases.

`create_item` turns its markdown into Notion blocks itself instead of using Notion's `markdown` parameter for new pages. That parameter (v2 or not) interprets Notion's own tags in the text: an automation writing `<callout>` or a mention-like tag from template data would get a callout or a mention instead of the text it wrote. Building blocks keeps what is written literal, does not depend on the markdown version, and is tested.

## Development

```bash
uv venv .venv --python 3.14
uv pip install --python .venv/bin/python pytest-homeassistant-custom-component
# Pin the plugin's transitive dependencies to the ones Home Assistant itself uses:
uv pip install --python .venv/bin/python pytest-homeassistant-custom-component \
  -c "$(.venv/bin/python -c 'import homeassistant, os; print(os.path.dirname(homeassistant.__file__))')/package_constraints.txt"
.venv/bin/python -m pytest
```

`tests/pure` runs without Home Assistant (mapping, filters, markdown, API client); `tests/ha` runs the integration in a test Home Assistant. All fixtures are invented. [`docs/demo/`](demo/) has the mock Notion server and script used for the screenshots.
