# Content search (`#`)

Finds lines inside the files below the current folder, the way the
[file mention popup](file-mention.md) (`@`) finds them by name. The input
starts with `#`, and each row shows where a line is and what it says:

```
src/app.py:12  def load_settings():
docs/README.md:40  Run load_settings before the window opens.
```

Nothing has to be installed: the search is built in.

## Usage

1. Press **`#`** in a pane, or run **Search file contents** from the
   command palette (typing *find in files* or *grep* finds it too). Typing `#` at the start of
   Go To or of the `@` popup switches here too.
2. Type a word or a few words. A line is listed when it holds every word, in
   any order and without regard to case: `load settings` finds
   `def load_settings():`. An empty query lists nothing and reads no files.
3. Press **`Enter`**. A text file opens in the internal
   [text viewer](../views/TEXT_VIEWER.md#opening-at-a-line) with that line
   selected and in the middle of the pane. A line within the first (or last)
   half screen of the file stays where it is, because the viewer cannot
   scroll past the file's start or end. A file that is no longer text (or
   is gone) is not opened; the pane goes to its folder with the cursor on it.

Delete the `#` to switch to Go To with the remaining text; type `@` at the
start to switch to the file mention popup. The Go To shortcut switches as
well.

## Rows

- `relative/path:line  text`, with `/` between folders on every system.
- The line number counts from 1, the way the viewer counts.
- Leading spaces and tabs are left out, and a row shows at most 160
  characters. When the first hit lies far to the right in a long line, the
  row starts a little before it with `…`.
- The typed words are highlighted: drawn bold and in the theme's bright
  text colour.

## Background search and limits

The search runs on a background thread while the popup is open, and the list
grows as hits arrive. It reads the files the `@` popup's index lists, as that
index walks the folder level by level, so hits in near files show up first.
Every new query starts again from the first file; the search stops when the
popup closes.

After each letter the search waits for a pause in typing, 150 milliseconds by
default. `typing_delay_ms` in `Core Settings.json` changes that, and `0` turns
the wait off. The key is shared with the `@` popup, which also describes how the
previous rows stay visible meanwhile; see
[File mention - Settings](file-mention.md#settings).

- At most **200 rows**. The search stops once it has 200 hits, so a common
  word answers fast.
- Files over **2 MB** are skipped, and so are binary files (a NUL byte in the
  first 8 KB, or a file starting with `%PDF-`). These are the text viewer's
  own limits, so every hit can be opened there.
- Files are decoded as UTF-8; invalid bytes do not stop the search.
- Folders listed in `file_mention_excluded` (`.git`, `node_modules`, ...) are
  not searched. The list is shared with the `@` popup; see
  [File mention - Settings](file-mention.md#settings).
- Files are read again for every query. The operating system's file cache
  keeps repeated searches fast.
- Only local and network folders (`file://`), not archives or FTP.

Binding the bare `#` key means `#` can no longer be typed into the pane's live
filter (see [KEYBINDINGS.md](../KEYBINDINGS.md)). Rebind
`search_file_contents` if you need it there.

## Implementation

| Command name | Palette label | Default key binding |
|--------------|---------------|---------------------|
| `search_file_contents` | Search file contents (keywords: find in files, search in files, grep, content search) | `#` |

- `core/commands/content_search.py`: the command and the rows
  (`suggest_contents`).
- `core/content_search.py`: the background search (`ContentSearch`), file
  reading (`read_searchable`), line matching (`find_lines`) and the row
  snippet (`snippet`). No fman or Qt import, so it is tested without Qt.
- `core/file_mention_index.py`: the level-by-level walk it reads files from.
- `core/palette_switch.py`: the `#` marker and the switches to Go To and `@`.
- `core/textviewer_cursor.py`: `go_to_line`, which places the viewer's cursor.
