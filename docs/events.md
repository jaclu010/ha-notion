# Events

Each database gets an event entity (`event.<database>_changes`), and the same changes are fired on the event bus as `notion_workspace_item_event`, so YAML automations can filter on them.

| `event_type` / `type` | When |
|---|---|
| `item_added` | a row appeared in the list (new in Notion, or it now matches the view or filter) |
| `item_removed` | a row left the list (deleted or moved to the trash in Notion, no longer matching the view or filter, or a done item older than *show done items for*) |
| `item_completed` / `item_reopened` | the row was checked off or un-checked (needs the todo list) |
| `item_changed` | other properties changed |
| `bulk_change` | more than 20 changes in one refresh (for example after a bulk edit): one event with `count` and `counts` per type instead |

## Data

| Key | |
|---|---|
| `type` | one of the types above (the event entity's `event_type`) |
| `id` | the row's page id (also its todo item uid) |
| `title` | the row's title |
| `url` | link to the row in Notion |
| `changed_properties` | names of the properties that changed (`item_changed`) |
| `assignees` | names in the todo list's *assign new items to me* property |
| `added_assignees`, `removed_assignees` | names added to or removed from it (`item_changed`) |
| `due` | the due date (ISO) or `null` |
| `completed` | whether the row is done |
| `count`, `counts` | `bulk_change` only: number of changes, and per type |
| `config_entry_id`, `subentry_id`, `subentry_title` | bus event only: which database list it came from |

## How changes are found

- Two refreshes are compared, so changes arrive with the poll interval (60 s by default). Nothing fires on the first refresh after setup or a reload: that is the baseline.
- A row is only compared when its last edited time changed, so formulas and rollups that change on their own don't fire.
- Changes made from Home Assistant fire too (on the next refresh): Notion does not say who made a change.
- A database added twice with different filters fires for each list; filter on `subentry_title` or `subentry_id`.

## Examples

Notify when a task is assigned to someone:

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

Notify when anything is checked off, using the event entity:

```yaml
triggers:
  - trigger: state
    entity_id: event.household_changes
conditions:
  - condition: state
    entity_id: event.household_changes
    attribute: event_type
    state: item_completed
actions:
  - action: notify.notify
    data:
      message: "Done: {{ state_attr('event.household_changes', 'title') }}"
```
