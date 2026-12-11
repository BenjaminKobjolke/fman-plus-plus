# Tabs

Each pane can hold several folders as tabs, like a web browser. A thin tab bar
appears above a pane when it has two or more tabs; with one tab the pane looks
as before. The tabs of every pane, and which one is active, are restored when
fman starts again.

## Usage

1. Press `Ctrl+T` to open the current folder in a new tab to the right of the
   active one. The new tab becomes active.
2. Press `Ctrl+Tab` / `Ctrl+Shift+Tab` to go to the next / previous tab. Both
   wrap around at the ends. Clicking a tab also switches to it.
3. Press `Ctrl+W` to close the active tab, or middle-click any tab. The tab to
   the right becomes active, or the one to the left when the last tab closed.
4. Press `Ctrl+Shift+T` to reopen the most recently closed tab at its old
   position. Press `Ctrl+Z` (Undo) to reopen a recently closed tab in the pane
   it was closed in. If `Ctrl+Shift+T` already reopened it, Undo skips it.
5. Double-click a tab or run **Rename tab** from the command palette. Enter
   an empty name to show the folder name again, or run **Reset tab name**.

Each tab remembers its folder, the file under the cursor and the selected
files. Switching back to a tab restores them; files that no longer exist are
skipped.
The custom name stays on that tab while navigating between folders.

## Commands

| Command | Default key | Shown when |
|---------|-------------|------------|
| New tab | `Ctrl+T` | Always |
| Open in new tab | — | Always |
| Close tab | `Ctrl+W` | The pane has more than one tab |
| Next tab | `Ctrl+Tab` | The pane has more than one tab |
| Previous tab | `Ctrl+Shift+Tab` | The pane has more than one tab |
| Reopen closed tab | `Ctrl+Shift+T`; `Ctrl+Z` (Undo) also reopens the latest close | A tab was closed in this pane |
| Rename tab | — | Always |
| Reset tab name | — | The active tab has a custom name |

**Open in new tab** opens the folder under the cursor in a new tab; on a file
it opens the current folder. Keys can be changed in `Key Bindings.json`. On
macOS `Ctrl` is `Cmd`. None of the commands work in the file viewer.

## Notes

- Plugins can read and set tabs with `pane.get_tabs()` and `pane.set_tabs()`.
- A new tab starts without a custom name. Reopening a closed tab keeps its name.
- Session settings store names in the `tab_names` list alongside `tabs`.
- A pane's last tab cannot be closed, so the pane never loses its folder.
- Each pane remembers its last 10 closed tabs for the current session only.
  Removing a whole pane does not add its tabs to that list.
- A tab is a saved state, not a second file list: switching reloads the tab's
  folder. This is quick for local folders; network and FTP folders take as
  long as opening them normally. The scroll position follows the cursor.
- Back and forward history (`Alt+Left` / `Alt+Right`) belongs to the pane, not
  the tab. After a switch, Back returns to the previous tab's folder.
- View mode (compact, thumbnails, Miller columns) and column widths belong to
  the pane and stay the same for all of its tabs.
- A folder given on the command line replaces only the active tab of the
  pane it opens in.
- In incognito mode, the tabs that were open when incognito was switched on
  are the ones saved on quit; tabs opened while incognito are not saved.
- No drag-to-reorder.

## Plugin API

`DirectoryPane.get_tabs()` returns a dictionary with `tabs` (folder URLs),
`tab_names` (custom names or `None`), and `active_tab` (the active index).
Pass that dictionary to `DirectoryPane.set_tabs(settings, callback=None)` to
restore it. Plugins that support this API can check `hasattr(pane, 'get_tabs')`.
Older saved layouts without `tab_names` still restore with folder labels.

## Implementation

- `src/main/python/fman/impl/pane_tabs.py` — Qt-free tab model (`PaneTabs`,
  `TabState`), closed-tab list and the saved session form.
- `src/main/python/fman/impl/view/pane_tab_bar.py` — `PaneTabBar`, hidden with
  one tab; clicks, double clicks and middle clicks go to the controller.
- `src/main/python/fman/impl/widgets.py` — `DirectoryPaneWidget` owns the tab
  model and bar and keeps the active tab's folder current.
- `src/main/python/fman/impl/controller.py` — tab clicks run `activate_tab`,
  double clicks run `rename_tab`, and middle clicks run `close_tab`.
- `src/main/resources/base/Plugins/Core/core/commands/tabs.py` — the commands;
  they save and restore cursor and selection.
- `src/main/python/fman/impl/session.py` — saves `tabs` and `active_tab` per
  pane, saves custom names in `tab_names`, and restores them on start.
- `src/main/python/fman/__init__.py` — public `DirectoryPane.get_tabs()` and
  `set_tabs()` plugin API.
- `src/main/python/fman/impl/util/qt/key_event.py` — lets `Ctrl+Shift+Tab`
  match, as Qt reports Shift+Tab as Backtab.
