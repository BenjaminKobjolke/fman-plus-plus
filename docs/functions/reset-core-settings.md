# Reset Core settings

**Reset Core settings** (also **Delete Core settings**) in the command palette
removes settings you changed from `Core Settings.json`, without editing the
file by hand. Typing "reset settings", "clear settings", "default settings" or
"folder color" in the palette finds it too.

## What it lists

Only the keys stored in your own platform file,
`<fman data folder>/Plugins/User/Settings/Core Settings (Windows).json` (or
`(Mac)` / `(Linux)`) — the file fman writes when you change a Core setting.
Shipped defaults are not listed. Each row shows the key and one sentence on
what it does; a key fman does not know (a hand edit or a plugin's) says so.

## Resetting

1. Pick a key and press Enter.
2. fman asks `Reset "<key>"?` with the description. **Yes** deletes the key;
   **No** keeps it.
3. The list opens again without the deleted key, so you can reset more. Esc
   closes it. When no key is left, the status bar says so.

A deleted key falls back to fman's shipped default when there is one,
otherwise to the built-in behavior. Folder and file colors change at once;
the status bar notes that other settings may need a restart.

Example: reset `folder_colors` to remove every [folder color](folder-colors.md)
at once.

## Limits

- A plain `User/Settings/Core Settings.json` (without the platform suffix)
  that you made by hand is not listed: fman never writes that file, and its
  keys count as defaults, so they cannot be reset here.
- The descriptions live in `core/setting_descriptions.py` of the Core plugin.
