# Windows context menu

On Windows, fman's right-click menu can include a **Windows** submenu with the
actions Explorer offers, including those of installed programs such as 7-Zip or
TortoiseGit. It is off by default.

Open the command palette and run **Toggle Windows system context menu**. The
status bar shows whether it is now on or off, and the next menu already uses
the choice. It is saved as `windows_system_context_menu` in
`%APPDATA%/fman/Local/Settings.json`; a portable fman keeps it in
`Data/Local/Settings.json` next to the program. Only `true` turns it on. After
editing the file by hand, restart fman.

## What changes

- fman's own entries stay at the top, in the same order and with the same
  shortcut keys shown. **Windows** is the last entry and is filled when you
  open it.
- fman's configured submenus appear alongside **Windows**. If you choose
  the [Colour submenu layout](functions/folder-colors.md#choose-the-menu-layout),
  open **Colour** to label the selected files or folders directly.
- While the setting is on, Windows draws the whole menu, so it does not follow
  fman's theme.
- Shift + right-click shows the additional entries that Windows hides
  otherwise.
- **Delete** in the Windows submenu skips the recycle bin when you hold Shift
  while choosing it, as in Explorer. Holding Shift only to open the menu does
  not.

## Where it appears

It works for files, folders and drives, for several selected items in one
folder, and for the empty space of a folder. Local drives and network shares
(`\\server\share`) both work, in every view mode.

fman shows its ordinary menu instead, without **Windows**, when any of the
items:

- is not a normal file or folder, for example inside an archive, on an FTP
  server or on a phone;
- is in another folder than the others;
- has a name that Windows would misread, such as one that ends with a dot or a
  space;
- is one of more than 1,000 selected items.

It never leaves out a part of the selection.

The ordinary menu keeps fman's submenus and shortcuts, including **Colour**,
also when fman falls back to it after a Windows helper failure.

## Limits

- This is the classic Windows menu ("Show more options" on Windows 11), not the
  short one that Windows 11 shows first.
- fman is a 64-bit program, so only 64-bit extensions appear.
- Some extensions rely on services that only Explorer provides. Their entries
  can be missing or behave differently.
- Actions run with the same rights as fman.

## When something goes wrong

The menu runs in a separate process, so an extension that crashes or hangs does
not take fman down.

- **Slow:** filling the submenu can take a few seconds with many extensions or
  files. When starting the menu or one step in an extension takes longer than
  about five seconds, fman ends the helper, shows its ordinary menu and, the
  first time, a message. The next right-click tries again. There is no limit
  for browsing the open menu.
- **Crash:** fman shows its ordinary menu and leaves out the Windows menu until
  you restart fman. Your setting is not changed.
- **An action that already started** has no time limit and is never repeated.
  When fman reports that an action ended unexpectedly, check the files it
  worked on.

If an action is stuck, run **Stop Windows actions** from the command palette;
the command is there only while an action runs. Stopping does not undo what was
already done and can leave files incomplete. Programs that the action started
stay open. When you quit fman while an action runs, fman asks whether to stay or
to stop the action and quit.

Turning the setting off closes an open menu, but not an action that is already
running.

## Development

The code is in `src/main/python/fman/impl/system_context_menu/`. fman starts its
own executable with `--windows-context-menu`; `main.py` then runs the helper
instead of the application.

`tools\run_tests.bat` runs all its tests. `frozen_helper_test.py` needs a
packaged fman with the current code. It uses `target/fman/fman.exe`, or the file
that the environment variable `FMAN_FROZEN_EXE` names:

1. Build with `tools\build_windows.bat`.
2. Run `tools\run_tests.bat`.

The test compares the code inside the executable with this checkout. Without a
build, or with an outdated one in `target/fman`, it is skipped and says so. A
skipped test means that the packaged menu is **unverified**, not that it works.
With `FMAN_FROZEN_EXE` set, a missing or outdated file is an error.

Qt screenshots do not show this menu, because Windows draws it in another
process. To get images of it, record demo 70 on a real desktop:

```bat
set "FMAN_NO_PAUSE=1"
cmd /c tools\demos_record.bat --demo 70 --stills-only --output <absolute folder>
```

They go to `<absolute folder>\demos\visual-windows-context-menu\`. On a locked
desktop, `native_menu_capture_test.py` can save images from a hidden one, but it
cannot show that the keyboard focus returns to fman.
[DEMOS.md](DEMOS.md#windows-context-menu) explains both ways, what each image
shows, and why the recording cannot choose a menu entry.
