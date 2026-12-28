# Describe changes

Use **Describe changes** to turn a plain-language request into a preview of
file renames, moves, copies and deletions. The command appears in the command
palette when you are signed in to your fman account. Start in a local folder.

## Preview and apply

1. Select the files or folders you want to change, then run **Describe changes**.
   If nothing is selected, fman asks whether to use all items visible under the
   current pane filter. Each request can include up to 100 items. For a larger
   selection, send separate requests with at most 100 items each.
2. Describe the change, for example “prefix every file name with today's date.”
   fman checks the suggestions and shows a checklist. Safe steps start checked,
   and rejected steps are disabled with a reason.
3. Untick any steps you want to leave out. To revise the suggestions, type a
   follow-up such as “use underscores instead” and choose **Refine** or press
   Enter in the refinement field. A new preview opens when the answer is ready.
4. Choose **Apply** to run the checked steps. fman checks them again first, since
   unticking one step can affect another. Use **Cancel** to close the preview
   without applying changes.

## Reuse a previous description

Previous descriptions appear below the input when you open **Describe changes**.
Type part of one or more words to narrow the list. The terms can appear in any
order, and capitalization does not matter. Press Down or Up, or click a
description to fill the input. Press Enter to submit it.

fman stores your latest 20 distinct descriptions in your local
`Core Settings.json` under `describe_changes_history`, with the most recent
first. A submitted description is saved even if the request fails. In
incognito mode, you can still use previously saved descriptions. New
submissions in that mode are never added to the list.

## What goes to the AI service

fman sends your description and the current local time. Each selected item
contributes its name, whether it is a folder, its file size if available, and
its modification date and time if available. The request also includes the
current folder's name and the other pane's folder name when it shows a local
folder. File contents and full paths stay on your computer. When you refine a
request, fman sends the follow-up text for the same request. The AI sees its
earlier answer without fman sending the file list again.

## How fman checks suggestions

- Every source must match a name from the selection. A rename can only change
  the name in place. Copies and moves can go into a subfolder or to the other
  pane when it shows a local folder.
- Targets must stay inside the chosen folder. fman rejects absolute paths,
  `..`, and invalid names such as Windows device names on Windows. A folder
  cannot be moved or copied into itself.
- fman skips conflicting targets and checks for existing files again before
  writing. A move can use a name that another move in the same batch frees,
  for example when two files swap names.
- A confirmed deletion sends the item to the Recycle Bin on Windows or the
  Trash on macOS and Linux.

## Undo

fman applies copies first, then renames and moves, then deletions. For a batch
with all three groups, run **Undo** up to three times. The first step restores
deleted items from the Recycle Bin or Trash, the second reverses moves and
renames, and the third removes the new copies. If a batch stops partway through,
Undo is available for transfers that already ran. Folders created to hold a
copy or move stay after Undo.

On Linux, use the system Trash to restore deleted items. fman's Undo supports
restoring from the Recycle Bin on Windows and from the Trash on macOS.
