# Sort by

Sort the current pane by any of its columns, including columns that are hidden.

## Usage

1. Open the command palette and run **"Sort by"** (the old name
   "Sort by column" still finds it).
2. Pick a column, e.g. **Modified**. The pane sorts ascending by it.
3. Run **"Sort by"** again: the current sort column is already selected, so
   pressing Enter flips the order between ascending and descending.

Picking a different column sorts ascending by that column.

## Commands

| Command name     | Palette label | Default key binding |
|------------------|---------------|---------------------|
| `sort_by_column` | Sort by       | `Ctrl+F1` / `F2` / `F3` (`Cmd` on macOS) |

The key bindings pass `column_index` and sort by the first, second and third
column of the pane's column set (name, size, modified in a normal folder),
whether those columns are visible or not:

```json
{ "keys": ["Ctrl+F3"], "command": "sort_by_column", "args": {"column_index": 2} }
```

## Notes

- The list holds every column of the current location, also the ones hidden
  through [Toggle columns](TOGGLE_COLUMNS.md). Sorting does not need the column
  on screen, but a hidden sort column shows no sort arrow in the header.
- The Comment column is listed even in folders without comments; sorting by it
  there changes nothing.
- The sort column is remembered per folder in `Sort Settings.json` and restored
  when you navigate back (`RememberSortSettings`).

## Implementation

`SortByColumn` in `src/main/resources/base/Plugins/Core/core/commands/columns.py`.
Its first alias, `Sort by`, is the palette label. The quicksearch preselects the
column from `pane.get_sort_column()`; choosing the column that already sorts
toggles the direction.
