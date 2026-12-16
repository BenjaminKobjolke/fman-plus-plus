# New theme from current / Edit theme

Make and change your own color theme without leaving fman, and see every
save at once.

## Usage

**New theme from current**

1. Press **`Ctrl+Shift+P`** and run **"New theme from current"**.
2. Enter a name (suggested: `<active theme> copy`).
3. fman writes `%APPDATA%/fman/Themes/<name>.json` with the colors you see
   now, switches to it and opens the file in your editor (the one
   **"Edit"** uses; you are asked to pick one if none is set).

The file lists every color you need to change a theme (the 16 root colors,
plus any other color the source theme sets) and the theme's own opacity,
icon set, icon size, icon color, font and background images, if it has
them. Background images referenced by a relative path are copied next to
the new file; an image already there is never overwritten.

A name is refused when it is empty, contains `\ / : * ? " < > |`, ends in a
dot or a space, or names a theme that already exists (bundled or yours) -
nothing is ever overwritten.

The Themes folder also gets generated `AGENTS.md`, `CLAUDE.md` and
`.fman/theme.schema.json` files for AI coding agents.

**Edit theme**

Runs on the active theme: opens your own file for it in the editor. For a
bundled theme it first writes your copy into `%APPDATA%/fman/Themes/` - a
file there shadows the bundled one, so editing it edits the theme. An
existing copy is opened as it is.

Use **Manage themes** to see your copy next to the bundled theme and revert
the override when you no longer want it.

## Live reload

While fman runs it watches the active theme's file. Save it and the window
recolors about a third of a second later (icons too), and the status bar
says `Theme '<name>' reloaded.` Editors that save by replacing the file are
followed.

A file that cannot be read, is not JSON or is not a JSON object keeps the
last good look and the status bar says why, for example
`Theme 'Mine' not reloaded: Expecting property name enclosed in double
quotes: line 3 column 2 (char 15)`. Fix it and save again. A single
invalid color value is not an error: it is ignored, as always.

Your own choices from **Set window opacity**, **Select icon set**, **Set
icon size**, **Set icon color**, **Select font** and **Set background
image** beat the theme file's values; the status message mentions it when
one of them is active.

## Commands

| Command name             | Palette label          | Default key binding |
|--------------------------|------------------------|---------------------|
| `new_theme_from_current` | New theme from current | none (palette only) |
| `edit_theme`             | Edit theme             | none (palette only) |

Hidden keywords: *create theme*, *custom theme*, *copy theme* and
*customize theme*, *theme json*, *change colors*.

## Where it lives

- Commands: `Plugins/Core/core/commands/theme_edit.py`
- Export, strict reading, name rules: `fman/impl/theme_files.py`
- Live reload: `fman/impl/theme_watcher.py`, started when the window is
  shown and re-pointed by every `set_theme`
- Theme format: [`docs/THEMES.md`](../THEMES.md)

Related: [Select theme](select-theme.md),
[Manage themes](manage-themes.md).
