# What 1.0 keeps stable

From 1.0.0 on, the names below are what automations, scripts, templates and dashboards build on. They stay the same in every 1.x release. If one ever has to change, it comes with a migration (entities and settings move over automatically) and a note in the [changelog](../CHANGELOG.md), and the old name keeps working for at least one minor version where that is possible.

No names were changed for 1.0: every name from 0.3 is kept.

## Actions

| Action | Fields | Response |
|---|---|---|
| `notion_workspace.set_property` | `item`, `entity_id`, `property`, `value`, `properties`, `create_options` | none |
| `notion_workspace.create_item` | `entity_id`, `database`, `title` (required), `properties`, `content`, `icon`, `create_options` | `id`, `url` |

The accepted values per property type are listed in [actions.md](actions.md). New optional fields may be added.

## Events

- Bus event type: `notion_workspace_item_event`.
- `type` values (also the event entity's `event_type`): `item_added`, `item_removed`, `item_completed`, `item_reopened`, `item_changed`, `bulk_change`.
- Keys of a row event: `type`, `id`, `title`, `url`, `changed_properties`, `assignees`, `added_assignees`, `removed_assignees`, `due`, `completed`, and on the bus also `config_entry_id`, `subentry_id`, `subentry_title`.
- Keys of `bulk_change`: `type`, `count`, `counts`, and on the bus also `config_entry_id`, `subentry_id`, `subentry_title`.
- The threshold for `bulk_change` (more than 20 changes in one refresh) may change. New keys may be added.

See [events.md](events.md).

## Entities

Unique ids are `<subentry id>_<key>`, one device per database or page:

| Key | Entity |
|---|---|
| `todo` | todo list of a database |
| `table` | table sensor of a database |
| `changes` | event entity of a database |
| `calendar` | calendar of a database |
| `content` | content sensor of a page |
| `prop_<property id>` | property sensor or binary sensor of a page (`prop_meta:created_time` and so on for page metadata) |
| `edit_<property id>` | editable property entity of a page (select, number, switch, date, datetime, text) |

Property ids are Notion's, so renaming a property in Notion keeps the entity. Entity ids are made by Home Assistant from the device and entity names when an entity is first added, and you can rename them; the integration never renames them.

Attributes kept stable:

- Table sensor: `title`, `icon_emoji`, `columns`, `rows` (per row `id`, `url`, `title`, `cells`, `values`, plus `due` and `done` with a todo list and `content` with *Show page content*), `markdown`.
- Content sensor: `markdown`, `title`, `icon_emoji`, `url`, `truncated`.
- Property sensors: `notion_type`, `full_text` for long texts, and the type's extras (`items`, `user_ids`, `end`, …).
- Event entity: the keys of a row event (see above) without `type`.

## Settings

The stored keys of the main entry (`auth_type`, `api_token`, `token`, `user_id`, `workspace_name`; option `debug`) and of database and page subentries (`data_source_id`, `database_id`, `view_id`, `columns`, `show_content`, `todo_enabled`, `title_property`, `done_property`, `done_values`, `open_value`, `due_property`, `description_property`, `assignee_property`, `completed_days`, `calendar_property`, `filter`, `scan_interval`; `page_id`, `show_markdown`, `properties`, `editable_properties`, `property_meta`) are migrated, never dropped, when they change. The config entry is at version 1.3.

## Not covered

- The exact text of todo descriptions, table cells and markdown (formatting may improve).
- Log messages and diagnostics output.
- Defaults for new databases and pages (existing ones keep their settings).
- The Notion API version the integration uses (see [reference.md](reference.md#notion-api-version)).
