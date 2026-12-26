# Scripting API

The scripting API lets local scripts read fman's pane state and run commands.
It is disabled by default. Run **Toggle scripting API** from the command
palette to start or stop it; the status bar shows the URL and token file path
when it starts. The command takes effect immediately. If fman starts with the
API enabled in settings, it starts after plugins load.

## Connect

By default, the server listens only on this computer at
`http://127.0.0.1:47447`. Every request must include a bearer token. fman
creates the token in `%APPDATA%/fman/Local/ScriptingApiToken.txt` the first
time the API starts and reuses it on later starts. Keep this file secret: the
token grants access to every command allowed by the current settings.

Requests use UTF-8 JSON. Browser requests that include an `Origin` header are
rejected. Request bodies are limited to 1 MB. Every error response is a JSON
object with an `error` message.

## Endpoints

| Method and path | Request | Successful response |
| --- | --- | --- |
| `GET /v1/state` | — | `{"active_pane": 0, "panes": [{"path": "<url>", "cursor": null, "selection": ["<url>"], "tabs": ["<url>"], "active_tab": 0}], "startup": {"window_shown": true, "demo_mode": false, "update_check_scheduled": true}, "theme": "Dark"}` |
| `GET /v1/commands` | — | `{"pane": [<names>], "application": [<names>], "allowed": [<names>] or `null`}` |
| `POST /v1/command` | `{"name": "open_directory", "args": {"url": "file://C:/temp"}, "pane": 1}` | `{"ok": true}` |

The panes are listed active-first, so the active pane has index `0` and
`active_pane` is always `0`. A pane's `path`, `cursor` and `selection` values
are fman URLs; `cursor` is `null` when there is no file under the cursor.
The `startup` object records whether the main window has completed startup,
whether fman is in automation demo mode, and whether the update check was
scheduled. It is intended for automation checks; `window_shown` remains false
until startup handling has run.
`theme` is the name of the active theme, as saved by Select theme.
For command requests, `args` defaults to `{}` and `pane` defaults to the
active pane. The `pane` field is ignored for application commands. Names are
looked up among pane commands first, then application commands.

The command response is sent when the command returns; a copy or move may
continue running in the background after that.

## Automation endpoints

The desktop automation routes are available only when
`scripting_api.automation` is `true`; the setting defaults to `false`. They
share the API's bearer token, loopback/client-address rules and browser-Origin
rejection. Key and mouse events are posted inside Qt, so they do not take over
the operating system's mouse or keyboard. They cannot drive native OS dialogs
or global hotkeys.

| Method and path | Request | Successful response |
| --- | --- | --- |
| `POST /v1/keys` | `{"keys": ["Ctrl+Shift+P"], "text": "hidden"}` (either field or both) | `{"ok": true}` |
| `POST /v1/click` | `{"pane": 0, "file": "<url>", "button": "left", "double": false}` or `{"x": 10, "y": 20}` | `{"ok": true}` |
| `POST /v1/wheel` | `{"x": 10, "y": 20, "steps": -1}` (steps defaults to 1) | `{"ok": true}` |
| `POST /v1/drag` | `{"x": 10, "y": 20, "to_x": 30, "to_y": 20}` | `{"ok": true}` |
| `GET /v1/screenshot` | — | PNG image of the active modal, popup or main window |
| `GET /v1/dialog` | — | `{"dialog": {"type": "MessageBox", "title": "Confirm", "text": "Continue?", "buttons": ["&Yes", "&No"]}}` or `{"dialog": null}` |
| `GET /v1/files?pane=0` | Pane index is active-first and defaults to `0` | `{"pane": 0, "files": ["<url>"]}` |
| `GET /v1/viewer?pane=0` | Pane index is active-first and defaults to `0` | `{"pane": 0, "viewer": {"type": "PaneVideoView", "playback": {"loaded": true, "paused": false, "position": 2.5, "duration": 30.5}}}`, `{"pane": 0, "viewer": {"type": "PaneTerminalView", "terminal": {"shell_pid": 1234, "cwd": "C:\\fixture", "columns": 80, "lines": 24, "cursor_column": 8, "cursor_row": 2, "rows": ["prompt", "command output"], "truncated": false}}}`, or `{"pane": 0, "viewer": null}` |
| `GET /v1/clipboard-check?pane=0&forward_slashes=0` | `pane` defaults to `0`; `forward_slashes` must be one `0` or `1` and defaults to `0` | `{"pane": 0, "path": "file:///fixture/folder", "expected_text": "C:\\fixture\\folder", "matches": true, "no_chosen_files": true, "ok": true}` |
| `GET /v1/links` | — | `{"opened_urls": ["https://example.test/help"], "status_messages": [{"text": "Updated to v2. <a href=\"https://example.test/releases\">Changelog</a>", "links": ["https://example.test/releases"]}]}` |
| `GET /v1/status` | — | `{"message_id": 4, "message_text": "Copied 2 files", "shown_at_ms": 1234, "sampled_at_ms": 1750, "current_text": "Copied 2 files", "active": true, "visible": true}` |

