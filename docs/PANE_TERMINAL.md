# Terminal in a pane

Press **Shift+F9** or run **Toggle terminal in pane** from the command palette to
replace the active pane's file list with a terminal. Repeat Shift+F9 to close
it. Typing `exit` in the shell also closes the view when the shell exits.

The embedded terminal uses PowerShell 7 (`pwsh.exe`) when it is installed, and
otherwise Command Prompt (`cmd.exe`). Command Prompt opens on the pane's folder;
for a UNC folder it uses `pushd`, which assigns a temporary drive letter so the
shell can work there.

On macOS, the terminal runs your login shell (`$SHELL`, usually zsh, started
with `-l`) in the pane's folder, so the `PATH` from your shell profile applies
even when fman was started from the Finder.

The terminal accepts normal shell input, including navigation, function and
modifier keys. Use **Ctrl+Shift+C** and **Ctrl+Shift+V** to copy and paste text
(**Cmd+C** and **Cmd+V** on macOS). On macOS, the Control key sends control
characters such as Control+C, Option types the character it shows on your
keyboard layout, and Cmd shortcuts stay with fman: **Cmd+Shift+P** opens the
palette of commands usable in a viewer (as in the text and image viewers), a
key bound to one of those runs it, and app shortcuts such as Cmd+Q keep
working.
When the shell enables bracketed paste, pasted text is wrapped in the terminal's
bracketed-paste markers. Use **Shift+Page Up**, **Shift+Page Down**, or the mouse
wheel to scroll through terminal history. Drag with the left mouse button to
select text.

With `pane_terminal_follow_cwd` enabled (the default), closing the terminal
moves the pane to the shell's current folder when it differs from the folder
where the terminal opened. The same applies when the shell exits on its own.
Set `pane_terminal_follow_cwd` to `false` in `Core Settings.json` to leave the
pane at its original folder.

PowerShell's prompt is wrapped so each prompt copies the current filesystem
location into the process working directory. fman reads that process directory
to follow folder changes; the wrapper also keeps UNC locations usable.

On Windows, the terminal uses the ConPTY API directly for a real
pseudo-terminal.
This avoids bundling `conpty.dll` and `OpenConsole.exe`, which pywinpty would
otherwise require. On macOS it uses a POSIX pseudo-terminal
(`core/pane_terminal/posix_pty.py`), the shell's controlling terminal, so
Control+C and job control work as in Terminal. The `pyte` screen parser renders terminal colors, including
256-color and truecolor output.

This is separate from **F9**, which opens an external terminal. On Windows,
F9's `terminal` setting defaults to `"auto"`, which chooses the first installed
option in this order: Windows Terminal, PowerShell 7, Windows PowerShell, and
Command Prompt. Use **Select terminal** to pin one of those choices or restore
automatic selection.
