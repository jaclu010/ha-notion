# Actions

Two actions change Notion from automations and scripts. Neither can delete or archive anything in Notion.

## `notion_workspace.set_property`

Changes one or more properties of a database row or a page, in one request.

| Field | |
|---|---|
| `item` | The row: its Notion page id (with or without dashes), the todo item's uid (the same id) or a Notion link. Not needed when `entity_id` is an entity of a page. |
| `entity_id` | Optional. The todo list (or another entity) of the database the row belongs to, or any entity of a page. Limits the search to that database or page. |
| `property` + `value` | One property, by name or id. |
| `properties` | Several at once: name (or id) → value. Can be combined with `property`. |
| `create_options` | Allow select and multi-select values that are not options yet (Notion adds them). Default off. |

The row must belong to a database you added, or be a page you added; anything else is refused. Rows the todo list does not show right now (filtered out, done long ago) are found too (one extra request).

### Values per property type

| Type | Value |
|---|---|
| title, text, url, email, phone | a string (empty clears url, email and phone) |
| number | a number (`12.5` or `"12,5"`); empty clears |
| checkbox | `true`/`false` (also `on`/`off`, `yes`/`no`, `1`/`0`) |
| select, status | the option name (case does not matter); empty clears a select |
| multi-select | a list, or a comma-separated string |
| date | `2026-12-24`, `2026-12-24T18:00` (taken in Home Assistant's time zone), an ISO datetime with offset, `{start: …, end: …}`, or empty/`null` to clear |
| people | a list of names (as shown in Notion), user ids or `me` (the user the token belongs to) |

Formula, rollup, relation, files, created/edited time and by, unique id and button properties can't be changed; the action says so.

**Select options**: an option name that does not exist is refused, with the list of options, so a typo does not add a new option. With `create_options: true`, select and multi-select values that are not options yet are sent anyway and Notion adds them. Status options are never created (Notion does not allow it).

A description copied from a todo item includes the generated column line (`**Assignee:** Alex · …`); it is stripped before writing, as when editing the todo item.

```yaml
action: notion_workspace.set_property
data:
  item: "{{ trigger.event.data.id }}"
  properties:
    Status: In progress
    Due: "{{ (now() + timedelta(days=7)).date() }}"
    Assignee: me
```

```yaml
action: notion_workspace.set_property
data:
  entity_id: todo.household
  item: "{{ item_id }}"
  property: Tags
  value: [Electrical, Plumbing]
```

### Errors

Invalid input (unknown property or option, a value of the wrong kind, an unknown user, a row that is not in a configured database) raises a validation error with a translated message and sends nothing. When Notion rejects the change, the action fails with Notion's message.

## `notion_workspace.create_item`

Creates a row in a database.

| Field | |
|---|---|
| `entity_id` | The todo list (or another entity) of the database. |
| `database` | Instead of `entity_id`: the database's name in the integration, its subentry id, or the Notion data source id. |
| `title` | Required. Title of the new row. |
| `properties` | Property name → value, as for `set_property`. |
| `content` | Page content as simple markdown (see below). |
| `icon` | An emoji. |
| `create_options` | As for `set_property`. |

Content supports headings `#` to `###`, `-` and `1.` lists, `- [ ]` and `- [x]` to-dos, `>` quotes, `---` dividers and paragraphs (consecutive lines are joined). Inline formatting (`**bold**`, links) is kept as plain text.

With `response_variable`, the action returns `id` and `url` of the new row.

```yaml
action: notion_workspace.create_item
data:
  entity_id: todo.household
  title: Replace the fan filter
  icon: 🔧
  properties:
    Assignee: me
    Due: "2027-01-15"
    Tags: Plumbing
  content: |
    ## Steps
    - Turn off the fan
    - Replace the filter
response_variable: created
```

A new row shows up at once in every list of that database whose filter it matches. A create is never retried after a timeout or a server error (the row may exist already); it is retried when Notion answers "rate limited".

## Todo list actions

The todo lists support the standard `todo.add_item` and `todo.update_item` actions (title, status, due date, description). `todo.remove_item` and "clear completed" are not offered: the integration never deletes rows.