The click `button` may be `left`, `right` or `middle`; `double` defaults to `false`.
Coordinates refer to the screenshot of the current window target. An unknown
file returns 404, invalid input or pane indexes return 400, and all automation
routes return 403 while automation is disabled. The dialog endpoint returns
the active fman message box's type, title, text and button labels, or `null`
when no modal dialog is open.

Wheel coordinates are integers measured from the top-left of the window
target shown by `/v1/screenshot`. They use Qt's logical pixels, so divide
image pixel coordinates by the window's device pixel ratio when the PNG is
scaled. Points outside the target return 400. Each signed integer step sends
one vertical notch of 120 angle units to the widget under the point. Positive
steps turn up and negative steps turn down. The range is -100 through 100,
excluding zero. Wheel events use modifiers held through `/v1/keys` in the
same session. A successful response acknowledges Qt input delivery. Use
`/v1/status` to observe any resulting status message.

For a visible `QProgressDialog`, `/v1/dialog` includes its label as `text`, an
empty `buttons` list, and `progress: {"value": <current>, "maximum": <maximum>}`.
Other dialog response shapes are unchanged. `/v1/viewer` reports the mounted
widget's type and, when it provides playback state, its serialized `playback`
object. The Core video viewer reports `loaded`, `paused`, `position` in seconds,
and `duration` in seconds; before playback loads, the last three values are
`null`. A Core pane terminal includes an optional `terminal` object:
`shell_pid` is the shell process id; `cwd` is its current directory or `null`
when unavailable; `columns` and `lines` are screen dimensions; `cursor_column`
and `cursor_row` are zero-based screen coordinates; `rows` contains the visible
text rows, including blank rows; and `truncated` says the text exceeded the
snapshot limit. Terminal text is capped at 64 KiB. This readout distinguishes a
mounted blank terminal from no mounted widget (`viewer: null`) and reports
rendered screen text, not a shell transcript. A pane with no mounted viewer
returns `viewer: null`. Frozen-build launch and pane-terminal support in the UI
driver are Windows-only. A viewer response or Qt screenshot cannot establish
that no separate native terminal window opened. The route is automation-gated
like the other desktop automation endpoints.

`GET /v1/clipboard-check` reads the selected pane's displayed path and chosen
files on Qt's GUI thread, then compares the path with clipboard text exactly.
`forward_slashes=1` converts backslashes in the expected path before comparison;
use it when Core's `copy_paths_with_forward_slashes` setting is enabled. The result
contains `pane`, `path`, `expected_text`, `matches`, `no_chosen_files` and `ok`.
`ok` is true only when the clipboard matches and the pane has no chosen files.
The endpoint never returns actual clipboard text, including on mismatch, and
does not change the clipboard. Invalid or repeated query values return 400, and
the route requires the same authentication and automation gates as the other
desktop automation endpoints. Call it only after an actual copy action.

With automation enabled, fman records `http` and `https` URLs instead of opening
them in a browser. `GET /v1/links` returns those recent URLs and recent status
messages, with each message's link addresses listed separately.

`GET /v1/status` reads the live status display. `message_id` increases each time
fman explicitly shows a status message, including when the same text appears
again. `message_text` and `shown_at_ms` identify the last explicit message;
they remain available after it clears. `current_text` is the status label's
current text, including idle text. `active` says whether fman's status-message
timer state is active, and `visible` is true only when that active message still
matches the label and the status bar and window are visible and not minimized.
`shown_at_ms` and `sampled_at_ms` are milliseconds on the same process-local
monotonic clock, so their difference gives elapsed time within this fman
process; neither is a wall-clock timestamp. The readout samples Qt display
state at request time. It does not continuously monitor pixels, detect content
covering the window, or establish that a message is readable in a recording.
This status route is automation-gated and leaves the historical `/v1/links`
response unchanged.

Drags that start on a file-list viewport are rejected with 400 to prevent
starting a file drag-and-drop operation.

The server checks the requested command name against the allowlist before
dispatch. A plugin's `on_command` hook may rewrite a command after this
check, so the rewritten name is not checked a second time.

Error status codes:

| Status | Meaning |
| --- | --- |
| 400 | Invalid JSON, invalid fields, or a pane index outside the current panes |
| 401 | Missing or invalid bearer token |
| 403 | Browser Origin, disallowed client address, or command not allowed |
| 404 | Unknown endpoint or command |
| 413 | Request body is larger than 1 MB |

## Settings

Settings are in `%APPDATA%/fman/Local/Settings.json`:

```json
"scripting_api": {
  "enabled": false,
  "automation": false,
  "port": 47447,
  "allowed_hosts": [],
  "command_access": "allowlist",
  "allowed_commands": ["…defaults…"]
}
```

- `enabled` defaults to `false`. The command palette switch updates this value
  and applies it immediately. Changes to other settings apply the next time
  the API starts.
