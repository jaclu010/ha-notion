# Features

Notion Workspace connects Notion databases and pages to Home Assistant, reading and writing through Notion's public API. This page lists what it does, what it doesn't, and how it compares with the alternatives.

## Databases

| | |
|---|---|
| Todo list | Rows as todo items. Checking an item sets the done status (status or checkbox) in Notion; renaming, changing the due date and the description are written back too. New items can be assigned to you. Done items stay visible for a number of days you choose. |
| Table sensor | The rows with the columns you pick, as attributes and as a ready GFM table for the markdown card. Optionally each row's page content as markdown. |
| Calendar | Rows on a date property, all-day or timed, with the extra columns as the event description. Read-only. |
| Change events | An event entity and a bus event when a row is added, removed, completed, reopened or changed, with the changed fields and added or removed assignees. |
| Filters | Status or select is, person contains (including "me"), checkbox is, date within the next days, overdue or empty. Or reuse a Notion view's filter and sort order. The same database can be added several times with different filters. |

<img src="images/todo-list-dark.png" alt="Todo list in the dark theme" width="45%"> <img src="images/event-entity.png" alt="The change event entity" width="45%">

## Pages

| | |
|---|---|
| Content | The page as markdown for the markdown card: headings, lists, to-dos, tables, quotes, callouts, toggles, columns, code, equations, mentions, dates, links, images and files. Read as Notion-flavored Markdown (Notion's current format). Only changed pages are downloaded again. |
| Properties | Read-only sensors and binary sensors for any property (people, dates, numbers, select, status, formulas, rollups …). |
| Editable properties | Select and status → `select`, number → `number`, checkbox → `switch`, date → `date` or `datetime`, text, url, email and phone → `text`. |

## Actions

- `notion_workspace.create_item`: a new row with properties, simple markdown content and an icon; returns its id and link.
- `notion_workspace.set_property`: change one or more properties of any row or page the token can open, in one request. People by name, id or `me`; new select options only when allowed.
- The standard todo actions (`todo.add_item`, `todo.update_item`, `todo.get_items`).

## Setup and maintenance

- Everything in the UI: sign-in, databases, pages and their settings. Each database and page is its own entry that can be changed or removed without touching the others.
- Sign in with a personal access token, an internal integration secret, or OAuth. Re-authentication when the token expires.
- Repairs when a database or page was moved to the trash or is no longer shared; entities become unavailable and return by themselves.
- Debug mode (off by default) and redacted diagnostics.
- English and Swedish.

## What it does not do

- **Delete or archive** anything in Notion. Removing a todo item in Home Assistant is not supported on purpose.
- **Real-time updates.** Notion's webhooks need a public URL, so the integration polls (every 60 seconds by default, 15 at the least). Writes from Home Assistant show up at once.
- **Edit page content.** Content is read-only; new rows can get initial content.
- **Keep colours.** Text and block colours in page content are not shown. HTML typed as text in a Notion page stays text.
- **Edit relations, rollups, formulas, files or multi-select/people from page entities.** Multi-select and people can still be set with `set_property`.
- **More than 500 rows per database list** (the first 500 after filter and sort); page content only for the first 50 rows, each cut to 6000 characters.
- **Comments, users and workspace settings.**

## Compared with other options

- **Home Assistant core** has no Notion.so integration. The core integration called *Notion* is for the Notion home-monitoring sensor kit, an unrelated product.
- **REST sensors and `rest_command`** can call the Notion API directly, but each database needs hand-written JSON for queries and updates, there is no todo list or calendar, and paging, rate limits and retries are up to you.
- **Automation platforms** (IFTTT, Zapier, Make, n8n) can move data between Notion and Home Assistant, but run outside Home Assistant and don't give you entities.

## Requirements

- Home Assistant 2026.9 or newer.
- A Notion account. Personal access tokens may need a workspace owner or admin to allow them.
