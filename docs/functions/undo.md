# Undo file operations

Use **Undo** to reverse the most recent supported file operation. Undo history
lasts only while fman is open and is cleared when fman exits. Each press undoes
one operation, starting with the most recent.

## Usage

Press `Ctrl+Z` on Windows or Linux, or `Cmd+Z` on macOS. You can also find
**Undo** in the command palette (`Ctrl+Shift+P`).

Undo supports moving files to the trash, moving files between folders,
renaming files, copying files and closing tabs. Undoing a copy asks before
moving the copies to the trash. Undoing a closed tab reopens it in the pane it
was closed in. If it was already reopened with `Ctrl+Shift+T`, Undo skips it.
Undo skips files when their original location is occupied by a different file,
and reports any failures.

Restoring files from the trash is supported on Windows. On macOS and Linux,
Undo reports that trash restoration is unsupported; other supported operation
types can still be undone there. If there is no operation to undo, fman says
"Nothing to undo."

On Windows, Undo cannot restore an item from the trash when its name, or the
name of a folder above it, ends in a space or dot. The Recycle Bin cannot hold
such names, so fman removes those characters first. Restore the item from the
Recycle Bin instead.

Undo is not recorded as a new operation. Ctrl+Z or Cmd+Z in the in-pane text
editor continues to undo text edits.

## Commands

| Command name | Palette label | Keywords | Default key binding |
|--------------|---------------|----------|---------------------|
| `undo` | Undo | undo, undelete, restore deleted files, put back | `Ctrl+Z` (Windows/Linux), `Cmd+Z` (macOS) |

The words listed under *Keywords* are hidden search terms. See
[the command palette](../COMMAND_PALLETTE.md#hidden-search-keywords).

## Implementation

- `src/main/resources/base/Plugins/Core/core/commands/undo.py` — applies the
  newest saved operation and reports failures.
- `src/main/resources/base/Plugins/Core/core/commands/tabs.py` — records closed
  tabs and reopens them through Undo.
- `src/main/resources/base/Plugins/Core/core/undo_history.py` — keeps the
  session-only operation history.
- `src/main/resources/base/Plugins/Core/core/recycle_bin.py` — finds and
  restores Windows Recycle Bin entries.