- `port` defaults to `47447` and must be between 1 and 65535.
- `allowed_hosts` defaults to an empty list. With no entries, the server binds
  to `127.0.0.1`. When entries are present, it binds to `0.0.0.0` and accepts
  loopback connections plus client addresses matching an entry. Entries can
  be IP addresses or CIDR networks; invalid entries are ignored with a log
  warning.
- `command_access` is `"allowlist"` by default. Set it to `"all"` to allow
  every command. An invalid value falls back to `"allowlist"`.
- `allowed_commands`, when provided, replaces the defaults. The default list
  is `move_cursor_up`, `move_cursor_down`, `move_cursor_home`,
  `move_cursor_end`, `move_cursor_page_up`, `move_cursor_page_down`, `go_up`,
  `go_back`, `go_forward`, `open_directory`, `reload`, `select_all`,
  `deselect`, `invert_selection`, `toggle_selection`, `switch_panes`,
  `toggle_hidden_files`, `sort_by_column`, `copy_paths_to_clipboard`,
  `copy_file_path`, `copy_file_name`, `center_window` and `minimize`.

The default list excludes destructive or externally launching commands, such
as deleting, renaming, moving, pasting, creating, opening files or launching a
terminal. It also excludes `toggle_scripting_api`; an API client cannot use
the default allowlist to change the API's own state.

## Security

HTTP traffic is unencrypted. Keep the default loopback-only binding unless LAN
access is needed. When `allowed_hosts` enables LAN access, anyone who can
connect from an allowed address and obtain the token can use all commands
permitted by `command_access` and `allowed_commands`. Do not share the token
file. Use a trusted network when enabling LAN access.

The allowlist limits command names, but fman plugins can rewrite commands
through `on_command` after the check. Use `command_access: "all"` only when
you trust every program that can reach the server and has the token.

## Examples

In the examples, replace `<token>` with the contents of
`ScriptingApiToken.txt`.

### Example scripts

`examples/scripting_api/` holds ready-to-run clients. Each reads the token
file itself and uses `http://127.0.0.1:47447` unless the `FMAN_API_URL`
environment variable is set.

| File | Needs | Usage |
| --- | --- | --- |
| `fman_api.py` | Python 3 | `python fman_api.py state`, `commands`, `command <name> [args-json] [--pane N]` |
| `fman_api.ps1` | PowerShell 5.1 or 7 | `.\fman_api.ps1 state`, `commands`, `command <name> [-Arguments @{...}] [-Pane N]` |
| `fman_api.bat` | `curl.exe` (Windows 10+) | `fman_api.bat state`, `commands`, `command <name>`, `open <folder>` |
| `fman_api.ahk` | AutoHotkey v2 | Hotkeys, see below |

```bat
python fman_api.py command open_directory "{\"url\": \"file://C:/Windows\"}"
python fman_api.py command reload --pane 1
fman_api.bat open C:\Windows
```

```powershell
.\fman_api.ps1 command open_directory -Arguments @{ url = 'file://C:/Windows' }
```

In PowerShell 7, quote the Python JSON argument as
`'{"url": "file://C:/Windows"}'`. The batch `command` sends no arguments; use
`open` or another client for commands that need them.

The AutoHotkey script binds Ctrl+Alt+S (show the state), Ctrl+Alt+D (move the
cursor down), Ctrl+Alt+W (open `C:\Windows`) and Ctrl+Alt+E (open the folder
of the active Explorer window in fman). It shows responses as raw JSON.

The snippets below show the bare requests.

### curl

```sh
curl -H "Authorization: Bearer <token>" \
  http://127.0.0.1:47447/v1/state

curl -X POST -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"name":"open_directory","args":{"url":"file://C:/Windows"}}' \
  http://127.0.0.1:47447/v1/command
```

### PowerShell

```powershell
$token = (Get-Content "$env:APPDATA\fman\Local\ScriptingApiToken.txt" -Raw).Trim()
$headers = @{ Authorization = "Bearer $token" }
Invoke-RestMethod -Headers $headers -Uri 'http://127.0.0.1:47447/v1/state'

$body = @{ name = 'open_directory'; args = @{ url = 'file://C:/Windows' } } |
    ConvertTo-Json -Compress
Invoke-RestMethod -Method Post -Headers $headers -ContentType 'application/json' `
    -Body $body -Uri 'http://127.0.0.1:47447/v1/command'
```

### Python

```python
import json
from pathlib import Path
import os
from urllib.request import Request, urlopen

token_path = Path(os.environ['APPDATA']) / 'fman' / 'Local' / 'ScriptingApiToken.txt'
token = token_path.read_text(encoding='utf-8').strip()
headers = {'Authorization': f'Bearer {token}'}

with urlopen(Request('http://127.0.0.1:47447/v1/state', headers=headers)) as response:
    state = json.load(response)
print(state)

body = json.dumps({
    'name': 'open_directory',
    'args': {'url': 'file://C:/Windows'},
}).encode('utf-8')
request = Request(
    'http://127.0.0.1:47447/v1/command',
    data=body,
    headers={**headers, 'Content-Type': 'application/json'},
    method='POST',
)
with urlopen(request) as response:
    print(json.load(response))
```
