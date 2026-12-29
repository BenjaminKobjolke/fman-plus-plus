# Folder refresh

fman shows changes that other programs make to the open folders. There are two
ways: a cheap check for local folders, which is on by default on Windows, and an
optional full refresh. Switching back to fman also refreshes both panes.

## Change detection for local folders (Windows)

Every two seconds, fman asks Windows for the modification time of the open
folder, and reloads the folder only when that time has changed. So a finished
download appears by itself, and a folder in which nothing happens is not read
again, however large it is. The check also runs while another program is in
front, but not while the fman window is minimized.

After such a reload, fman waits ten times as long as the reload took before it
checks again. This keeps a huge folder that changes all the time from reloading
nonstop. Changes made in the meantime are not lost, only shown later.

Windows filesystem watchers are disabled because they can keep drives locked.
The check holds no handle between two checks. macOS and Linux use a watcher
instead.

Limits:

- The time changes when files or folders are added, removed or renamed. The size
  of a file that only grows is updated with the next such change. Browsers rename
  a download when it is finished, so its final size is shown.
- Some file systems, such as FAT32 and exFAT, may not update the time. Use the
  full refresh for those drives.
- Network and FTP folders are not checked.
- In a huge folder, a second change soon after a reload takes longer to appear,
  because of the wait described above. In a test folder with 30,000 files, a
  first new file was shown after 5.7 seconds. That suggests a wait of up to about
  45 seconds before the next one. Reload the pane to see a change right away.

Use `Toggle local folder change detection` in the command palette to turn the
check off or on, or set `detect_local_folder_changes` in `Core Settings.json`.

## Full refresh

The full refresh re-reads the open folders on a timer, including the sizes and
dates of their files. It only runs while fman is the active window. In large
folders, this costs much more than the change detection, which it replaces for
local folders when both are on.

Use the command palette to toggle it independently for local folders, network
folders and FTP folders:

- `Toggle local folder refresh`
- `Toggle network folder refresh`
- `Toggle FTP folder refresh`

Each category is off by default and has its own interval, defaulting to five
seconds.

FTP providers show their usual “Loading…” and “Ready.” status messages on each
refresh.

## Settings

The toggles take effect immediately. Edit `Core Settings.json` to change these
settings:

| Setting | Default | Purpose |
| --- | --- | --- |
| `detect_local_folder_changes` | `true` | Check local folders for changes (Windows) |
| `refresh_local_folders` | `false` | Enable refresh for local folders |
| `local_folder_refresh_seconds` | `5` | Local folder interval in seconds |
| `refresh_network_folders` | `false` | Enable refresh for network folders |
| `network_folder_refresh_seconds` | `5` | Network folder interval in seconds |
| `refresh_ftp_folders` | `false` | Enable refresh for FTP, FTPS and SFTP folders |
| `ftp_folder_refresh_seconds` | `5` | FTP folder interval in seconds |

Hand-edited changes take effect the next time you change folders.

## Implementation

- `core/commands/folder_refresh.py` — `RefreshFolders` runs one timer per pane.
  `_update_refresh_timer(...)` chooses between the full refresh, the change
  detection and no timer.
- `LocalFileSystem.get_listing_version(...)` in `core/fs/local/__init__.py` —
  returns the folder's modification time. It must not be cached.
- `src/main/python/fman/impl/model/model.py` —
  `reload_unless_pending(only_if_changed=True)` compares that value on the
  pane's worker thread, so a slow disk does not block the window. The value is
  remembered before a folder is listed, not after, so that a file arriving
  during the listing counts as a change. `_CHANGE_CHECK_PAUSE_FACTOR` is the
  wait after a reload.

A folder that no longer exists counts as changed, so the pane leaves it as
usual. Any other error, such as a drive that is not ready, counts as unchanged.

## Tests

- `test_folder_refresh.py` in `core/tests/commands` — when each mode runs.
- `test_local.py` in `core/tests/fs` — the value changes when a file is added.
- `test_model.py` — `ReloadIfChangedTest`: reloads only after a change, the wait
  and the error cases.

```bash
powershell -Command "cd 'D:\GIT\BenjaminKobjolke\fman'; cmd /c '.\tools\run_core_tests.bat'"
powershell -Command "cd 'D:\GIT\BenjaminKobjolke\fman'; cmd /c '.\tools\run_model_tests.bat'"
```
