# Review before 1.0

Before 1.0 the whole integration was reviewed twice. The first pass was a file-by-file read for correctness and Home Assistant quality rules. The second was adversarial: deleted properties, trash, lost sharing, time zones, retries, concurrent edits, hostile content and odd Unicode. Each confirmed bug below was fixed and has a regression test (`tests/ha/test_v100.py` and the pure tests under `tests/`).

## Confirmed and fixed

| # | Finding | Effect | Fix |
|---|---|---|---|
| 1 | Creating a row was retried after a 5xx response or a timeout. | Notion may already have created the page, so a retry could add the same row twice. | Creating pages and appending blocks are retried only on 429 (rate limited), never after a connection error or 5xx. Reads are still retried. |
| 2 | A due date or calendar property deleted in Notion stayed in the sort, the `filter_properties` and the calendar query. | Every refresh failed with a validation error, and the whole list became unavailable. | The sort, the property list and the calendar check the current schema. A missing date property means no sort or an empty calendar. |
| 3 | Date filters compared dates without any margin. Notion may compare a timed value by its UTC date. | Near midnight, and west of UTC, rows due today or tomorrow could be left out. The calendar could miss the last day of a period. | The server-side date conditions are widened by a day, and the exact check runs locally in Home Assistant's time zone. The calendar window queries one day more. |
| 4 | Multi-select and people properties could be marked editable on a page, but no entity exists for them. | The property vanished: neither a sensor nor an editable entity was created. | Only types with an editable entity can be picked. Older settings that list other types keep a read-only sensor. |
| 5 | Long text was split into 2000-character chunks counted in Python characters. Notion counts UTF-16 units. | Text with many emoji or other astral characters was rejected. | Chunks are counted in UTF-16 units. |
| 6 | HTML allowed in page markdown (for example `<details>`) kept all its attributes. | A page could put `on…` handlers or `javascript:` links into a markdown card. | Allowed tags keep only harmless attributes. Links and images must be http(s), mailto or `#`. |
| 7 | A write from Home Assistant and a refresh in the same minute compared equal timestamps, and the older copy won. | A just-checked item could flip back until the next refresh. | On a tie the written copy wins. |
| 8 | A database or page moved to the trash, or no longer shared, gave only a log line. A 403 `restricted_resource` was treated as a generic error. | Entities went stale with no hint of the cause. | A repair is raised (en and sv) and the entities become unavailable. The repair is cleared when access returns, and removed with the entry. Authentication errors still start re-authentication. |
| 9 | Entities and devices of removed settings or options were left behind. | Orphaned "unavailable" entities, and devices with no entities. | Setup removes entities the current settings don't create, and devices of subentries that no longer exist. Removing a subentry removes its device, entities and repair. |
| 10 | Query results were assumed to be pages. | A data source returning other objects would have crashed the refresh. | Only `page` objects with an id are used. |
| 11 | The note for truncated long text was hard-coded in Swedish. | Swedish text for every user. | A neutral "…". |
| 12 | Diagnostics redacted tokens and ids, but not workspace and people names. | Names could end up in a shared issue report. | Names, avatar URLs and the workspace name are redacted too. |

## Notion-flavored Markdown and API 2026-12-01

Notion's API version `2026-12-01` makes Notion-flavored Markdown (markdown v2) the only page markdown, and Notion plans to retire the older enhanced markdown (v1) on every version. 1.0 reads page content as v2 already (`markdown_version=v2` on `2026-03-11`), with a converter rewritten for it:

- Container blocks (callouts, quotes, toggles, toggle headings, list items, to-dos, columns, tabs, synced blocks, meeting notes) with a title and unindented children; styled tables; media, page, database and folder tags; `<mention>`, `<date>`, `<link-preview>` and colour spans; `$…$` and `$$` equations, and `<equation>`; escaped tags, which stay text; code spans and fences, which are never rewritten.
- Each construct has a test built from Notion's specification, plus a whole-page test and a regression test: tags are paired in one pass and very deep nesting degrades to text, so a malformed page can't stall Home Assistant (the first version of the new converter took seconds on 3000 unclosed tags).
- Readiness for `2026-12-01`: a person without a name is shown by email, and writing several people or files to a property limited to one gives a clear error. The header stays on `2026-03-11` until the remaining changes are checked against a live workspace; the [reference](reference.md#notion-api-version) has the checklist.

Visible differences from 0.3.x:

- Raw HTML written as text in a Notion page (for example `<details>`) is shown as text. Notion-flavored Markdown escapes it, so it can no longer be rendered.
- A toggle heading without children is shown as a plain heading.
- Images given as an image tag (images with a colour) are shown as images, not as file links.
- A database link uses the database's own emoji when it has one.
- User-group mentions (`@Family`), link previews and inline equations are shown; before they were dropped or left as `$…$`.
- A file without a name is labelled "file" instead of the Swedish "fil".

Everything else renders as before; the demo page's screenshot is byte-identical.

## Cleanup

- Dead code removed: the old content separator, unused property helpers and labels.
- Calendar event descriptions are plain text ("Assignee: Alex · Room: Garden") instead of markdown, which calendar apps show literally.
- `PARALLEL_UPDATES = 0` on the read-only platforms. Translated errors for failed and inaccessible refreshes. Action examples in English.

## Checked and fine

- Config entry migrations from 1.1 and 1.2 to 1.3 (tested).
- Unload and reload: listeners, coordinators and the shared client are released.
- No blocking I/O in the event loop. All HTTP goes through Home Assistant's shared aiohttp session.
- Tokens are never logged, not even in debug mode.
- Filters are built as JSON objects, so there is no injection into queries.
- Memory is bounded: page content for at most 50 rows, the calendar cache holds at most 8 periods, and recent writes expire.
- Nothing can delete or archive Notion pages from Home Assistant.
- Entity names use `has_entity_name` and translation keys. No entity gets an `entity_category`: every entity shows Notion content, none is a setting or a diagnostic value of the integration itself.
- Notion API version: the header stays on `2026-03-11`, with page content already read as markdown v2 (see [reference](reference.md#notion-api-version)).
