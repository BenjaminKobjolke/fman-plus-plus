# Content search (`#`)

Finds lines inside the files below the current folder, the way the
[file mention popup](file-mention.md) (`@`) finds them by name. The input
starts with `#`, and each row shows where a line is and what it says:

```
src/app.py:12  def load_settings():
docs/README.md:40  Run load_settings before the window opens.
```

The search is built in. You can also enable it for Office documents and PDFs.

## Usage

1. Press **`#`** in a pane, or run **Search file contents** from the
   command palette (typing *find in files* or *grep* finds it too). Typing `#` at the start of
   Go To or of the `@` popup switches here too.
2. Type a word or a few words. A result must contain every word, in any
   order and without regard to case. For example, `load settings` finds
   `def load_settings():`. An empty query lists nothing and reads no files.
3. Press **`Enter`**. A text file opens in the internal
   [text viewer](../views/TEXT_VIEWER.md#opening-at-a-line) with that line
   selected and in the middle of the pane. A line within the first (or last)
   half screen of the file stays where it is, because the viewer cannot
   scroll past the file's start or end. A file that is no longer text (or
   is gone) is not opened; the pane goes to its folder with the cursor on it.
   Enter on a document result selects the file in the pane by default.

Delete the `#` to switch to Go To with the remaining text; type `@` at the
start to switch to the file mention popup. The Go To shortcut switches as
well.

## Rows

- Text results show `relative/path:line  text`, with `/` between folders on
  every system and line numbers starting at 1.
- Document results show `relative/path  text` without a line number.
- Leading spaces and tabs are left out, and a row shows at most 160
  characters. When the first hit lies far to the right in a long line, the
  row starts a little before it with `…`.
- The typed words are highlighted: drawn bold and in the theme's bright
  text colour.

## Search Office documents and PDFs

Run **Toggle document content search** from the command palette to turn on
search inside Word (`.docx`), Excel (`.xlsx`), PowerPoint (`.pptx`),
OpenDocument Text (`.odt`) and PDF (`.pdf`) files. Run it again to turn it off.
The next `#` search uses the saved setting.

| Setting in `Core Settings.json` | Default | Effect |
| --- | --- | --- |
| `search_documents` | `false` | Set to `true` to include supported documents. |
| `search_documents_enter` | `"select"` | Press Enter to place the cursor on the file. Set to `"open"` to open it with fman's normal file-opening action, which uses the default app unless you've set a file type action. |

- Scanned PDFs need a text layer to give results. Password-protected files
  give no results.
- All search words must appear in one paragraph, spreadsheet row, or PDF
  line. Words on different lines in a PDF cannot match together.
- The search skips Office headers, footers, footnotes, comments, and speaker
  notes. It skips the older `.doc`, `.xls`, and `.ppt` formats.
- Excel dates stored as numbers match the stored number. The search does
  not apply the cell's display format.
- A slow PDF delays results from later files. Completed document text can
  be reused on subsequent queries while the popup is open.
- Files over 50 MiB and Office documents whose searchable XML expands past
  20 MiB are skipped.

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
- Plain text search uses the text viewer's limits. It skips files over
  **2 MB**, files with a NUL byte in the first 8 KB, and files starting with
  `%PDF-`.
- Plain text files are decoded as UTF-8. Invalid bytes do not stop the search.
- Folders listed in `file_mention_excluded` (`.git`, `node_modules`, ...) are
  not searched. The list is shared with the `@` popup; see
  [File mention - Settings](file-mention.md#settings).
- Plain text files are read again for every query. The operating system's
  file cache keeps repeated searches fast.
- Only local and network folders (`file://`), not archives or FTP.

Binding the bare `#` key means `#` can no longer be typed into the pane's live
filter (see [KEYBINDINGS.md](../KEYBINDINGS.md)). Rebind
`search_file_contents` if you need it there.

## Implementation

| Command name | Palette label | Default key binding |
|--------------|---------------|---------------------|
| `search_file_contents` | Search file contents (keywords: find in files, search in files, grep, content search) | `#` |
| `toggle_document_search` | Toggle document content search (keywords: pdf, word, excel, docx, office) | None |

- `core/commands/content_search.py`: the command and the rows
  (`suggest_contents`).
- `core/content_search.py`: the background search (`ContentSearch`), file
  reading (`read_searchable`), line matching (`find_lines`) and the row
  snippet (`snippet`). No fman or Qt import, so it is tested without Qt.
- `core/document_text.py` extracts searchable text from Office and PDF files.
- `core/file_mention_index.py`: the level-by-level walk it reads files from.
- `core/palette_switch.py`: the `#` marker and the switches to Go To and `@`.
- `core/textviewer_cursor.py`: `go_to_line`, which places the viewer's cursor.
