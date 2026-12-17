# Copy and Move

How fman's built-in Copy (F5) and Move (F6) find the files to transfer and
transfer them, why the two run at the same time, and how a file system such as
FTP gets several files transferred at once.

Both commands are `FileTreeOperation` subclasses (`CopyFiles`, `MoveFiles`) in
`src/main/resources/base/Plugins/Core/core/fileoperations.py`; the tree
gathering methods are in `core/file_tree_gathering.py`. The robocopy variants
are separate and described in [ROBOCOPY.md](ROBOCOPY.md).

Core copy and move progress dialogs can be minimized with `–` and restored
from their status bar icon. With the keyboard, Shift+Tab moves to `–` and
Space presses it. See [Status bar](STATUSBAR.md#minimized-windows).

Tab reaches an open progress dialog that does not block the window. From the
last visible pane, or from the only pane in single-pane mode, Tab focuses the
dialog instead of going back to the first pane. Tab in the dialog goes to the
next open tool window, if there is one, then to the first visible pane, and
Shift+Tab moves between its buttons. Search windows that plugins open with
`show_quicksearch_window` are part of the same cycle. Without such a window,
Tab only switches panes. A dialog that blocks the window
(`keeps_focus`) already has the focus and is not part of this cycle.
`SwitchPanes` in `core/commands/pane_view.py` calls
`MainWindow.focus_next_tool_window()`. The way back is
`ProgressDialog.focusNextPrevChild()`, which calls
`MainWindow.focus_after_tool_window()`.

## Drag and drop

On Windows, dragging files within the same drive moves them; dragging to another
drive or network share copies them. Hold Ctrl to copy or Shift to move, and the
cursor shows the action that will happen. Dropping files out of an archive always
copies them.

## Transfer queue

Copy and Move run through one global transfer queue by default. A transfer
starts after the one ahead of it finishes, including copies and moves started
by drag-and-drop or clipboard paste. The setting is `queue_transfers` in
`Core Settings.json`; use **Toggle transfer queue** in the command palette to
switch queueing off or back on. Changing the setting affects transfers started
after the change. Transfers already waiting remain in the queue.

When transfers are waiting, a status bar icon opens the queue window. The
**Show transfer queue** command opens the same window. It lists the running
transfer first and the waiting transfers after it. The running transfer is the
head of the queue and cannot be moved or removed there; cancel it from its
progress dialog. Waiting transfers can be moved up or down, or removed before
they start. A transfer that has to wait also shows a **Transfer queued: …**
status message briefly. Symlink, Delete, Pack, Rename and Undo do not use this
queue.

Copy and Move take their destination snapshot for Undo only when their turn
starts. This keeps a destination created by an earlier queued transfer from
being recorded as a new file by the next transfer.

After a complete Copy or Move, the status bar reports the number of selected
top-level entries and the elapsed time, for example **“Copied 1,002 files in
1.3 s”** or **“Moved 3 folders in 0.4 s”**. A selected folder counts once,
regardless of how many items it contains. The timer starts when the transfer
reaches the head of the queue, after the destination prompt, and the message
stays visible for eight seconds. Skipped, canceled, failed, or rolled-back
transfers do not show a success message. Shell-elevated transfers keep their
existing notifications because fman cannot verify their final outcome.

## Two threads: gathering and transferring

Copying a folder means walking the tree first: which files are there, does the
destination already hold one of them, how big is each. On a local drive that
is quick. On a remote file system, an FTP server for example, every folder
costs a round trip, and a large tree can take minutes to walk.

fman used to finish that walk before transferring anything. The progress
dialog sat on "Gathering files..." and then "Preparing to copy N files" while
nothing moved.

Now the walk runs on its own thread and transfers start as soon as the first
file is found:

```
gathering thread                       transferring thread
----------------                       -------------------
_gather_files()                        _run_gathered_tasks()
  checks, makedirs(destination)          queue.get() ──► run task
  per source: prepare_copy(...) ──►      queue.get() ──► run task
    overwrite prompt if needed  queue    ...
  ...                                    _DONE ──► finished
  queue.put(_DONE)
```

- **The gathering thread** (`_gather_in_background`) runs the same
  `_gather_files()` as before. `_enqueue(...)` puts each task on a `Queue` the
  moment the file system yields it, instead of collecting them in a list.
- **The transferring thread** is the command's own worker thread. It takes
  tasks off the queue and runs them. A failed transfer task is recorded and
  the worker continues with the next task.
- **`_DONE`** always ends the queue, however the gathering stopped: done,
  canceled, aborted or crashed. An exception raised while gathering is stored
  and raised again once the transfers have ended.

## Details that follow from it

- **The progress bar total grows.** Nobody knows the total size while the walk
  is still running, so each task's size is added to the total when it starts.
  The bar still ends at 100%.
- **One listing per merged folder.** When the destination folder already
  exists on a file system other than `file://`, the walk lists it once and
  answers "is this name taken?" from that listing, instead of one `exists`
  round trip per file. Otherwise the workers idle while the walk waits for the
  server. A name that differs only in case still asks `exists`. The listing is
  cached like a pane's, so a file someone else added since is not seen.
- **One task of look-ahead.** Before running a task, the transferring thread
  waits until the queue holds its next item, without taking it. That is how
  it knows when the queue has no next task. Transfer failures no longer use
  this look-ahead to decide whether to show a prompt.
- **One prompt at a time.** Overwrite prompts and errors found while walking
  the tree come from the gathering thread. `_alert_lock` prevents a second
  modal dialog from opening inside the first one's event loop.
- **Stopping.** Cancel is seen by both threads. An aborted walk or cancellation
  prevents the transfer retry prompt; the transferring thread waits for the
  gathering thread before it returns.
- **Abort on an overwrite prompt** stops the queued tasks that have not started
  yet. Files transferred before that point stay transferred.

## Transfer failures

A file that fails while its transfer task is running does not open a dialog in
the middle of the operation. Its name and reason are collected while the
workers continue with other files. After the walk and all workers finish, Core
shows one prompt listing the failed files and asks whether to retry them. Yes
runs those tasks one by one; any tasks that fail again are offered in another
prompt. Errors found while walking the tree still use their existing
continue/abort prompt.

For a move, a file that fails and is not successfully retried stays at its
source. Other completed moves stay at their destinations. Canceling the move,
aborting an overwrite prompt, or an aborted walk still rolls back completed
local moves.

## Overwrite prompts

When a file destination already exists, Copy and Move show its size and modified
date beside the incoming file's values. On local `.exe` and `.dll` files on
Windows, the dialog also shows available program versions. It marks the newer
date with `(newer)` and the larger size with `(larger)`; equal values are not
marked. Missing or unreadable details are left blank.

The dialog keeps its choices in four rows: **Overwrite** and **Overwrite all**;
**Rename** and **Keep both**; **Keep both all** and **Skip all**; then **Skip**
and **Abort**. Overwrite is the default choice.

**Rename** keeps both files and asks for a name you choose. **Keep both** keeps
both files and automatically gives the incoming file the next available
numbered name, such as `report (2).txt`. **Keep both all** applies that automatic
naming to later file conflicts in the same operation. Existing files and names
already selected during the operation count as taken, so fman tries the next
number until it finds a free name. Folder conflicts continue to merge their
contents without prompting. Undo also tracks renamed top-level files, so
undoing a copy or move removes the renamed destination.

## When a move stops halfway

Core automatically moves completed local files back to their original
locations when you cancel a move, choose Abort on an overwrite prompt, an
aborted walk or an unexpected error stops the operation. A transfer failure
does not roll back other files: the failed file remains at its source and
successful moves stay at the destination unless you cancel or the walk aborts.
If a source location has been filled again before rollback reaches it, Core
leaves that moved file at the destination and reports the paths it could not
restore. The alert lists up to ten paths and gives the count of any remaining
ones. A destination file replaced with your approval cannot be recovered by
rolling the moved file back.

This rollback applies to local file-system moves. Plugin file systems can opt
in by marking their move tasks with the same rollback data; other plugins and
moves run in an elevated process do not roll back. When a local move does roll
back, it removes only empty folders created under its new destination, and
keeps pre-existing folders and any files another process placed there.

Local copies and moves that copy across drives write regular files to a
temporary `.fman-partial` name beside the destination, then publish the final
name only after the copy and metadata update succeed. A failed or canceled copy
removes the temporary file and preserves any old destination file until that
publish. Ordinary symlinks keep their existing handling. WSL links to Linux-only paths
are copied as identical links without administrator rights, but their timestamps
are not preserved. A destination that cannot store reparse points (FAT, exFAT,
or some network shares) is listed in the end-of-operation retry prompt while
the rest of the copy continues.

Before a local file is moved across drives or replaces an existing copy
destination, Core checks whether another program has it open. This happens
right before each file so large folder operations do not need a slow up-front
scan. The check is on by default on Windows; use the **Toggle locked file
check** command to turn it off or back on. Its setting key is
`check_locked_files` in `Core Settings.json`. Other platforms skip the check.

Use **Toggle folder tree** (Alt+F10) to replace one pane's file list with a
folder-only tree, with the current folder expanded when it opens. Right and
Left expand or collapse folders, Tab and Shift+Tab switch panes, Enter opens
the selected folder in the other pane, and Esc restores the file list. Dragging
onto a tree folder follows the same [drag-and-drop behavior](#drag-and-drop).
**Toggle tree follows
cursor** makes the other pane follow the selection after a short pause. It is
off by default; `tree_follow_cursor` in `Core Settings.json` controls the
default. Connector lines between each folder and its subfolders show the
nesting. They are on by default; **Toggle folder tree lines** switches them,
`folder_tree_lines` in `Core Settings.json` keeps the choice, and the theme
token `pane_tree_line` sets their color. **Set folder tree root here** saves
the current folder, or the tree's highlighted folder while the tree is open,
as `tree_root` in `Core Settings.json`. The tree then starts at that folder
whenever the pane is inside it, and shows the whole drive as before when the
pane is elsewhere. **Reset folder tree root** removes the key and brings back
the whole drive tree.

On Windows, after you choose to overwrite an existing read-only file, Core asks
whether to replace it anyway. Choose **Yes**, **Yes to all**, **No**, or
**Abort**; the default is **No**. The question is enabled by default. Use
**Toggle read-only replace question** in the command palette to switch it off
or back on; the setting is `ask_before_replacing_read_only` in
`Core Settings.json`. The replacement takes the incoming file's attributes, so
it is read-only only when the source file is read-only.

Overwrite details are shown by default. Set `show_overwrite_details` in
`Core Settings.json` to `false` to show only the overwrite question and buttons;
use the **Toggle overwrite details** command in the command palette to switch
details off or back on.

## Selection after a copy

When Copy is started from the source pane's selection, each top-level item is
deselected after all of its transfer tasks succeed. A folder stays selected
when any file inside it is skipped, fails, is canceled or is not reached; the
same applies to individual files that do not arrive. This is enabled by
default. Use **Toggle deselect after copy** to switch it off or back on; the
setting is `deselect_after_transfer` in `Core Settings.json`.

Drag-and-drop, clipboard paste and elevated copies leave pane selection alone.
Moves need no selection update: successful items leave the source pane, while
items restored after a stopped move remain unselected as before.

## Confirmation prompts

Copy, Move, Move to trash and Delete permanently each ask for confirmation by
default. Their settings in `Core Settings.json` are `confirm_copy`,
`confirm_move`, `confirm_move_to_trash` and `confirm_delete_permanently`; each
defaults to `true`. Use **Toggle copy confirmation**, **Toggle move
confirmation**, **Toggle move to trash confirmation** or **Toggle delete
permanently confirmation** in the command palette to switch the matching
question off or back on.

When the Copy or Move question is off, the operation uses the other pane's
folder and keeps each original name. Drag-and-drop follows these same Copy and
Move settings. Empty selections and copying or moving a folder into itself are
still refused, and the overwrite question still appears for an existing file.
Symlink always asks. Turning off Move to trash confirmation also applies when
undoing a copy, which moves the copied files to the recycle bin; deleting
permanently has its own setting.

## Parallel workers

A file system can ask for several transferring threads: Copy and Move ask
`fman.fs.get_parallel_transfers(src, dest)`, which takes the larger answer of
the source and destination file system. The base `FileSystem` answers 1. The
FTP plugin answers 3 between FTP and this machine, so downloads and uploads run
three files at once, each on its own connection. Its moves go file by file:
each source file is deleted right after its own copy, and an emptied source
folder last.

The progress dialog shows the worker count and, when available, the total
connection count for the source and destination servers. It asks a server only
once when both URLs point to it, and shows `Threads: N` alone when every
connection count is unknown.

Copy and Move also show the recent average transfer speed below the progress
text. While files are still being gathered, the time estimate says
`estimating`; it changes to an approximate remaining time after gathering
finishes and the total size is known. Transfers waiting in the queue have no
speed line because they have not started.

`TransferWorkers` (`core/transfer_workers.py`) runs the queue:

- **One worker runs on the command's thread**, exactly as before. Several
  run on threads of their own, and the progress dialog lists them: one line
  per worker with its file and percentage, and `−` / `+` buttons
  (`Task.show_workers(...)`, drawn by `fman/impl/workers_label.py`).
- **`+`** starts another worker, up to 10. **`−`** marks the newest worker
  retiring: it finishes its active file and then stops. A worker that was
  waiting for a file runs the one it gets, then stops. At least one worker
  always stays.
- **`_DONE` stays in the queue.** A worker that draws it puts it back, so
  every worker sees it.
- **The look-ahead does not take the next task**, since another worker may
  run it. With several workers, "last" means nothing more is queued yet. If
  several workers wait on the queue, one `put(...)` wakes only one of them, so
  a worker that wakes passes the wakeup on.
- **Progress is added, not set.** `ChildProgressDialog` sets the parent's
  progress absolutely, which parallel tasks would overwrite. Each task runs
  with a `WorkerProgress` that adds its change instead, under
  `_progress_lock`. The GUI thread never takes that lock, because
  `set_size(...)` waits for the GUI thread while holding it.
- **An Abort or an error in one worker stops all of them** before their next
  task, and also stops the walk, which the other workers would otherwise wait
  for.
- **Order where it matters.** Queue order alone means nothing to N workers, so
  two `Task` flags restore it:
  - `blocks_later_tasks`, set on "Creating a folder": later tasks, such as the
    files that go into the folder, do not start until it is done.
  - `waits_for_earlier_tasks`, set on "Deleting an emptied folder" (plugin and
    `MoveFiles._postprocess_directory`): the task starts once every earlier
    task is done. It also blocks later tasks.

  `_take()` numbers each task while the queue is still locked, so the numbers
  follow the queue's order however the workers race. A task then waits only
  for unfinished earlier numbers. A barrier task waits for all of them, any
  other task only for the blocking ones.

## What a file system plugin has to do

Streaming only helps if `prepare_copy(...)` hands tasks out one at a time. Return
a generator, not a list:

```python
def prepare_copy(self, src_url, dst_url):
	# Raise here, not on the first iteration: fman tries the other file
	# system only when this call itself raises UnsupportedOperation.
	if not self._can_copy(src_url, dst_url):
		raise UnsupportedOperation
	return self._prepare_copy(src_url, dst_url)

def _prepare_copy(self, src_url, dst_url):
	if not self.is_dir(src_url):
		yield CopyFile(...)
		return
	yield Task('Creating ...', fn=self.mkdir, ...)
	for name in self.iterdir(src_url):
		yield from self._prepare_copy(join(src_url, name), join(dst_url, name))
```

`LocalFileSystem` (`core/fs/local/__init__.py`) uses the transfer methods in
`core/fs/local/transfers.py`; the FTP plugin also works this way. A plugin that
returns a list still works, just without streaming for that folder. The same
goes for `prepare_move(...)`.

To have its transfers run on several workers, a plugin also:

- returns more than 1 from `get_parallel_transfers(src_url, dst_url)`;
- may return its open connections from `get_connection_count(path)`;
- marks a task that later tasks depend on, typically creating a folder, with
  `task.blocks_later_tasks = True`;
- marks a task that depends on all earlier ones, typically deleting a folder a
  move has emptied, with `task.waits_for_earlier_tasks = True`.

Everything else may run in any order, so a move should yield one task per
file (copy, then delete that source file) rather than one task for the whole
tree. The FTP plugin's `_prepare_move` does exactly that:

```python
def _prepare_move(self, src_url, dst_url):
	if not fs.is_dir(src_url):
		yield _Sequence('Moving ...', [copy_task, delete_source_task])
		return
	yield self._prepare_mkdir(dst_url)          # blocks_later_tasks
	for name in fs.iterdir(src_url):
		yield from self._prepare_move(join(src_url, name), join(dst_url, name))
	yield delete_if_empty_task                  # waits_for_earlier_tasks
```

Both flags are class attributes of `fman.Task`, set on the instance, so the
plugin still loads in an fman without them. Such an fman runs one worker, and
there the queue order is enough.

`prepare_copy(...)` is now called from the gathering thread, and the tasks run
on other threads. A plugin that keeps connections per thread opens one for the
walk and one per worker. The FTP plugin does this, so a server that limits
connections per IP may refuse some. The user can press `−` in the progress
dialog.

Core gathers compatible transfers after resolving destination conflicts, then
prepares them in batches. A file system can implement
`prepare_copy_batch(transfers)` or `prepare_move_batch(transfers)` to prepare a
group together. Each `transfers` item is a `(src_url, dst_url)` pair. By
default, the `FileSystem` batch hooks call the existing single-item
`prepare_copy(...)` or `prepare_move(...)` hook for each pair, preserving
compatibility with plugins that do not implement batch operations. The
`MotherFileSystem` keeps routing each pair to its owning file system and uses
the existing streamed fallback for transfers across file systems when needed.
See [Batch file transfers](PLUGINS_API.md#batch-file-transfers) for the plugin
API.

## Streaming fallback with `open()`

When the source and destination file systems both decline a native copy or move
with `UnsupportedOperation` or `NotImplementedError`, fman can copy the files
through binary streams. It uses this fallback only when both file systems
implement `open(path, mode)`; for a move, the source must also implement
`delete(path)`. A move copies each file first and deletes that source file only
after the copy succeeds. Existing native transfer methods keep priority.

Implement `open(path, mode)` for `'rb'` and `'wb'`. The path has no URL scheme,
as with the other `FileSystem` methods. Return a context manager that reads or
writes bytes; the public `fman.fs.open(...)` function handles text encoding.
The copy task reads and writes 16 KiB chunks. A file system may implement
`size_bytes(path)` to give the progress dialog an initial size estimate; when
the size is unavailable or unknown, the transfer still works and progress is
updated as bytes arrive. Cancel is checked between chunks. If reading,
writing, or cancellation fails after the destination was opened, fman makes a
best-effort attempt to delete the partial destination. The source remains in
place unless its copy completed successfully.

Native copy and move methods continue to handle cases they support, so this
fallback is for cross-file-system combinations that neither side can handle
directly. See [Opening files](PLUGINS_API.md#opening-files) for the public API
and plugin contract.

## Tests

`core/tests/test_fileoperations.py` covers overwrite and error prompts, abort
and move-to-self. `core/tests/test_parallel_transfers.py` contains
`StreamingTransferTest` and `ParallelTransferTest`. `StreamingTransferTest`
checks that a transfer starts while gathering is still running: its file
system's `iterdir(...)` waits until a copy has started, and gives up after
5 seconds, so a sequential version fails the test instead of hanging the run.
`ParallelTransferTest` does the same for workers: each copy or move waits until
all of them have started. It also checks that Move's emptied-folder task waits
for the earlier tasks.
`core/tests/test_transfer_workers.py` covers adding, removing, aborting,
errors, and the two ordering flags. A barrier task starts only after the
earlier tasks end. A blocking task starts without waiting for earlier ones,
but holds back the later ones.

`core/tests/test_transfer_completion.py` covers per-item completion across
parallel tasks and skipped or failed work.

`fman_unittest.impl.plugins.test_stream_transfer` covers the stream-based
cross-file-system copy and move fallback.

The FTP plugin's side is checked by its own scripts, without fman running:
`test_copy_single_dialog.py` covers the per-file move tasks, the flags, the
folder delete that keeps a non-empty folder, and `get_parallel_transfers`.

```bash
powershell -Command "cd 'D:\GIT\BenjaminKobjolke\fman'; cmd /c '.\tools\run_core_tests.bat'"
```

The worker rows and buttons are tested in
`fman_unittest/impl/progress_dialog_test.py`, via
`tools\run_progress_dialog_tests.bat`.
