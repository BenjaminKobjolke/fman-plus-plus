# Colour labels for files and folders

Give files and folders colour labels so their names stand out in the file
list. You can label a selection of files and folders together or work on
the item under the cursor.

## Set or clear a label

Open the context menu on an item row. The colour actions appear below the
rename and duplicate group, before the archive actions. **Set colour…**
opens a picker with red, orange, yellow, green, blue, purple and **none**.
**Clear colour** and the picker's **none** choice remove explicit labels from
the chosen items. Clearing a folder leaves labels on its contents in place.
Press **Esc** to close the picker and keep the current labels.

**Set colour** and **Clear colour** are also available in the command palette.
The existing **Set folder colour** and **Clear folder colour** commands still
apply to folders only.

## Choose the menu layout

Run **Choose colour menu layout** from the command palette. **Set colour and
Clear colour** is the default. Choose **Colour submenu** to put the six
colours and **Clear colour** under **Colour**, where you can apply a label
directly. The next item menu uses your choice.

In `Core Settings.json`, `manual_color_menu_style` takes the value
`"commands"` or `"submenu"`. A missing or invalid value uses `"commands"`.
[Reset Core settings](reset-core-settings.md) restores the default layout.

## Storage

Labels survive restarts. fman keeps them in your profile's
`Core Settings.json` under the existing `folder_colors` key, which maps item
URLs to colour names. Labels from older profiles still work.

```json
{
  "folder_colors": {
    "file:///C:/Projects/website": "red",
    "file:///C:/Projects/notes.txt": "blue"
  }
}
```

fman stores the labels in its profile as private display preferences. The
file contents and operating system metadata stay as they were, and other apps
do not see the labels. To clear all labels, reset `folder_colors` with
[Reset Core settings](reset-core-settings.md).

## What happens when items move or are deleted

- **Rename or move in fman.** Labels follow confirmed moves, including
  successful retries, conflict-renamed items and labelled contents of a
  moved folder. Case-only renames carry labels too. When moving a symbolic
  link, fman carries the link's label. Items that stay at or
  return to their source after an error, skip, cancellation or rollback keep
  their source labels. This also applies to supported elevated moves and
  moves made with the bundled Robocopy plugin.
- **Merge or replace.** A merged destination folder keeps its own label.
  Labels follow the children that actually move. On a confirmed file
  replacement during a move, the incoming file's label wins. If the incoming
  file has no label, the replaced file's label is cleared.
- **Copy, duplicate or create a symbolic link.** The source keeps its label.
  The new item does not inherit it. Any existing destination label stays.
- **Delete or move to Trash.** Confirmed deletions remove the affected labels,
  including labels below a deleted folder. Surviving items keep theirs.
  Undo restores saved Trash labels for the items it successfully restores.
- **Undo a rename or move.** Labels follow the items that move back through
  fman's supported Undo commands. Undo still excludes overwrites, Robocopy
  moves and permanent deletions.

Changes made outside fman, including Explorer commands under **Windows**
and third-party plugins that bypass fman's file operations, do not move or
clear labels. Those labels remain tied to their stored paths.

## Display

Manual labels show even when automatic colouring is off (**Toggle file
coloring**). Disguised-program warnings take priority, followed by manual
labels and then automatic filename rules. Both panes refresh after a label
change.
Selected rows, the cursor row, faded hidden folders and file-age shading look
the same as with [file coloring](file-coloring.md). The icon is tinted in the
same color, also for rows colored by extension rules, and keeps its tint on
selected and cursor rows.

Each color is a theme token — `folder_red_fg`, `folder_orange_fg`,
`folder_yellow_fg`, `folder_green_fg`, `folder_blue_fg`, `folder_purple_fg` —
so it follows the active theme. Every bundled theme sets all six; see
[THEMES.md](../THEMES.md).

To list labelled files and folders below the current one, run
**Find by colour**; see [Find by comment and Find by colour](find-by-tag.md).
