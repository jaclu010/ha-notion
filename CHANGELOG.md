# Changelog

## 1.0.0 – 2027-01-02

First stable version. [What 1.0 keeps stable](docs/stability.md): action fields, event data, entity ids and stored settings stay compatible within 1.x. No names changed for 1.0, so there is nothing to migrate.

- **Repairs** when a database or page can't be read any more (moved to the trash, no longer shared, or restricted). Its entities become unavailable, and the repair goes away by itself when access returns. An expired token still asks you to sign in again.
- Removing a database or page from the integration now also removes its device and entities. Leftover entities and devices from earlier settings are cleaned up at startup.
- **Safer writes.** Creating a row is no longer retried after a server error or a timeout, which could add the same row twice. It is still retried when Notion asks to slow down.
- A due date or calendar property that is deleted in Notion no longer makes the whole list fail. The list loses its sort, and the calendar is empty.
- Date filters (*within the next days*, *overdue*) and the calendar no longer miss rows near midnight or in time zones west of UTC.
- Only property types with an editable entity can be marked editable on a page. Multi-select and people stay read-only sensors (use *Set property* to change them).
- Calendar event descriptions are plain text instead of markdown.
- The note on truncated long text is "…" instead of a Swedish sentence.
- Long text with emoji is split correctly when written to Notion.
- HTML in page content keeps only harmless attributes and links.
- Checking an item just before a refresh no longer makes it flip back for a moment.
- Diagnostics also hide workspace and people names.
- New README with screenshots, and new docs: [features](docs/features.md), [reference](docs/reference.md), [actions](docs/actions.md), [events](docs/events.md).
- Page content is read as **Notion-flavored Markdown**, Notion's current format (the older one is being retired). Toggles, callouts, columns, tabs, tables, to-dos, mentions, dates, equations, media and sub-pages are converted for the markdown card as before. Differences: HTML typed as text in a Notion page stays text, a toggle heading without content is a plain heading, group mentions, link previews and inline equations are now shown, and a file without a name is labelled "file".
- Ready for Notion's next API version: a person without a name is shown by email, and writing several people or files to a property that takes one gives a clear error. Home Assistant still uses API version 2026-03-11 (see [reference](docs/reference.md#notion-api-version)).

## 0.3.1 – 2026-12-29

- The *Set property* action's description no longer contains `{start, end}`, which Home Assistant reads as a translation placeholder (the hassfest check failed on 0.3.0).
- Tests: two change-event tests used a fixed date and failed from the day after they were written, because done rows leave the list after *completed days*. A new test checks that every translation placeholder is a plain name.

## 0.3.0 – 2026-12-26

- New action **Set property** (`notion_workspace.set_property`): change one or several fields of a database row or a page from automations, in one request. Works for text, number, select, multi-select, status, date, checkbox, url, email, phone and people (by name, user id or `me`). Unknown select options are refused unless `create_options` is on; status options are never created.
- New action **Create item** (`notion_workspace.create_item`): add a row with fields, page content (simple markdown) and an emoji icon. Returns the new row's id and link.
- Pages can have **editable properties**: select, number, switch, date, date and time, and text entities instead of read-only sensors.
- Each database gets an **event entity** for changes in Notion: item added, removed, completed, reopened or changed (with which fields, and who was assigned). The same changes are fired as the `notion_workspace_item_event` event. Nothing fires on the first refresh after a restart; more than 20 changes at once fire one `bulk_change`.
- **Filters** per database, built in the settings: status or select is, people contains (including "me"), checkbox is, and a date within the next days, overdue or empty. The same database can now be added several times with different filters, for example one list per person.
- **Calendar** per database (optional): rows on a date property as a read-only calendar.
- Upgrading changes how database entries are identified internally; entity ids and names stay the same.
- Tests: the CI installs test dependencies within Home Assistant's own version pins (a new release of a Bluetooth library broke every test from December 2026).

## 0.2.3

- Debug mode is now **off by default**. Existing setups are switched off once on upgrade (it was stored as on when they were created); turn it on again under *Configure* if you want the extra logging.

## 0.2.2

- "Show page content" no longer adds the content to the todo items' descriptions. The todo list shows only the description and extra columns, as before 0.2.0. The content stays in the table sensor's rows (`content`) for dashboards.

## 0.2.1

- Databases without a Notion view are sorted by due date ascending when the todo list has a due date property, with rows without a date last. Before this they were sorted by creation time. With "Show page content" this means the first 50 rows, the ones that get content, are the next ones due.
- The table sensor's rows also carry `due` (ISO date) and `done` (true/false) when the todo list is enabled, so templates can pick the next open items.

## 0.2.0

- New database option **Show page content**: each visible row's page content is fetched as markdown and shown under its todo item (after a horizontal rule) and as `content` in the table sensor's rows.
  - It is fetched only for new or changed rows, when Notion file links are about to expire, or when a row was edited just before the last fetch.
  - The first 50 visible rows are covered, each cut to 6000 characters.
- The content is read-only. When a description edited in Home Assistant is written back, the content is stripped, so only the description property changes.
- A row whose content can't be read keeps its last content instead of failing the update.
- The option is on by default for new databases. Existing databases get it when their settings are saved again.
- README example: rows you tap to read, using `<details>` in a markdown card.
- GitHub releases are now created automatically for every version tag.

## 0.1.1

- Ready for the Home Assistant Marketplace: brand icons, manifest categories, and CI with the HACS and hassfest checks.

## 0.1.0

- First version: Notion databases as todo lists and table sensors, pages as markdown content and property sensors.
- Sign-in with an internal integration token or OAuth.
- Debug logging is on by default.
