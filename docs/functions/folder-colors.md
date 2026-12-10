# Folder colors

Give a folder a color so its name stands out in every pane view (detail,
compact and Miller columns).

## Commands

- **Set folder colour** — colors the folders among the chosen files (the
  selection, or the folder under the cursor). A list offers red, orange,
  yellow, green, blue, purple and none; `none` removes the color. Files in the
  selection are skipped; with no folder chosen, fman shows a status message
  and changes nothing.
- **Clear folder colour** — removes the color from the chosen folders.

Both are also found by typing "folder color", "colour", "mark folder", "tag"
or "highlight" in the command palette.

## Storage

Colors are kept in `Core Settings.json` under `folder_colors`, a map of folder
URL to color name, and survive restarts:

```json
{
  "folder_colors": {
    "file:///C:/Projects/website": "red",
    "file:///C:/Projects/archive": "blue"
  }
}
```

Entries with an unknown color name are ignored. When the last color is
removed, the key disappears. The color belongs to the path: a renamed or moved
folder loses it. To clear every folder color at once, reset `folder_colors`
with [Reset Core settings](reset-core-settings.md).

## Display

Folder colors show whether or not file coloring (**Toggle file coloring**) is
on. With both on, a folder color wins over a matching extension rule.
Selected rows, the cursor row, faded hidden folders and file-age shading look
the same as with [file coloring](file-coloring.md). The icon is tinted in the
same color, also for rows colored by extension rules, and keeps its tint on
selected and cursor rows.

Each color is a theme token — `folder_red_fg`, `folder_orange_fg`,
`folder_yellow_fg`, `folder_green_fg`, `folder_blue_fg`, `folder_purple_fg` —
so it follows the active theme. Every bundled theme sets all six; see
[THEMES.md](../THEMES.md).

To list the folders below the current one that have a given color, run
**Find by colour**; see [Find by comment and Find by colour](find-by-tag.md).
