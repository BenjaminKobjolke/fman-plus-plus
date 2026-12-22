# Find locking processes

On Windows, **Find locking processes** in the command palette shows which
programs keep the chosen local files or folders in use. It checks the selected
files, or the file under the cursor when nothing is selected. For a folder it
checks every file inside it and also reports programs whose working directory
is inside the folder.

The search runs in a progress dialog that can be canceled or minimized. When
more than 100 files would be checked, fman asks before it starts.

## Result

Each process is listed with its name, PID and reason, for example:

```
Python (PID 173596) has a file open
```

The result has two buttons:

- **End process** (**End all** when several processes are listed) ends every
  listed process. A process that is ended loses its unsaved work.
- **Close** leaves the processes running. It is the default button, so Enter
  and Esc never end a process.

When a process cannot be ended, a second message lists it under
**Could not end:**. This happens for processes running as administrator while
fman is not, and for fman itself, which is never ended even when it holds one
of the files open. A process that has already exited counts as ended.

## Limits

- Processes running as administrator are not found unless fman runs as
  administrator too.
- Open folder handles (for example an Explorer window showing the folder) are
  not reported; only open files and working directories are.
- The command is not shown on other platforms or in non-local locations.

## Deleting a locked file

When a Windows delete fails because a selected file is in use, fman runs the
same lookup and offers the same **End process** or **End all** and **Close**
buttons. This applies to both **Move to trash** and **Delete permanently**.
With several files selected, the message names the programs but does not say
which file is locked.

## Implementation

- Command: `core/commands/locking_processes.py` (`FindLockingProcesses`).
- Search and ending: `core/fs/local/lock_finder.py`. Open files come from the
  Windows Restart Manager (`rstrtmgr`), working directories and ending from
  `psutil`.
- Tests: `core/tests/commands/test_locking_processes.py`,
  `core/tests/fs/test_lock_finder.py`; run `tools\run_core_tests.bat`.
