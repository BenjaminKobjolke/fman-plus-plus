# Manage themes

See every available theme and manage your own theme files from the keyboard.

## Usage

1. Press **`Ctrl+Shift+P`** and run **"Manage themes"**.
2. The list shows each theme's name and whether it is **yours**,
   **yours, overrides bundled**, **bundled**, or **built-in**. The active
   theme is marked **current**.
3. Press **Enter** on a theme to choose an available action:
   - **Apply** switches to that theme and closes the manager.
   - **Edit** opens your copy in the configured editor, creating one from the
     bundled theme when needed.
   - **Revert to bundled** removes your overriding file and uses the bundled
     version again.
   - **Delete** removes your own theme file.
4. Revert and Delete ask before moving the `.json` file to the Recycle Bin.
   Background images are kept because other themes may share them. After
   either action, the list reopens with the same theme selected. Escape from
   the action list returns to the themes; Escape from the themes closes the
   manager.

## Commands

| Command name | Palette label | Default key binding |
|--------------|---------------|---------------------|
| `manage_themes` | Manage themes | none (palette only) |

Hidden keywords: *theme manager*, *delete theme*, *revert theme*,
*reset theme* and *my themes*.

## Where it lives

- Command: `Plugins/Core/core/commands/theme_manager.py`
- Theme file inventory: `fman/impl/theme_files.py`
- Related: [Edit theme](edit-theme.md), [Themes](../THEMES.md).
