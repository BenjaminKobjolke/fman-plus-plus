# External terminals

Press `F9` to open an external terminal in the active pane's folder. On Windows,
choose **Select terminal** from the command palette to pick a terminal or return
to **Auto**. Auto uses the first installed preset in the list. The `terminal`
setting in `Core Settings (Windows).json` can be `"auto"` or a Popen settings
dict.

Core's Windows presets, in preference order, are Windows Terminal, PowerShell 7,
Windows PowerShell and Command Prompt. Plugins can add entries without a Python
API by including `Terminals.json` or `Terminals (Windows).json` at the plugin
root. The platform-specific file is read alongside the common file. A user can
add personal entries with `Terminals (Windows).json` in
`Plugins/User/Settings`.

Each file contains a JSON list. An entry has a display `name`, an optional
`exe`, and a `terminal` object containing the settings passed to Python's
`subprocess.Popen`:

```json
[
	{
		"name": "WezTerm",
		"exe": "wezterm.exe",
		"terminal": {
			"args": ["wezterm.exe", "start", "--cwd", "{curr_dir}"]
		}
	}
]
```

Use `{curr_dir}` in arguments or other Popen settings to insert the pane's
folder. `new_console` requests a separate console window on Windows. A bare
`exe` name is checked with `shutil.which`; an absolute path is checked for
existence. If `exe` is omitted, the entry is always listed.

fman merges matching lists from installed plugins. Its JSON list merge puts
later plugin directories first, so Core moves its own presets to the front
before showing the choices and resolving **Auto**. Duplicate entries are
shown once. Entries without a valid `name` or a `terminal` object are skipped,
and fman shows a status message with the number skipped. If a plugin's terminal
JSON cannot be merged, fman shows a status message and uses the Core presets.

See [Adding a terminal to Select terminal](PLUGINS_API.md#adding-a-terminal-to-select-terminal)
for the plugin-facing summary.
