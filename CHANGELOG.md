# Changelog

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
