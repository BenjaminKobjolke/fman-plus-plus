# Recording demos

fman can record animated demos (GIF/MP4 + PNG stills) of its UI with the
[automated-application-screenshots](https://github.com/BenjaminKobjolke/automated-application-screenshots)
tool. The recorded demos are shown in the [README](../README.md#see-it-work).

Recording the feature tour end to end is six commands (see
[Recording checklist](#recording-checklist)); the rest of this document is what
you need when a step doesn't do what you scripted.

Everything that used to live in a folder of build scripts — joining the tour,
burning the captions, encoding the GIFs — is now the recording tool's
`--compose` flag, driven by the `compose` section of
`tools/create_media/fman.json`. This page covers what is specific to fman; the
generic half is in the tool's
[CONFIG.md](https://github.com/BenjaminKobjolke/automated-application-screenshots/blob/main/docs/CONFIG.md),
[DEMO_COOKBOOK.md](https://github.com/BenjaminKobjolke/automated-application-screenshots/blob/main/docs/DEMO_COOKBOOK.md)
and
[RECORDING_ENVIRONMENT.md](https://github.com/BenjaminKobjolke/automated-application-screenshots/blob/main/docs/RECORDING_ENVIRONMENT.md).

## How it works

In demo mode fman plays a scripted sequence of UI actions and reports events
over a socket so the tool can capture the window. The wiring:

- `src/main/python/fman/impl/demo_scripts.py` — the `DEMOS` registry, one
  `DemoScript` per recordable demo: the overview demo and the themes builder.
- `src/main/python/fman/impl/demo_scripts_features.py` — the `feature-*` clips,
  merged into `DEMOS` the same way as the tour chapters below.
- `src/main/python/fman/impl/demo_scripts_listing.py` — the focused `listing`
  stills, merged into `DEMOS` by `demo_scripts.py`.
- `src/main/python/fman/impl/demo_scripts_properties.py` — the focused native
  Windows Properties stills, merged into `DEMOS` by `demo_scripts.py`.
- `src/main/python/fman/impl/demo_scripts_file_mention.py` — focused @ file
  search exclusion stills, merged into `DEMOS` by `demo_scripts.py`.
- `src/main/python/fman/impl/demo_scripts_drop.py` — focused plugin drop-claim
  stills, merged into `DEMOS` by `demo_scripts.py`.
- `src/main/python/fman/impl/demo_scripts_terminal.py` — the focused UNC and
  pane-terminal demos, merged into `DEMOS` by `demo_scripts.py`.
- `src/main/python/fman/impl/demo_scripts_visual_validation.py` — focused stills
  for multiword Go To suggestions, active ZIP extraction progress, saving
  settings after a shipped nested default is added, and the Core plugin-info
  dialog with short and long descriptions.
- `src/main/python/fman/impl/demo_scripts_window_glass.py` — focused stills of
  the real window-glass transparency warning in Dark and Windows 11 Light.
- `src/main/python/fman/impl/demo_scripts_theme_guide.py` — focused stills of
  the generated theme guide files and a copied theme's glass setting.
- `src/main/python/fman/impl/demo_scripts_system_context_menu.py` — focused
  stills of the optional Windows context menu, recorded by
  `demo_system_context_menu.py`.
- `src/main/python/fman/impl/demo_scripts_typing_delay.py` — focused stills
  for the file and content search popups and the pane's live filter.
- `src/main/python/fman/impl/demo_terminal_windows.py` — tracks, raises and closes
  console windows opened by the terminal demo.
- `src/main/python/fman/impl/demo_scripts_column_toggle.py` — plugin column
  visibility stills, merged into `DEMOS` by `demo_scripts.py`.
- `src/main/python/fman/impl/demo_drop.py` — the demo-only step that sends a
  file drop through the pane widget's normal drop handler.
- `src/main/python/fman/impl/demo_scripts_tour.py` — the `tour-*` chapters,
  merged into `DEMOS` by `demo_scripts.py`. Split out to keep both files
  under the project's 300-line limit.
- `src/main/python/fman/impl/demo.py` — the PyQt5 demo player that turns those
  scripts into key events.
- `src/main/python/fman/impl/application_context.py` — `run()` enters demo mode
  when `--automation-demo` is on the command line (`_run_demo()`), and skips the
  splash/tutorial and single-instance handoff so the recording is clean. Valid
  demo startup also runs the normal theme-guide writer before plugins load, so
  demo panes can show generated files from their isolated profile.
- `tools/create_media/fman.json` — the tool-side config. Two halves: `demos`
  (the 1920x1080 window size, formats, which `group` a demo belongs to, the tour
  captions, and `scale_to_window_size`) and `compose` (what gets built out of
  the recordings afterwards). The recorder's
  [`scale_to_window_size` setting](https://github.com/BenjaminKobjolke/automated-application-screenshots/blob/main/docs/CONFIG.md#scale_to_window_size-boolean-default-false-demo-mode-launch-only)
  caps desktop stills and video frames at the configured window dimensions.
- `tools/create_media/run_fman_demo.bat` — launcher the tool starts per run.
- `tools/create_media/demo_Theme_default.css` — Core font sizes at 1.5x, seeded
  into every demo profile except ids 8, 9, 10 and 21.
- `tools/create_media/demo_Theme.css` — larger font sizes for standalone clips,
  seeded for ids 8, 9, 10 and 21.
- `tools/demos_record.bat` — one command that drives recording **and**
  composing; every argument passes straight through to the tool.
- `tools/demos_build_tour.bat` — the join step on its own, for double-clicking:
  a one-line wrapper for `demos_record.bat --compose tour`. Recording does not
  compose, and with no argument `demos_record.bat` records everything and builds
  nothing — this is the second half.

The four artifacts the README shows are the four entries in `fman.json`'s
`compose` array, built with `--compose`:

| compose step | reads | writes |
|---|---|---|
| `tour` | every demo with `"group": "tour"`, in id order | `media/demos/tour/feature-tour.mp4` |
| `stills_gif` | the `themes` demo's PNGs | `media/demos/themes/themes.gif` |
| `mp4_gif` | every demo with `"group": "feature"` | `media/demos/features/<short>.gif` |
| `mp4_gif` | every demo with `"group": "plugin"` | `media/demos/plugins/<short>.gif` |

`<short>` is the demo name without its group prefix, so `feature-goto` writes
`goto.gif`. The plugin step carries its own tighter encoder settings — see
[DEMOS_PLUGINS.md](DEMOS_PLUGINS.md).

fman renders each `Screenshot` still itself with Qt and sends it in the
`screenshot` event as a base64 `png` field. The tool still grabs the window
region with pyautogui for GIF/MP4 frames. The `themes` and `dialogs` stills-only
demos therefore work on a locked or disconnected desktop when the tool supports
uploaded stills; an older tool ignores the field and captures the desktop as
before. A plain `ScreenStill` names fman's current native window handle. The
recorder tries `PrintWindow`, then falls back to the matching screen region;
that fallback needs a visible, rendered desktop. A zero-sized window rectangle
can also result from an invalid or stale handle and does not alone identify a
locked or disconnected desktop.

Demo 35 opens the left pane through the loopback UNC admin share, presses F9,
and captures the new console window by its handle. The terminal steps raise and
close that window. If Windows Terminal reuses an existing window by opening a
tab, no new top-level console window is available to capture, so the demo
intentionally fails instead of capturing an unrelated window.

Demo 9, `feature-tail`, uploads three Qt stills: `tail-initial` shows the
seeded log at its end, `tail-open-writer-flushed` shows a distinctive appended
line while the demo still owns the open, flushed writer handle, and
`tail-recreated` shows distinct content after the log was deleted and recreated
without reopening the viewer. The launcher seeds 40 deterministic lines so the
initial position has a visible scrollbar. The asynchronous demo step checks the
mounted viewer's displayed text and end position, keeps the deleted path absent
for more than one 500 ms polling interval, and closes its writer and timers on
success, failure or application shutdown. Record just these stills with
`cmd /c tools\demos_record.bat --demo 9 --stills-only --output <folder>`; the
PNG files go in `<folder>\demos\feature-tail\`.

The stills are image evidence. The open-handle check and the viewer text checks
are runtime evidence from the recording; none of them measures a 500 ms refresh
guarantee. The polling interval and Core watcher tests cover that timing
behavior. Because these are Qt uploads, still capture does not require native
desktop screenshot capture; video frames still use the desktop recorder.

Demo 59, `visual-pane-terminal`, captures four Qt stills: the active file pane
before opening the terminal, the real shell prompt after Shift+F9, the prompt
and `FMAN-PANE-OUTPUT` after running an echo command, and the restored file list
after Shift+F9 closes the terminal. Record it with
`cmd /c tools\demos_record.bat --demo 59 --stills-only --output <folder>`;
the PNGs go in `<folder>\demos\visual-pane-terminal\`. These uploaded window
stills show the embedded terminal and file-list restoration, but cannot establish
that no other desktop window opened or verify frozen-app behavior; those checks
remain part of #20499.

A `ScreenStill` that targets a child window (`ExpectChildWindow`) uses that
child's HWND instead of fman's current window. The child is brought to the
front only when Windows allows it. The recorder tries `PrintWindow` before its
screen-region fallback, so successful native capture does not guarantee that
every desktop effect is visible.

### Panes and the demo profile

Demo 1 reads the committed `examples/left_pane` (images + a video) and
`examples/right_pane` (text/markdown). The tour chapters create, rename, move
and pack files, so `run_fman_demo.bat` gives every id ≥ 3 its own scratch
fixtures, wiped and re-seeded on each run:

| path | contents |
|------|----------|
| `D:\fman-demo\<id>-left` | both example folders merged — 11 images/video + 6 text files |
| `D:\fman-demo\<id>-right` | empty |
| `%TEMP%\fman-demo-profile` | the throwaway fman data directory |

The scratch folders are not in `%TEMP%` because that path holds the Windows
user name, and the Move, Copy and Pack prompts show the scratch path on camera.
Set `FMAN_DEMO_SCRATCH` to use another base folder. If the base cannot be
created, the launcher stops with an error instead of recording empty panes.

Some ids get extra seeding on top of that shared copy, because their feature
cannot be shown without it:

- Demo 56 (`visual-plugin-binding-conflicts`) seeds only a demo command. That
  command builds a ZIP from the committed `BindingConflictSample` files and
  installs it through Core's real extraction and shortcut review flow inside
  `%TEMP%\fman-demo-profile`; the sample is never present during startup plugin
  scanning. This is different from demo 48, which only shows plugin information.
  The application command registry invokes commands on a worker thread, so the
  conflict checklist must marshal its complete Qt interaction to the GUI thread.
  The baseline capture stopped at the first off-thread dialog. With that
  interaction marshalled, the production theme command now reaches Windows 11
  Light and the second checklist in the fresh capture.

  Record it with `cmd /c tools\demos_record.bat --demo 56 --stills-only
  --output tickets\20062\visual\captured`.
  Its Qt stills are `plugin-binding-conflicts-checked-dark`,
  `plugin-binding-conflicts-space-unticked-dark`,
  `plugin-binding-conflicts-cancelled-dark`, and the corresponding three
  `-light` stills. In each theme, checked and unticked stills must show the real
  checklist: the explanation, Space and F1, both current and proposed command
  names, both rows checked initially, only Space unticked in the second still,
  and readable text plus OK/Cancel controls. Confirm Windows 11 Light from the
  actual presentation and isolated theme setting, not the filename. A cancelled
  still shows the themed main window after the dialog is dismissed. These images
  establish presentation and dismissal only; they do not establish persistence,
  accepted installation, or runtime shortcut dispatch. Those belong to #20037
  and source task #3022.
- Demo 57 (`visual-plugin-updates`) seeds the same disposable catalog plugins
  used by the desktop UI driver into the throwaway recording profile. It captures
  the real Install plugin picker and Check for plugin updates prompt in Dark and
  Windows 11 Light. The outdated fixture starts installed at `v1.0.0` with
  `v2.0.0` latest; the current fixture is installed and latest at `v2.0.0`.
  Core's local catalog and release archives are enabled only for this demo, and
  startup update checking stays off. The palette is widened in the isolated
  profile so the fixture names and version hints fit together. Each prompt is
  declined, and rerunning the seeder restores the initial fixture versions.
  Record with
  `cmd /c tools\demos_record.bat --demo 57 --stills-only --output <folder>`;
  the PNGs are written to
  `<folder>\demos\visual-plugin-updates\` as
  `plugin-update-picker-dark`, `plugin-update-prompt-dark`,
  `plugin-update-picker-light` and `plugin-update-prompt-light`.
  This focused demo differs from demo 48, which shows plugin descriptions, and
  demo 56, which reviews key-binding conflicts. These images judge visible
  names, version hints, update markers and confirmation controls; they do not
  establish live-host availability, accepted updates or restart persistence.

| id | extra |
|----|-------|
| 8 | `projects\alpha`, `projects\beta` and `reports` in the left folder, plus a 5-entry `Visited Paths.json` in the demo profile — see [Chapter 8 records a suggestion list](#chapter-8-records-a-suggestion-list---check-it) |
| 9 | `service.log` in the left folder with 40 deterministic seed lines; demo 9 owns the later open-writer and delete/recreate phases |
| 10 | the MatrixRain plugin copied in from `%APPDATA%`, and the example text files in the *right* folder too — see [DEMOS_PLUGINS.md](DEMOS_PLUGINS.md) |
| 16 | the DemoAccount fake-account plugin in `Plugins\User` |
| 73 | DemoAccount in a fresh profile for manual sync |
| 74 | DemoAccount and seeded description history in a fresh profile |
| 24 | a `Viewer Key Bindings.json` binding Ctrl+J to `viewer_next_file` in the demo profile's Settings plugin |
| 27 | the right pane starts at `network://localhost/<drive>$/<path>` when the matching Windows admin share is reachable; otherwise it stays local |
| 35 | the left pane starts at `network://localhost/<drive>$/<path>` through the matching Windows admin share; recording stops if it is unreachable |
| 38 | a `fman\plugins` candidate and matching `Visited Paths.json` entries for the multiword Go To suggestion |
| 39 | `0-archive-progress.zip` containing `dummy.mp4` and 4,000 small files inside one folder, so extraction lasts long enough to capture |
| 28 | a `build` folder with `output.log` in the left folder for the @ file search exclusion commands |
| 29 | `a-claimed-by-plugin.txt` and `a-copied-by-core.txt` in the left folder, plus the `DemoDropClaim` plugin in `Plugins\User` |
| 30 | an `old.zip` folder holding `inner.zip` in the left folder; `deep.zip` (one entry four folders deep, no folder entries) and `file2`, `file10`, `file999999`, `file1000000` in the right folder |
| 32 | an `after-restart` folder in the left folder, plus the `DemoColumnToggle` plugin in `Plugins\User` |
| 34 | the `DemoNarrowColumns` plugin in `Plugins\User`, which adds fixed Permissions, Owner and Group values |

Every run sets `FMAN_DATA_DIRECTORY` to that profile and wipes its `Plugins`
folder. It also sets `PYTHON_KEYRING_BACKEND` to the null keyring, so recordings
start signed out and never read real account credentials. Recording against
your own profile would load your third-party plugins,
whose key bindings are prepended (so they beat Core's: `ArrowNavigation` takes
Left/Right, `fman-flatview` takes `Ctrl+F2`) and whose commands change what a
typed palette query resolves to — `compare`, for instance, stops meaning
`Compare directories`. It would also write viewer zoom and volume back into
your settings, so a second recording wouldn't match the first. Redirecting
`APPDATA` would isolate the same things, but that is also where `pip --user`
installs PyQt5 and fbs_runtime, hence fman's own override.

Two things are deliberately copied *in* from your real profile, because they
change how a recording looks rather than how it behaves:

- `Local\Settings.json` — your theme. Without it every demo records in the
  default Monokai. The `window_opacity` in that file has no effect: demo mode
  pins `DEMO_OPACITY` (`demo_scripts.py`) so every chapter starts at the same
  known value, whatever your profile or a previous take says. That value is
  fully opaque, because a translucent window makes the text hard to read on
  the website.
- `%APPDATA%\fman\Themes` — mirrored so a *custom* theme resolves instead of
  silently falling back to the default.

For the tour chapters (ids 3-7) the launcher sets
`"pane_location_bars_visible": false` in the demo profile's
`Local\Settings.json`; this hides the full folder path above each pane. Other
demos keep the path line, which reads `D:\fman-demo\…` and holds no user name.

Every demo gets one thing seeded that no profile of yours supplies:
`Plugins\User\DemoFont\Theme.css`. Demos use the 1920x1080 window and enable
the recorder's `scale_to_window_size` option, so scaled displays cannot make
their stills or frames larger than Full HD. The default font file scales Core
sizes by 1.5 for the stills. The tour chapters (ids 3-7) and the standalone
feature and plugin clips use `demo_Theme.css`: the tour is shown on the website
at about 1100 px, where the 1.5x font was too small to read, and
the 800 px feature GIFs need a 21pt app-wide font to read as
about 8.75pt after downscaling. Id 10's GIF ships at 360 px, where no font size
is readable, but a plugin clip that *does* hinge on text needs both the bump and
a wider encode - see [DEMOS_PLUGINS.md](DEMOS_PLUGINS.md). It is a user plugin, and `Theme` keeps CSS load
order, so it wins over `Plugins/Core/Theme.css` — but only by being **last**:
both consumers (`CSSEngine` for the hand-painted quicksearch item text, and
the generated Qt style sheet) resolve `*` against more specific selectors by
load order, not by specificity. Hence every selector that must not inherit the
app-wide font is restated *after* the `*` rule inside each file.

One thing it cannot reach: the inline filter's input (`FilterBar QLineEdit`,
`styles.qss`) stays 9pt — that selector is not in `Theme._CSS_TO_QSS`, so no
user Theme.css can express it. Neither clip uses the inline filter.

### Clearing the desktop

The recording tool minimizes every visible top-level window before it starts
the launcher (`"minimize_all"` in its config, on by default). Two separate
things make a leftover window fatal to a take: the recorder grabs screen
*pixels* of fman's window rect, so anything drawn over it is burned into every
frame; and while a script turns fman translucent (the overview's opacity
chapter, a theme with its own `opacity`), whatever sits *behind* fman
shows through it, putting that window's contents on camera without ever
covering fman.

fman used to do this itself, in `tools/create_media/minimize_all_windows.ps1`.
That script is **gone** — the tool now runs the same enumeration, ported from
it: visible, not iconic, has a title, class not one of the shell's own
(`Progman`, `WorkerW`, `Shell_TrayWnd`, …, or the screen goes black instead of
clear), then `ShowWindow(SW_MINIMIZE)` and a settle, because `ShowWindow`
returns while the shell is still animating.

Two things about that history are worth keeping:

- It replaced `(New-Object -ComObject Shell.Application).MinimizeAll()`, the
  Win+D shortcut, which *toggles* rather than minimizes and is ignored outright
  in some states. It reported success while leaving windows on screen, and the
  first plugin recording came back with the desktop's file names legible through
  fman's translucent frame. Do not go back to it.
- The tool's pass covers **its own console** too: it launches the launcher with
  `subprocess.Popen` and no `creationflags`, so `cmd /c` inherits the existing
  console rather than opening a new one, and a console is minimized like any
  other window. That is why fman no longer needs a pass of its own.

The tool logs how many windows it minimized. A zero on a take that came out
wrong is the tell. Nothing clears the desktop when you run
`run_fman_demo.bat` or fman by hand — close what is on screen yourself.

## Install (once)

Demo mode needs the app-side connector library. It is in the `demos` dependency
group of `pyproject.toml`, which is a default uv group, so every plain `uv sync`
installs it and routine app starts keep it installed. The release freeze
explicitly excludes it in `src/build/settings/base.json`. From the repo root:

    uv sync

This installs [automated-screenshot-connector](https://github.com/BenjaminKobjolke/automated-application-screenshots-python-connector)
from GitHub. To work on a local checkout of it instead:
`uv pip install -e ../automated-application-screenshots-python-connector`

The recording tool itself is a separate checkout and runs with
[uv](https://docs.astral.sh/uv/). Expected at
`../automated-application-screenshots` (edit `TOOL_DIR` in
`tools/demos_record.bat` if yours is elsewhere).

**Joining the tour needs [Node.js](https://nodejs.org) 18+.** The tour is
rendered with Remotion, so once per checkout:

    cd ..\automated-application-screenshots\composer
    npm install

Recording, the themes GIF and the feature GIFs need none of that — they are pure
Python, and **ffmpeg no longer has to be on `PATH`**: the tool uses the binary
that ships with its `imageio-ffmpeg` dependency.

**gifsicle** stays optional, and only the plugin GIFs use it (`"lossy"` in their
compose step). Without it on `PATH` the build prints a note and ships a larger
file.

**The interpreter matters.** fman's dependencies (PyQt5, fbs_runtime) and the
connector live in the project's `.venv`, and the launcher uses
`.venv\Scripts\python.exe` (`tools\find_build_python.bat`). Set `FMAN_PYTHON`
only to override it. (The launcher also drops the tool's own `uv` virtualenv
from `PATH`.)

## Recording checklist

1. **Close every always-on-top desktop widget** (clock/system-monitor gadgets,
   notification toasts, anything pinned above other windows). Ordinary windows
   are handled for you — the tool minimizes them before launching fman (see
   above) — but a window pinned above others survives that, and the capture is a
   screen region, so
   whatever is drawn over fman is burned into every frame and no setting in the
   tool can exclude it. The same goes for anything left *behind* fman: it
   shows through while a script turns the window translucent.
2. **Check libmpv is cached** at
   `%TEMP%\fman-demo-profile\Local\libmpv\libmpv-2.dll` — the launcher copies it
   from your real profile. Without it the first video view downloads ~100 MB
   behind a progress dialog, on camera.
3. **Preview any script you changed** (see
   [Preview a demo](#preview-a-demo-without-the-tool)) and check its side
   effects; don't burn a recording on an unproven script.
4. **Record the chapters one at a time** so a misfire costs one clip, not five:

       tools\demos_record.bat --demo 3
       tools\demos_record.bat --demo 4
       tools\demos_record.bat --demo 5
       tools\demos_record.bat --demo 6
       tools\demos_record.bat --demo 7

5. **Join them:** `tools\demos_build_tour.bat` (same thing as
   `tools\demos_record.bat --compose tour`) → `media/demos/tour/feature-tour.mp4`.
6. **Watch the result** before committing. The build prints the size; the last
   ffmpeg-joined run was 2:32 and 2.3 MB.
7. **Re-upload it to GitHub and update the README** (see
   [Publishing the tour](#publishing-the-tour)). Committing the new MP4 is not
   enough — the README plays a *copy* hosted by GitHub.

Everything else is one command each, and each records *and* builds:

| what | command |
|---|---|
| the whole lot | `tools\demos_record.bat --demo all --compose` |
| the themes GIF | `tools\demos_record.bat --demo 2 --compose themes` |
| the feature GIFs | `tools\demos_record.bat --demo 8`, then `--demo 9`, then `--demo 21`, then `--compose features` (one demo per run — a second `--demo` overrides the first) |
| the plugin GIF | `tools\demos_record.bat --demo 10 --compose plugins` |
| rebuild without re-recording | `tools\demos_record.bat --compose features` |
| what can this config even do? | `tools\demos_record.bat --list` |

`--compose` on its own builds all four artifacts; with an argument it matches a
step's output path or its type. A failed recording stops the build rather than
composing stale inputs.

## What ships

- **1 `overview`** — short; the stills in the README feature grid
  (both panes, internal image viewer, inline filter, select-all). The only
  demo whose PNGs are committed - the themes demo's are an intermediate.
- **2 `themes`** — one still per bundled theme, joined into the README's
  `media/demos/themes/themes.gif`. Records no video at all.
- **11 `dialogs`** — stills of the copy prompt, overwrite question and delete
  confirmation with and without the title bar, plus the permanent-delete
  (Shift+Delete) confirmation. This exists so the automated
  screenshot check can judge dialog changes. Its stills are gitignored
  (`media/demos/dialogs/`); each check records them fresh.
- **12 `links`** — stills of a junction and shortcut in the panes, the palette's
  *Edit link target* entry and its target prompt (cancelled). Exists so the
  screenshot check can judge link features.
- **13 `context-menu`** — stills of the palette searching *Run as administrator*
  and of the file context menu (the still shows the menu alone). It never presses
  Return, which would raise a UAC prompt. Exists so the screenshot check can judge
  palette entries and context-menu items. It shows fman's ordinary menu only; for
  the optional **Windows** submenu use demo 70, see
  [Windows context menu](#windows-context-menu).
- **14 `command-palette`** — stills of palette searches, currently the *Toggle …
  confirmation* commands, *Go to network* and the network view it opens (Windows),
  plus an empty palette after selecting Toggle hidden files, Toggle folder tree
  and Select all. The `recent-commands-empty-palette` still shows those
  commands newest first, followed by the remaining commands alphabetically. Use
  it to check recent-command ordering; a change that adds a palette command should
  add a `TypeText` query plus a `Screenshot` still here.
- **51 `visual-quicksearch-handoff`** — focused stills of Go To before typing
  `@`, File Mention after the switch, Go To after Backspace, and Command Palette
  after typing `>`. Use it for screenshot checks of quicksearch handoffs; the
  captures show whether the popup and dimmed background stay in place as the
  palette changes.
- **52 `visual-shell-folders`** — focused stills of the command palette for
  `autostart` (Go to Startup folder next to the start-with-Windows toggle), the
  pane after Go To `shell:startup`, and the alert for `shell:RecycleBinFolder`.
  Use it for screenshot checks of shell-folder destinations and `shell:` names.
- **53 `visual-folder-colors`** — six focused stills: `folder-colors-palette`,
  `folder-colors-picker`, `folder-colors-listing`,
  `folder-colors-windows-11-light`, `find-by-color-result-selected` and
  `find-by-color-parent-focused`. The demo colours seeded archive, projects and
  reports folders red, blue and purple, then colours `projects/beta` green beside
  uncoloured `projects/alpha`. The Find by colour result still shows beta
  highlighted in the open results palette; after Return, the parent still shows
  alpha and beta with beta focused and the location bar visible. Record it with
  `cmd /c tools\demos_record.bat --demo 53 --stills-only --output <folder>`.
  Use the last two stills to check that Find by colour selects the result in its
  parent instead of opening the folder.
- **64 `visual-goto-network`** — synthetic network discovery, both bare-root
  spellings, selected-server shares, a remembered share, an unreachable-server
  alert and retained history. Record it with `cmd /c tools\demos_record.bat
  --demo 64 --stills-only --output <folder>`. Its fixture is confined to the
  disposable demo profile, creates no shares or credentials, and demonstrates
  UI routing rather than real SMB connectivity. Demo 8 (`feature-goto`) has no
  still events and should not be selected for screenshot validation.
- **54 `visual-window-background`** — in Dark and in Windows 11 Light, a
  still of an unpainted window of fman's own native class laid over the main
  window: the color Windows shows before fman paints, as while restoring from
  the taskbar.
  Plus `window-background-dark-painted`, Qt's Dark rendering to compare against.
  Both swatches are white without the window class brush fix (#19799). Use it
  for screenshot checks of the native window background.
- **55 `visual-window-glass-transparency`** — shows the real Set window glass
  warning in Dark and Windows 11 Light, then captures the panes after selecting
  OK. Its four Qt stills are `window-glass-transparency-dark`,
  `window-glass-dismissed-dark`, `window-glass-transparency-light` and
  `window-glass-dismissed-light`. A demo-only fixture temporarily supplies the
  transparency-off condition while the production command and alert run; it
  does not change Windows settings or the registry. Use these stills to judge
  the warning text and visible buttons. Actual Windows Settings navigation is
  covered separately by #19919.
- **58 `visual-theme-guide`** — the batch setup clears the generated guide files
  from the demo profile's Themes folder, removes a previous copied fixture,
  seeds `Demo Glass.json` with `"glass": "medium"`, and removes the profile's
  `window_glass` override. Valid demo startup uses the normal guide writer
  before panes load. The eight stills show the generated files, readable
  AGENTS.md and schema text, the fixture theme with glass, the New theme prompt,
  the copied theme active, its selected filename, and its JSON ending with
  `"glass": "medium"`. The folder, guide, schema, prompt, filename and JSON
  pictures use Qt rendering; the source/copy glass pair uses native desktop
  capture of fman's current native window. Changing glass can destroy and
  recreate that window, so each plain still resolves the current HWND rather
  than reusing the startup handle. The recorder tries `PrintWindow`, then its
  screen-region fallback. A zero-sized rectangle alone does not show whether
  the desktop session is unavailable. Saved JSON and a selected theme establish
  configuration only; inspect the native pair to judge the visible glass.
  Record with
  `cmd /c tools\demos_record.bat --demo 58 --stills-only --output <folder>`;
  PNGs go in `<folder>\demos\visual-theme-guide\`. These stills judge the
  generated files and saved glass value, not whether an AI agent can follow the
  guide (#20466) or whether the template is packaged in a frozen app (#20467).
- **59 `visual-pane-terminal`** — four Qt stills show the file pane before
  Shift+F9, the shell prompt, command output with the prompt ready again, and
  the restored file list after closing the terminal. They show the embedded
  terminal behavior but cannot rule out other desktop windows or verify a
  frozen build. Record with
  `cmd /c tools\demos_record.bat --demo 59 --stills-only --output <folder>`.
- **15 `listing`** — stills of both panes without and with file age shading on
  backdated scratch files. It also takes `listing-file-colors` and
  `listing-file-colors-with-age` with **Toggle file coloring** on, then turns
  coloring off again. Exists so the screenshot check can judge changes to how
  the file list looks (shading, colors, columns), instead of the tour chapters that
  record no stills. It also takes stills with the pane location bars hidden and
  shown again; the launcher starts it with them visible whatever the copied
  settings say. It ends by hiding the bars again, starting a second
  `--new-instance` fman on the same demo profile in the seeded `after-restart`
  folder, and taking `listing-location-bars-after-restart` so the screenshot
  check can judge settings that must survive a restart. Its stills are gitignored
  (`media/demos/listing/`). A change to the file list's look should add a
  `Screenshot` here.
- **23 `listing-theme-colors`** — stills of a populated file list with file
  coloring enabled in the starting theme, then Light, Solarized Light,
  Windows 11 Light, High Contrast and Matrix. The launcher seeds `backup.zip`
  and `setup.exe` alongside the example images and video so all four file-color
  groups appear. Its stills are gitignored
  (`media/demos/listing-theme-colors/`). A change to theme file colors should
  be judged on these stills, including whether colors follow theme switches.
- **24 `viewer-palette`** — a still of the viewer's own palette with `nex` typed
  and the seeded Ctrl+J binding visible next to *Next file*. Its stills are
  gitignored (`media/demos/viewer-palette/`). A change to the viewer palette
  should add a `TypeText` query plus a `Screenshot` still here.
- **25 `usage-consent`** — clears the copied consent answer in the demo profile,
  then captures the four-choice startup question, the panes after Escape answers
  No with the status bar confirming both choices are off, the palette searching
  *Toggle usage statistics*, and its status message.
  It exists so the screenshot check can judge startup consent and usage-statistics
  changes. Its stills are gitignored (`media/demos/usage-consent/`).
- **26 `properties`** — opens Windows Properties for one file, a three-file
  selection and the last row near the bottom of the list. The stills
  `properties-file`, `properties-cascade` and `properties-bottom-edge` use
  `ScreenStill`, because the native Properties windows are not part of a Qt
  window grab; recording them needs an unlocked desktop. The recorder pins fman
  topmost. The Shell opens Properties without an owner, so those dialogs sort
  below fman and the recorder leaves them out of the capture. `RaiseNativeDialogs`
  lifts them above fman before each still. If a still lacks a dialog, check the
  `Raised N native demo dialog(s)` log line first; a count of 0 means no matching
  visible dialog was found in fman's process. Pane commands run on a worker
  thread, so `PropertiesPlacer` must be created and started on the main thread
  for its timer to use the GUI event loop. It stays alive until it places the
  expected dialogs or times out. `CloseNativeDialogs` closes them and restores
  the file-list focus between
  scenes. The dialogs cascade 100 px apart so all three title bars remain
  visible. The recorder captures a `ScreenStill` on its next frame, so the
  script pauses for 1 s before `CloseNativeDialogs`. The bottom-edge still shows
  only the top of the dialog because placement clamps to the monitor, not to
  fman's window.
  Its stills are gitignored (`media/demos/properties/`). The two-monitor case
  (mouse on one screen and fman on another) stays a by-hand check. A change to
  Properties placement should add a still here.
- **17 `ftp-overwrite`** — records an FTP folder upload with an existing file,
  showing the progress window before the overwrite question, hidden while the
  question is open, and back after answering. It needs `FMAN_FTPClient` installed
  and seeds a loopback fake FTP server with slow listings; its stills are
  gitignored (`media/demos/ftp-overwrite/`).
- **18 `single-instance`** — launches a separate `--new-instance` window, then
  starts fman normally and shows that the original window receives the forwarded
  folder. Its stills are `single-instance-primary`,
  `single-instance-new-window` and `single-instance-forwarded-to-original`. It
  records stills only and exists so the screenshot check can judge
  single-instance and `--new-instance` changes.
- **19 `transfer-failure`** — copies a folder in which `run_fman_demo.bat` holds
  one file open, so only that file's copy fails. Stills show the end-of-copy
  retry question, the question again after a failed retry, and the file that did
  copy. It exists so the screenshot check can judge copy and move failure
  handling; stills are gitignored (`media/demos/transfer-failure/`).
- **20 `dialogs-after-video`** — opens and closes the seeded in-pane video before
  taking stills of the playing video, Delete confirmation, command palette, copy
  prompt and overwrite question. It exists so the screenshot check can judge
  in-window dialog changes after the video viewer. The demo posts Qt key events,
  so real mouse and operating-system input remains a by-hand check; stills are
  gitignored (`media/demos/dialogs-after-video/`).
- **22 `folder-tree`** — opens Toggle folder tree on a scratch folder with seeded
  subfolders and takes one still with the current folder expanded (rows, icons,
  arrows, guide lines and indentation). It exists so the screenshot check can judge folder
  tree changes. The tree starts at the drive root, so the still also shows the
  scratch drive's top-level folders. Once the parents load, the tree centers the
  current folder so the still shows `22-left` with its siblings and its
  `archive`, `projects` and `reports` children; stills are gitignored
  (`media/demos/folder-tree/`). After the expanded still, `folder-tree-rooted`
  shows only `22-left` and its subfolders after Set folder tree root here, and
  `folder-tree-root-reset` shows the drive tree again after Reset folder tree
  root, so the demo leaves no root saved. The demo then moves the tree cursor
  to `projects` while the file list cursor stays on `archive`, then
  takes stills of the Delete confirmation and the Copy and Move prompts run
  from the palette, cancelling each. They let the screenshot check judge that
  pane commands act on the tree's folder. After the Move prompt the demo presses
  F2 on `projects`, takes stills of the inline editor and of the kept name after
  Escape, then renames it to `clients` with Enter and takes a still of the
  renamed row, so the check can judge in-place rename in the tree. It then runs
  Go up, Select all and Show volumes with the tree open and takes a still after
  each, so the screenshot check can judge that navigation and unsupported
  commands close the tree (#16569). The Show volumes still shows the recording
  machine's drives. A change to which item tree commands act on should add a
  still here.
- **27 `pack`** — takes stills of the panes, the Pack prompt, archives created in
  the right pane, the password prompt, Pack here, and the missing-folder alert.
  The right pane starts at `network://localhost/<drive>$/...` through the Windows
  admin share, with a local-folder fallback when that share is unreachable. Its
  stills are gitignored (`media/demos/pack/`). Changes to packing should add a
  still here.
- **28 `file-mention-exclusions`** — takes stills of the @ file search before,
  during and after excluding `build`, plus the add prompt and remove quicksearch.
  Its stills are gitignored (`media/demos/file-mention-exclusions/`). Changes to
  @ file search exclusions should add a still here.
- **29 `plugin-drop-claim`** — drops one file that `DemoDropClaim` claims and
  one that Core copies. The stills show the plugin status message, Core's copy
  prompt and the resulting copied file. Its stills are gitignored
  (`media/demos/plugin-drop-claim/`). Changes to plugin drop handling should
  add a still here.
- **30 `archive-sorting`** — shows the numbered files in order, an archive
  inside a folder named `old.zip`, and a deep archive from its root through its
  leaf. Its five stills are gitignored (`media/demos/archive-sorting/`). Changes
  to archive browsing or name sorting should add a still here.
- **31 `thumbnail-view`** — shows the seeded JPEGs in thumbnail view, enlarges
  the previews, then returns to the normal list. Its stills are gitignored
  (`media/demos/thumbnail-view/`). Changes to image previews should add a still
  here.
- **32 `plugin-column-toggle`** — shows a plugin-owned tag column, its palette
  entry, the hidden and shown states, and the hidden state in a second window
  after restart. Its five stills are gitignored
  (`media/demos/plugin-column-toggle/`). Changes to plugin column visibility or
  `toggle_column` should add a still here.
- **33 `copy-progress`** — copies a seeded folder of small, nonempty files and
  takes stills of the active progress dialog in fman's window, on the screen,
  and after cancellation. Its stills are gitignored
  (`media/demos/copy-progress/`). The `Screenshot` uses fman's own window
  capture; the `ScreenStill`s are captured from the screen. Changes to the
  progress dialog or transfer speed display should add a still here.
- **34 `narrow-pane-columns`** — shows Name, Size, Modified, Permissions, Owner
  and Group in the left pane at equal width, at 25 %, at 15 % and after restoring
  equal widths. Its four stills are gitignored (`media/demos/narrow-pane-columns/`).
  Changes to column sizing in narrow panes should add a still here.
- **36 `delete-trash-progress`** and **37 `delete-permanent-progress`** — run
  separate multi-file Recycle Bin and permanent deletion operations from
  dedicated seeded scratch folders. Each demo captures the active task in
  fman's window and on screen, then the state after cancellation. Their stills
  are gitignored (`media/demos/delete-trash-progress/` and
  `media/demos/delete-permanent-progress/`). Use them to judge Windows batch
  deletion progress and cancellation; permanent deletion only targets the
  seeded demo files.
- **38 `visual-goto-multiword`** and **39 `visual-archive-progress`** — focused
  still only captures for the multiword Go To suggestion and the active ZIP
  extraction progress dialog. Use these when checking those changes visually.
- **40 `visual-settings-save-new-default`** — captures the pane before and
  after increasing its font size four times so the visible change is clear.
  The final still shows `pane_font_size` and `new_console` values read back
  from the saved profile and shipped defaults. The demo removes
  `terminal.new_console` from the isolated shipped-default fixture
  before fman starts, adds it after Core settings load, then verifies that the
  effective demo settings retain that default and the profile saves the font
  size. Use this to check settings saves after shipped defaults gain a nested
  key.
- **42 `visual-unsupported-plugin-command`** — installs a demo-only Mac command,
  invokes it from the command palette on Windows, and captures fman's
  unavailable-command warning. The fixture lives under
  `tools/create_media/DemoUnsupportedCommand` and is copied only for this demo.
  Use this focused still to check unsupported plugin command handling.
- **43 `visual-open-with-mapped-drive`** — seeds a text file and an Explorer
  entry in the isolated demo profile, uses a free drive letter for the scratch
  folder's loopback admin share, and opens fman on that mapped path. If every
  drive letter is already assigned, it reuses an existing mapping to that exact
  share.
  Its stills show the drive-letter path and file (`mapped-drive-path-in-fman`),
  the context-menu action (`mapped-drive-open-with-menu`), the seeded app choice
  (`mapped-drive-app-picker`), and the selected file on the mapped drive in
  Explorer (`mapped-drive-file-in-explorer`). The matching drive letter in that
  still pairs with fman's full folder path in the first still to show the file's
  location. Explorer's own window is captured while fman remains available to
  the recorder.
  The launcher removes a mapping it created after fman exits and leaves a reused
  mapping intact. Use these stills to judge whether **Open with...** preserves a
  mapped drive path for the external app.
- **44 `visual-shift-selection-backtrack`** — starts at the top row, selects
  two rows with Shift+Down, then moves back once with Shift+Up. Its
  `shift-selection-backtrack` still shows the cursor and final selection.
  Its still is gitignored and recorded on demand. Use it to judge Shift
  selection backtracking.

Screenshot checks should not record demo 1: until the screenshot tool honors
`--output` for demos (#15344), its stills overwrite the committed README images.
Tour chapters (3–7), feature clips (8, 9, 21) and plugin clip 10 record video
only and take no stills. A stills-only screenshot check gets nothing from them;
pick the focused stills demo (for packing changes: 27; for @ file search
exclusions: 28; for plugin drop handling: 29; for archive browsing and file name
sorting: 30; for the progress dialog during a copy: 33; for column widths in
narrow panes: 34; for Windows batch deletion: 36 and 37; for multiword Go To
matching: 38; for ZIP extraction progress: 39; for a settings save after a
shipped default gains a key: 40; for an unsupported plugin command: 42; for
mapped-drive **Open with...** behavior: 43; for shell folders and `shell:`
names in Go To: 52; for folder colours: 53; for the native window background
shown before fman paints: 54; for the window-glass transparency warning: 55;
for the theme guide files and glass copy: 58; for the in-pane Shift+F9 terminal:
59).
- **3–7, the `tour-*` chapters** — the README's feature tour:

  | id | name | shows | measured |
  |----|------|-------|----------|
  | 3 | `tour-a-panes` | select, copy across panes, type-to-filter, sort | 302 frames, 30.2 s |
  | 4 | `tour-b-organize` | `F7` new folder, `F6` move, `Shift+F6` rename | 267 frames, 26.7 s |
  | 5 | `tour-c-viewers` | image viewer + zoom + next file, text viewer + edit/save | 328 frames, 32.8 s |
  | 6 | `tour-d-video` | video playing in the pane, and previewing into the other one | 276 frames, 27.6 s |
  | 7 | `tour-e-archives` | pack, browse inside the zip, copy out, fuzzy palette | 354 frames, 35.4 s |

- **8, 9 and 21, the `feature-*` clips** - standalone, NOT part of the joined tour.
  They carry `"group": "feature"`, which the third `compose` step turns into the
  committed GIFs the README's feature index shows
  (`media/demos/features/goto.gif`, `tail.gif`, `commands.gif`):

  | id | name | shows | measured |
  |----|------|-------|----------|
  | 8 | `feature-goto` | `Ctrl+P` Go to: fuzzy jump, tab-complete, Enter | 101 frames, 20.2 s |
  | 9 | `feature-tail` | tail mode following a log while it grows | 106 frames, 21.2 s |
  | 21 | `feature-commands` | `Ctrl+Shift+P` palette: new folder, rename, view, delete, select all, deselect, copy | 249 frames, 49.8 s |

  They also record with a bigger font than everything else — see the demo
  profile section above.

  They record at **`fps: 5`**, not 10. Capture could not keep up with an
  animated theme behind the window (~4.8 fps measured), and the exporter writes
  the frames it got at whatever fps the config names - so 10 produced a clip
  that played at double speed. Match the fps to what the machine can capture,
  or the demo lies about how fast it was.

  What keeps them out of the hero video is their **`group`**, not their name:
  the tour step joins every demo with `"group": "tour"`. The `tour-`/`feature-`/
  `plugin-` name prefixes now only decide the output filename (`{short}` strips
  the group prefix), so the two must agree — a `feature-*` demo put in the tour
  group would be joined into the tour and still be written as `goto.gif`.

- **10, the `plugin-*` clip** - films a *third-party plugin* rather than fman,
  for the README's plugin list and the plugin's own README. It has its own
  prerequisite (the plugin must be installed), its own seeding rule and its own
  encoder settings, all documented in
  [DEMOS_PLUGINS.md](DEMOS_PLUGINS.md) rather than repeated here:

  | id | name | shows |
  |----|------|-------|
  | 10 | `plugin-matrix-rain` | MatrixRain in one pane, then translucent, then both panes |

### Chapter 8 records a suggestion list - check it

Go to (`Ctrl+P`) suggests **real folders from the recording machine**, so this
is the one chapter that can put private directory names on camera.
`SuggestLocations` (`core/suggest_locations.py`) draws them from two places:

| source | when | what it would show |
|--------|------|--------------------|
| `_get_default_paths()` | `Visited Paths.json` holds **2 or fewer** entries | every non-hidden subdir of your home directory, plus the non-empty dirs in `C:\` |
| `find_folders_starting_with()` | the typed query is **longer than 2 chars** | up to 5 folders from the Windows Search index, from anywhere on the disk |
| `_with_well_known_dirs()` | **always** | home, Desktop, Documents, Downloads |

`run_fman_demo.bat` closes the first two for id 8: it seeds a 5-entry
`Visited Paths.json` pointing only at that run scratch tree (so the fallback
never fires), and the script never types more than two characters (so the
index is never queried). Keep both properties if you edit the chapter - and
watch the take before publishing it.

The third source **cannot be closed** - the everyday four are offered
unconditionally. They are safe to record only because `SuggestLocations`
`_filter_matching` sets `use_tilde` whenever the query does not already start
inside your home directory, so they render as `~`, `~\Desktop`, `~\Documents`,
`~\Downloads` - never `C:\Users\<name>\...`. That tilde-shortening is now the
only thing keeping the account name off camera in chapter 8: if a change ever
makes GoTo show these rows unshortened, the chapter has to be re-checked
before publishing.

The chapters exist because of hard limits in the recorder, not taste:

| limit | value | consequence |
|-------|-------|-------------|
| frames held in RAM | ~6 MB each at 1920x1080, and the MP4 export copies them all again as numpy arrays | ~60 MB per second at 10 fps — a single 2.5-minute take needs gigabytes |
| `DEMO_CAP_S` | 300 s | a longer demo is aborted |
| `EVENT_TIMEOUT_S` | 60 s | 60 s with no `demo_started`/`screenshot`/`demo_ended` aborts the run. A chapter under a minute is covered by `demo_started` alone; a longer one needs `Screenshot` steps as heartbeats |
| `WINDOW_TIMEOUT_S` | 30 s | fman must show its window within 30 s of launch |

Output lands in `media/demos/<name>/` (see `output_dir` in
`tools/create_media/fman.json`): `demo.mp4`, plus `demo.gif` and one PNG per
`Screenshot` step if the demo asks for them. The tour chapters and the
standalone clips are `mp4` only — a 2.5-minute GIF would be tens of
megabytes for a worse picture, and the GIFs are encoded from the mp4
afterwards (a 64-colour palette at 800 px keeps each `feature-*` one under half
a megabyte; the `plugin-*` clips need tighter settings, see
[DEMOS_PLUGINS.md](DEMOS_PLUGINS.md)).

`--compose tour` renders the chapters into one MP4 with **Remotion**, holding
each chapter's `caption` over its first 5 s between an optional intro and outro
card. Everything it needs is in `fman.json`: the chapter order is every demo with
`"group": "tour"` sorted by id, and the caption text is that demo's `caption`
field — one place, next to the demo it belongs to. The tool refuses to build a
tour whose chapters have no caption, so a new chapter cannot ship untitled.

Two things the old ffmpeg join had to do by hand come free: captions no longer
need escaping (ffmpeg's filter syntax eats commas, colons and the Windows drive
colon, so the text had to go through a temp file), and clips recorded in
different sessions no longer have to be rescaled to a common size before
`concat` will accept them — the capture is the window *including* its frame
(1284x847 last time) and can differ by a pixel between takes.

Captions are also per-language ready: a `captions` object on a chapter
(`{"de": "..."}`) is used when that language is recorded, falling back to
`caption`. fman records no languages today, so nothing uses it yet.

Only the joined MP4 is committed — the per-chapter `media/demos/tour-*/` folders
are regenerable intermediates and gitignored. The same holds for
`media/demos/feature-*/` and `media/demos/plugin-*/`: only the encoded GIFs under
`media/demos/features/` and `media/demos/plugins/` are committed.

### Size budgets

Any compose step can state how big its artifact may be and which settings the
tool may trade away to get there:

```json
{"type": "mp4_gif", "group": "feature", "output": "demos/features/{short}.gif",
 "fps": 5, "width": 800, "colors": 64,
 "max_size": "2MB", "fit": ["colors", "fps"]}
```

`fit` lists the knobs the search may move, in the order it should spend them;
anything left out is a constraint, so `width` above stays at 800 whatever
happens. At most three encodes run, the first with exactly the settings you
wrote, and what is kept is the largest attempt that fits. fman's steps carry no
budget today — the measured settings already land where they should — but this
is the mechanism to reach for when a clip grows past what a README should carry.
Full rules: the tool's
[CONFIG.md](https://github.com/BenjaminKobjolke/automated-application-screenshots/blob/main/docs/CONFIG.md).

### Publishing the tour

The README plays the tour inline. GitHub only renders a player for a bare
`https://github.com/user-attachments/assets/<uuid>` URL on its own line — not
for a repo-relative path, not for a `<video>` tag. That URL points at a copy
GitHub stores when the file is uploaded through its editor, so **the committed
`media/demos/tour/feature-tour.mp4` and the video the README plays are two
separate files**. Rebuilding the MP4 changes nothing on the README page until
it is re-uploaded.

Upload from the CLI with the third-party `gh` extension (GitHub has no official
API for this endpoint):

    gh extension install drogers0/gh-image   # once
    gh image media/demos/tour/feature-tour.mp4 --repo BenjaminKobjolke/fman

It prints the new attachment URL; replace the old one under `## Demo` in the
README with it.

### The themes demo

Demo 2 is the only one whose steps are **built at run time**: `_run_demo`
passes `list_themes(bundled_theme_dirs)` to `build_themes_script`
(`demo_scripts.py`), which emits `Select theme` → `Screenshot(<name>)` per
theme. Add `Themes/Foo.json` and Foo is in the next recording — no edit to
`demo_scripts.py` or `fman.json`.

Three things make it look nothing like the other demos:

| choice | why |
|--------|-----|
| `"formats": []` in `fman.json` | the tool then writes only the PNG stills, so the command palette it uses to switch themes never lands in the GIF — and the frames it holds in RAM are thrown away |
| `"fps": 2` | When the tool captures the still itself (older tool), `Recorder.request_still` saves the *next captured* frame, so at 2 fps a still lands within 0.5 s of the event — inside the 1.2 s the script keeps the palette closed afterwards. With uploaded stills, the image is the window at the event. |
| **bundled** themes only | `theme_dirs` also holds the demo profile's `Themes`, which `run_fman_demo.bat` mirrors from `%APPDATA%` — so a repo asset would otherwise carry your private themes. Hence `bundled_theme_dirs` |

The `stills_gif` compose step then joins `media/demos/themes/*.png` in name
order (the order `list_themes` returns), holding each for its `hold` seconds —
keep that in step with `THEME_HOLD_S` in `demo_scripts.py`, which is how long
the recording itself dwells on a theme. It reads no theme list of its own: the
stills *are* the list. The tool deletes a demo's stills before re-recording it,
so a theme you removed cannot linger in the GIF.

The one thing to check by eye: `Command(name)` types the theme's full name
into the quicksearch, which matches with `contains_chars`, so a short name is
a subsequence of a longer one (`Dark` also matches `Gruvbox Dark`). Ties break
by sorted order, which today always favours the exact name — but a future
theme sorting *before* one whose name it contains (`Ayu Dark` before `Dark`)
would steal the query and write the wrong picture under the right file name.

## Preview a demo without the tool

Fastest way to iterate on pacing — plays visually, records nothing, quits
itself:

    set PYTHONPATH=src\main\python
    set FMAN_DATA_DIRECTORY=%TEMP%\fman-demo-profile
    python src\main\python\fman\main.py --automation-demo 1 examples\left_pane examples\right_pane

For a tour chapter, pass its scratch folders `D:\fman-demo\<id>-left` and `-right` instead (create them the way
`run_fman_demo.bat` does, or just run the chapter through the recorder once so
they exist).

**Check a chapter without watching it.** A preview leaves evidence: the files it
created, moved or renamed in the scratch folders, and the settings it persisted
in `%TEMP%\fman-demo-profile\Plugins\User\Settings\`. That is enough to prove
every risky step landed:

| chapter | proof it worked |
|---------|-----------------|
| 3 `tour-a-panes` | the right folder holds all 17 copies |
| 4 `tour-b-organize` | `documents/` exists and contains `history.txt` (renamed from `changelog.txt`) |
| 5 `tour-c-viewers` | `changelog.txt` ends with `Edited in fman` |
| 6 `tour-d-video` | `Core Settings (Windows).json` has `video_viewer_volume` — written only from the video viewer's own key handler, so it proves the viewer had keyboard focus |
| 7 `tour-e-archives` | `images.zip` in the left folder holds three JPEGs, and the right folder holds the one copied back out |
| 8 `feature-goto` | the left pane ends on `projects\alpha` — and `Visited Paths.json` in the demo profile lists only `D:\fman-demo\8-*` paths |
| 9 `feature-tail` | the demo appends one flushed marker while holding its writer open, then shows distinct recreated-file content at the viewer's end |
| 10 `plugin-matrix-rain` | `Matrix Rain (Windows).json` in the demo profile's `Plugins\User\Settings` holds `"transparency": 70` - which proves the palette query resolved, the prompt took the typed value, and the rain re-mounted |

**Estimate a script's length** without running it. The connector does the
arithmetic, start delay and end hold included:

    set PYTHONPATH=src\main\python
    python -c "from PyQt5.QtWidgets import QApplication; QApplication([]); from fman.impl.demo_scripts import DEMOS; from automated_screenshot_connector import estimated_duration; [print(s.name, round(estimated_duration(s), 1), 's') for s in DEMOS.values()]"

Compare the result against the recorder's 300 s cap, and eyeball the gaps
against its 60 s no-event timeout.

## Writing a demo

### The steps

All from `automated_screenshot_connector`; `flatten()` expands them into timed
atomic actions, and the delay attached to each action elapses **before** it runs.

| step | expands to | notes |
|------|-----------|-------|
| `Pause(seconds)` | one no-op wait | the only way to give the UI time |
| `PressKey(chord)` | one key press+release after 60 ms | must be a single Qt chord (`'Ctrl+Shift+P'`, `'Down'`, `'Ins'`, `'Alt+F5'`) |
| `TypeText(text)` | one press+release per char, 60 ms apart, carrying the char as text | drives the inline filter and any focused `QLineEdit` |
| `Command(line)` | `TypeText(line)` + Return | **does not open the palette** — precede it with `PressKey('Ctrl+Shift+P')` |
| `Screenshot(name)` | a `screenshot` event with fman's rendered PNG after 400 ms of settle | writes `media/demos/<demo>/<name>.png` |

Player constants live in `demo.py`: `START_DELAY_MS = 500` before the first
action, `END_HOLD_MS = 1000` after the last one.

Events are posted to `QApplication.focusWidget()`, which is why they reach modal
dialogs and viewers as well as the file list. An unparsable chord is rejected
when the player is constructed, so a typo fails before the window is even
captured rather than minutes into a recording.

`TypeText` cannot carry a newline in fman — the library expands `'\n'` into a
plain character event, not a Return. Use `PressKey('Return')`.

### Pane order

`core.Name.get_sort_value` sorts directories first, then case-insensitively and
naturally. The seeded scratch folder is therefore always:

| row | file | row | file |
|-----|------|-----|------|
| 0 | `changelog.txt` | 9 | `dummy_6.jpg` |
| 1 | `config.json` | 10 | `dummy_7.jpg` |
| 2 | `data.csv` | 11 | `dummy_8.jpg` |
| 3 | `dummy.mp4` | 12 | `dummy_9.jpg` |
| 4 | `dummy_1.jpg` | 13 | `dummy_10.jpg` |
| 5 | `dummy_2.jpg` | 14 | `notes.md` |
| 6 | `dummy_3.jpg` | 15 | `readme.md` |
| 7 | `dummy_4.jpg` | 16 | `todo.txt` |
| 8 | `dummy_5.jpg` | | |

`dummy.mp4` precedes `dummy_1.jpg` because `.` sorts before `_`, and
`dummy_10.jpg` sorts after `dummy_9.jpg` because the comparison is natural, not
lexicographic. The cursor starts on row 0, so every `Down` count in a script is
written against this table — re-check them if the fixtures ever change. Demo
28's `build` folder sorts before every file and shifts every left-pane row by one.
Demo 29's two `a-*` files also sort before the examples and shift every left-pane
row by two.

**Ids 8 and 9 do not match that table.** Their extra fixtures shift every row:
demo 8 adds `projects` and `reports`, which sort *before* every file because
directories sort first, and demo 9 adds `service.log` between `readme.md` and
`todo.txt`. Those scripts avoid `Down` counts entirely — demo 9 uses `End` then
`Up` to land on the log, and demo 8 navigates by typing. Demo 27's extra
network right pane does not affect the shared left-pane order. Do the same in
any new clip that seeds extra left-pane files, or recount against the real
listing.

### Palette queries

The global palette (`Ctrl+Shift+P`) matches in three tiers —
word-prefixes, then contained characters, then contained characters in any
order — takes each command's **first** matching alias, and sorts each tier by
title length, so the shortest matching command title wins. Verify a new query
against `core/commands/palette.py` rather than guessing:

| query | resolves to | rival it beats |
|-------|-------------|----------------|
| `view file` | View file | `View file in other pane` |
| `view in other` | View file in other pane | — |
| `comp dir` | Compare directories | `Compare files` (a third-party command, absent from the demo profile but still a bad habit) |
| ~~`compare`~~ | ambiguous | picks `Compare files` when it exists |
| ~~`cd`~~ | **Move cursor down** | shorter title wins — not what you meant |
| ~~`cmp`~~ | **Compress...** | same trap |

A **viewer's own palette** (also `Ctrl+Shift+P`, handled inside the viewer
before the global one can see it) is simpler: single-tier character matching,
no sorting, first match in the viewer's action order wins. Verified queries:

| viewer | queries |
|--------|---------|
| image | `next`, `fit`, `zoom in`, `actual` |
| text (viewing) | `edit`, `exit`, `next` |
| text (editing) | `save`, `exit`, `revert` |
| video | `play`, `mute`, `restart`, `next`, `exit` |

### Dialogs and prompts

| command | what opens | prefill | confirm |
|---------|-----------|---------|---------|
| `F5` copy / `F6` move | a prompt | the other pane's path — **fully selected** for a multi-file selection, stem-only for a single file | Return. A bare name (no path) is resolved against the **source** pane |
| `F7` create folder | a prompt | the name of the one selected folder (or the folder under the cursor), fully selected; empty for files | Return; the cursor is then placed on the new folder |
| `Shift+F6` rename | an **inline editor in the file list**, not a dialog | the stem, extension kept | Return. A path is rejected with an alert — type a bare name |
| `Alt+F5` pack | a prompt | `<other pane>\<name>.zip` with only the stem selected — press `Ctrl+A` first if you want to replace the whole path | Return |
| viewer *Save file* | **nothing** — writes straight to disk | — | — (*Save file as…* would prompt; avoid it) |
| overwrite conflict | a message box defaulting to Yes | — | Return. Better: script the demo so no conflict can happen |

A prompt selects its prefilled text only on its **second** paint, so wait
≥1.6 s after opening one before typing into it.

### Traps that cost a recording

- **A pane does not re-list itself** after a command creates a file in it. Press
  `Ctrl+R` (reload) before filtering for something the demo just made — this is
  why chapter 7 reloads after packing and chapter 3 reloads after copying.
  Without it the filter matches nothing, the cursor stays where it was, and
  every following step acts on the wrong file.
- **`Return` on a `.jpg`/`.mp4` in the file list launches the Windows default
  application** over your recording. Only press it on a directory, on a `.zip`
  (which fman rewrites into "open directory"), or inside a dialog.
- **Escape does not close the text viewer in edit mode** — use the viewer
  palette's `exit`.
- **Typing goes to whatever has focus.** If a prompt or progress dialog is still
  up, the rest of the script types into it and silently does nothing.

Pace for viewers: ~0.6–1.2 s after each result, longer after a copy or a video
start, and end with a `Pause(1.0)` so the recording doesn't cut off abruptly.

## Add a new demo

1. Add a `DemoScript` to `DEMOS` in
   `src/main/python/fman/impl/demo_scripts.py` with a new `id` and `name`.
   Verify chords against
   `src/main/resources/base/Plugins/Core/Key Bindings (Windows).json` and
   palette queries as described above.
2. Add a matching entry to the `demos` array in `tools/create_media/fman.json`
   (`id`, `name`, `fps`, `width`, `height`, `formats`). Ids ≥ 3 automatically
   get the scratch fixture folders. A stills-only demo like `themes` sets
   `"formats": []`.
   Use the `OpenContextMenu` step for demos that need the file context menu.
   A demo intended for visual checks should include `Screenshot` steps for each
   UI state those checks need to judge.
   Demo 51, `visual-quicksearch-handoff`, captures the Go To, File Mention and
   Command Palette states around `@`, `>`, and Backspace switches. Use it for
   screenshot checks that need to judge quicksearch handoffs.
   Demo 52, `visual-shell-folders`, captures the palette for `autostart` (Go to
   Startup folder next to the start-with-Windows toggle), the pane after Go To
   `shell:startup`, and the alert for `shell:RecycleBinFolder`. Use it for checks
   of shell-folder destinations and `shell:` names.
   Demo 53, `visual-folder-colors`, captures `folder-colors-palette`,
   `folder-colors-picker`, `folder-colors-listing`,
   `folder-colors-windows-11-light`, `find-by-color-result-selected` and
   `find-by-color-parent-focused`. It colours the three top-level seeded folders
   and `projects/beta`; uncoloured `projects/alpha` makes cursor placement
   visible. The final stills show beta highlighted in the open Find by colour
   results palette, then alpha and beta in their parent with beta focused and the
   location bar visible. Record with `cmd /c tools\demos_record.bat --demo 53
   --stills-only --output <folder>`. Use the final pair to check that accepting
   the result selects its parent entry instead of opening it.
   Demo 54, `visual-window-background`, lays an unpainted window of fman's own
   class over the main window with the `ShowUnpaintedWindow` step and takes a
   still of it in Dark and Windows 11 Light. Windows paints it with the class
   brush only, so the stills show the color of the restore gap; both are white
   without the #19799 fix. Use it for checks of the native window background.
   Demo 55, `visual-window-glass-transparency`, invokes the production Set
   window glass command with a demo-only transparency-off condition and captures
   the real alert in Dark and Windows 11 Light, followed by each OK dismissal.
   Use its four Qt screenshots to judge whether the warning and both buttons are
   readable and unclipped. The condition is simulated; actual Windows Settings
   navigation is covered separately by #19919.
   Demo 48, `visual-plugin-info-dialog`, uses nonblocking Core dialogs and
   `ScreenStill` captures for a short README description and a long one. The
   short still checks content fit and pane font sizing; the long still checks
   the 80% window cap and scrolling.
   Demo 57, `visual-plugin-updates`, captures the fixture-backed Install plugin
   picker and update confirmation in Dark and Windows 11 Light. It uses local
   Core catalog fixtures and leaves the update declined. The images assess
   visible labels and prompts, not live-host availability or restart behavior.
   Demo 60, `visual-command-error-report`, uses the owned desktop-driver
   recording path to raise the opt-in command-error fixture twice. Its stills
   are `command-error-dialog`, `command-error-dismissed`,
   `command-error-send-focused` and `command-error-sent`. The deliberate send
   reaches only the per-session receiver on `127.0.0.1`; it cannot submit to
   fman-api. Record with `tools\demos_record.bat --demo 60 --stills-only
   --output <folder>`. The launcher writes validated delivery evidence to
   `media\demos\visual-command-error-report\command-error-reports.json` by
   default; set `FMAN_COMMAND_ERROR_EVIDENCE` to an absolute JSON path to choose
   another destination. The app uploads Qt-rendered stills directly, so these
   captures remain available when desktop screenshot capture is unavailable.
   Demo 49, `visual-set-text-editor`, opens Set text editor from the command
   palette and captures the available choices in a still before one is selected.
   A palette command whose flow needs seeded data or several dialogs gets a
   focused stills demo instead of demo 14.
   Demo 16 uses the seeded fake account for sign-in, account details and sign-out.
   Demo 73 uses the same fake for the manual sync feedback sequence.
3. **Set its `group`**, which is what decides where it ends up — the name
   prefix only shapes the filename:

   | group | name it | ends up in |
   |---|---|---|
   | `"tour"` | `tour-<letter>-<topic>` | the hero video; **also needs a `caption`**, or the build refuses to run |
   | `"feature"` | `feature-<topic>` | `media/demos/features/<topic>.gif` |
   | `"plugin"` | `plugin-<name>` | `media/demos/plugins/<name>.gif`, see [DEMOS_PLUGINS.md](DEMOS_PLUGINS.md) |
   | *(none)* | anything | nothing is built from it automatically |

   No group means no compose step picks it up — which is right for a demo like
   `overview`, whose stills are used directly.
4. A tour chapter's script goes in `demo_scripts_tour.py` rather than
   `demo_scripts.py`, to keep both under the project's 300-line limit.
5. Every demo receives `demo_Theme_default.css`. For a standalone `feature-*`
   or `plugin-*` clip, choose `demo_Theme.css` instead by adding its id to the
   override lines in `run_fman_demo.bat`. The compose step picks up every demo
   in the group, and `{short}` names the output.
6. Preview it, check its side effects, then record and build:
   `tools\demos_record.bat --demo <id> --compose`.

## Troubleshooting

| symptom | cause | fix |
|---------|-------|-----|
| `ModuleNotFoundError: fbs_runtime` | wrong interpreter — the deps are in one interpreter's user site-packages | set `FMAN_PYTHON` to that `python.exe` |
| the demo runs but nothing after step N takes effect | a dialog still had focus, or a prompt was typed into before it selected its prefill | longer `Pause` before typing; check the dialog table above |
| a filter finds nothing right after the demo created a file | the pane hasn't re-listed | `PressKey('Ctrl+R')` before filtering |
| a photo viewer or media player opens mid-recording | `Return` was pressed on a file the cursor happened to be on | fix the cursor position; never press Return on a non-directory, non-`.zip` |
| the palette runs the wrong command | a shorter command title matched the query first | lengthen the query; see the table above |
| the text in a `feature-*` or `plugin-*` GIF is too small to read | it uses the default demo font CSS instead of the larger standalone variant | add its id to the `demo_Theme.css` override lines in `run_fman_demo.bat` and re-record |
| a clock/monitor overlay is visible in every frame | an always-on-top desktop widget | close it and re-record; the capture is a screen region |
| file names or window contents show faintly *through* fman | a window was left behind fman while the script had turned it translucent | check the minimize count the tool logs — a zero on a bad take is the tell; a window pinned always-on-top survives the minimize and has to be closed by hand |
| a video demo records a download dialog | libmpv isn't cached in the demo profile | copy `libmpv-2.dll` into `%TEMP%\fman-demo-profile\Local\libmpv\` |
| `Demo exceeded 300s cap` | one script is too long | split it into chapters |
| `No demo event for 60s` | a long stretch with no `Screenshot` step | add `Screenshot` heartbeats or shorten the chapter |
| the recording is huge or the machine swaps | frames are all held in RAM | shorter chapters, or a lower `fps` in `fman.json` |
| the clip plays too fast (a 20 s demo lasts 10 s) | capture couldn't hit the configured `fps` — an animated theme behind the window is enough — and the exporter writes the frames it got at the configured rate | lower the demo's `fps` in `fman.json` to what the machine actually captures (frames ÷ scripted seconds), then re-record. The GIF's own `fps` is a separate knob in its compose step |
| a `verify` check fails a run that looked fine | the demo played but a step didn't land — a dialog stole focus, a viewer never got it | check the evidence table under [Preview a demo](#preview-a-demo-without-the-tool); the failing check names the file it wanted |
| `--compose tour` says a clip is missing | that chapter wasn't recorded | record it; the message names the exact command |
| `--compose tour` says Remotion is not installed | `npm install` was never run in the tool's `composer/` | run it once, see [Install](#install-once) |
| `--compose` refuses to start, naming a chapter with no caption | a `"group": "tour"` demo has no `caption` in `fman.json` | add it; an untitled chapter cannot ship |
| a compose step builds nothing and says the group matches no demo | the demo's `group` is missing or misspelled | fix it in `fman.json`; `--list` shows every demo's group |
| a theme is missing from the themes GIF | its still was never written — the typed name matched another theme first | lengthen or rename; see [The themes demo](#the-themes-demo) |
| a still shows the wrong theme | same cause, but the file name says otherwise | as above; the file count alone won't catch it |

Full step reference: the connector repo's `docs/WRITING_DEMOS.md`; full
app-side contract: the tool repo's `docs/AUTOMATION_INTERFACE.md`.
# Large local folder stills

Demo 61, `visual-large-local-folder`, seeds a disposable local folder with 5,000
files and captures `large-local-folder-top` and `large-local-folder-bottom`.
The stills show file names, populated Size and Modified columns, and navigation
from the first to the last row. They help visual review judge large-list
rendering; they do not measure listing speed.

# FileMention limit stills

Demos 62 (`visual-file-mention-limit`) and 63
(`visual-file-mention-default`) cover the @ file-search result that the large
folder listing stills cannot show. Both create 250,000 real fixture files
after fman connects to the recorder, wait for the pane to display exactly
250,000 rows, then open Go To and type `@file_`. Demo 62 uses a fresh profile
with `quicksearch_progress=count` and `file_index_max_entries=200000`; demo 63
uses the same progress setting and leaves the shipped 1,000,000-entry default
in place.

Record them with `cmd /c tools\demos_record.bat --demo 62 --stills-only
--output <folder>` and the same command with `--demo 63`. The isolated profile
is created under `%TEMP%\fman-file-mention-<id>-<unique suffix>`; an existing
profile is refused. `file-mention-limit-listing` and
`file-mention-default-listing` show the populated pane. The matching
`file-mention-limit-goto` and `file-mention-default-goto` stills show Go To
before typing. The corresponding
`*-result` still is uploaded only after the visible FileMention title, `@file_`
query and localized progress text settle, with the busy indicator hidden.
Waiting heartbeats reuse `file-mention-limit-waiting` or
`file-mention-default-waiting`; a missing settled result produces
`file-mention-limit-timeout` or `file-mention-default-timeout` and fails the
recording.

Pane rows, the index count and settled completion are different facts. A
`checking` count can appear even with a fresh profile and does not prove that a
stored cache was used. The screenshots establish visible state only; they do
not establish indexing speed. The app uploads Qt-rendered stills directly, so
the focused captures remain available when native screen capture is
unavailable. The earlier large-folder listing demo remains focused on list
rendering and navigation.

# macOS first-run setup prompt

# Compact and thumbnail selection

Demo 66 (`visual-compact-selection`) and demo 67
(`visual-thumbnail-selection`) each capture five states: no files selected,
the two JPEGs selected by `*.jpg`, the two text files selected after
inverting, no files selected after deselecting `*.txt`, and no files selected
after selecting the JPEGs again and running Deselect. The row cursor highlight
is separate from file selection; inspect the selection marks on the rows.

Record with `tools\demos_record.bat --demo 66 --stills-only --output <folder>`
and the same command with `--demo 67`. The fixture folder contains exactly two
JPEGs and two text files. These Qt-uploaded stills exercise the current source
run and show the visible result of each command; they do not prove behavior in
other file views or on a frozen build. Existing thumbnail layout and compact
delete demos do not run selection commands, so their images cannot validate
select-by-pattern, invert, or deselect forwarding.

Demo 65, `visual-macos-first-run-setup`, captures
`macos-setup-welcome`, `macos-setup-prompt` and
`macos-setup-browser-request`. Record it with
`tools\demos_record.bat --demo 65 --stills-only --output <folder>` (set
`FMAN_NO_PAUSE=1` for unattended recording). On Windows, it drives the real
tutorial and setup alert while simulating the macOS condition. It intercepts
the tutorial's browser request, opens no browser, and labels the final still
`Intercepted browser request` with the observed URL. The Qt-rendered stills
show the prompts and dispatched address; they do not establish native Mac
appearance or browser/site behavior. Check those on a Mac with a fresh profile.

Demo 68, `visual-locked-delete-trash`, and demo 69,
`visual-locked-delete-permanent`, hold one and two disposable files open with
owned hidden PowerShell helpers. Each captures the real error, the state after
Close, the second end-process offer, the released files, and the final delete.
The 10 Qt stills per demo are named
`locked-delete-{trash|permanent}-{single|multiple}-{error|closed|end-offer|released|deleted}`.
The fixture removes only its unique temporary directory and ends only helper
processes it started. Record them with `cmd /c tools\demos_record.bat --demo
68 --stills-only --output <folder>` and the same command with `--demo 69`.
Inspect the Qt PNGs under `<folder>\demos\visual-locked-delete-trash\` and
`<folder>\demos\visual-locked-delete-permanent\`.

# Typing delay

Demo 71, `visual-typing-delay`, captures each waiting state in the same step
that sends the keystrokes. The default 150 ms scan delay controls when a new
search starts. The @ popup holds its visible rows for 500 ms after the last
keystroke, even if the latest search has already finished.

```bat
set "FMAN_NO_PAUSE=1"
tools\demos_record.bat --demo 71 --stills-only --output <absolute folder>
```

Find the images under `demos\visual-typing-delay\` in the output folder.

| Still | Must show |
| --- | --- |
| `typing-delay-files-before` | `@` with all files |
| `typing-delay-files-waiting` | `@notes` with the same rows and popup height |
| `typing-delay-files-result` | Only files matching `notes` |
| `typing-delay-files-empty-before` | A freshly opened `@` popup with all files |
| `typing-delay-files-empty-waiting` | `@zzzzzz-no-match` with the same rows and popup height |
| `typing-delay-files-empty-result` | `@zzzzzz-no-match` with no rows after the pause |
| `typing-delay-contents-before` | `#the` with matching lines |
| `typing-delay-contents-waiting` | `#the demo` with the same rows as before |
| `typing-delay-contents-result` | Fewer rows, matching both words |
| `typing-delay-filter-before` | The full file list with the cursor on `archive` |
| `typing-delay-filter-waiting` | `rep` in the filter box, the full list and the cursor still on `archive` |
| `typing-delay-filter-opened` | The `reports` folder with `summary.txt` |

The empty list is correct because no file or folder in the demo matches
`zzzzzz-no-match`. The stills verify the visible states. Judge the length of
the delay while typing in fman.

# Windows context menu

Demo 70, `visual-windows-context-menu`, records the optional **Windows** submenu
([WINDOWS_CONTEXT_MENU.md](WINDOWS_CONTEXT_MENU.md)). Another process draws that
menu, so Qt stills and the other demos cannot show it. Record it on an unlocked
desktop and leave the keyboard and mouse alone meanwhile:

```bat
set "FMAN_NO_PAUSE=1"
cmd /c tools\demos_record.bat --demo 70 --stills-only --output <absolute folder>
```

The images go to `<absolute folder>\demos\visual-windows-context-menu\`:

| Still | Shows |
| --- | --- |
| `windows-menu-off` | fman's ordinary menu while the setting is off |
| `windows-menu-root` | the menu with the setting on, with **Windows** at the bottom |
| `windows-menu-expanded` | the open **Windows** submenu |
| `windows-menu-nested` | a submenu inside it |
| `windows-menu-cancelled` | the file list after Escape, without the temporary selection |
| `windows-menu-focus-before` | the file list when it has the keyboard again |
| `windows-menu-focus-after` | the same list after one real Down key: the cursor is one row lower |
| `windows-menu-off-again` | the ordinary menu after the setting was turned off |

The root, expanded and nested stills are the pixels of the real menu windows. With
several open menus, one image combines them at their real positions. The others are
Qt stills. The submenu depends on the programs installed on the computer and can
differ between two openings.

**Keyboard focus.** The Down key is sent only while fman's window is in front, and
the recording never brings it to the front for this check. When no window or
another one is in front, the two focus stills are missing. The output then
contains `Keyboard focus: NOT VERIFIED`, even though the recording succeeds.
Only `Keyboard focus: verified` proves that the focus returned.

**Safety.** The recording sends keys only to the menu that the recorded fman
opened, and checks its window, thread and process before each one. It sends only
arrow keys and Escape there, so it never chooses an entry.

**Profile.** Each take has a profile of its own,
`%TEMP%\fman-windows-menu-<number>`, and folders of its own,
`D:\fman-demo\menu-<number>` (or below `FMAN_DEMO_SCRATCH`). The launcher removes
both when fman has ended. They stay behind only when the recording tool has to
kill the launcher. `windows_system_context_menu` and `right_button_selection` are
left out of the copied settings: the first still needs the menu off, and
right-button selection would swallow the right-click.

**Without a usable desktop.** This test opens the real menus on a hidden desktop.
Run it from the project folder:

```bat
set "PYTHONPATH=src\main\python;src\unittest\python"
set "FMAN_NATIVE_MENU_CAPTURE_OUTPUT=<absolute folder>"
cmd /c tools\unittest_with_timeout.bat -v fman_unittest.impl.system_context_menu.native_menu_capture_test
set "FMAN_NATIVE_MENU_CAPTURE_OUTPUT="
```

It writes the root, expanded and nested images of two openings directly into that
folder, with `evidence-<n>.txt` for their positions. Without the variable it keeps
no files. This shows only what the menus look like and that they close. A hidden
desktop has no foreground window, so it **cannot** show that the keyboard focus
returns to the file list. Treat the focus as unverified then, neither as passed nor
as broken.

## Item-colour menus and labels (demo 72)

`visual-item-colors` records the ordinary fman menu and label changes in Dark and
Windows 11 Light. Both panes open the same disposable fixture so each listing
shows the repaint. The launcher uses a fresh Core profile, English controls and
the bundled themes. The Windows system menu starts off.

```bat
set "FMAN_NO_PAUSE=1"
tools\demos_record.bat --demo 72 --stills-only --output <absolute folder>
```

Look in `demos/visual-item-colors/` below the output folder. Every name below
starts with `item-colors-` and ends with `-dark.png` or `-light.png`.

| Still | What to check |
| --- | --- |
| `layout-chooser` | Both layout choices are visible |
| `mixed-selection`, `commands-menu` | The folder and file are selected, and the menu offers **Set colour...** and **Clear colour** |
| `picker`, `labelled` | The picker shows six colours and **none**. Both names then appear red |
| `submenu-root`, `submenu-expanded`, `recolored` | **Colour** opens six direct choices and **Clear colour**. Choosing Blue changes the folder and preserves the red file label |
| `clear-menu`, `file-cleared` | Clearing the file leaves the blue folder label in place |
| `all-cleared` | The folder label clears through the submenu |

Each Qt screenshot shows the active popup or the main window. Read the
`mixed-selection` and `commands-menu` stills together, then use the
`submenu-root` and `submenu-expanded` pair to see the submenu in context.
Refer to the listings for visible label changes. The neutral file carries the
cursor in those listings so cursor paint leaves both names readable. These
stills cover the ordinary Qt menu on Windows. The native Windows menu,
foreground keyboard focus, Linux and label persistence require their own checks.

## Manual sync feedback (demo 73)

`visual-manual-sync` captures **Sync settings**, **Sync plugins**, and **Toggle
sync result dialog**. The Windows launcher copies DemoAccount into a fresh profile
with its own scratch folders and a null OS keyring. DemoAccount keeps its synthetic
login and remote settings in memory. It suppresses startup sync before the panes
open so that each captured result belongs to a manual command.

```bat
set "FMAN_NO_PAUSE=1"
tools\demos_record.bat --demo 73 --stills-only --output <absolute folder>
```

In `demos/visual-manual-sync/`, the `manual-sync-*-start.png` pictures show the
status while a fake request waits. The corresponding `*-result.png` pictures show
the results. The first settings run downloads synthetic command keywords. The
plugin inventory is empty. The later runs use the same fake account state and
show the up-to-date dialogs with the start message cleared. The
`manual-sync-dialog-on.png` and `manual-sync-dialog-off.png` stills show the
real toggle before and after the dialog runs.

Qt renders and uploads the PNGs, so this demo can run without desktop pixel
capture. The desktop recorder still requires a valid Windows window handle.
The focused demo test also exercises the Qt render path with the offscreen
platform. The launcher removes its profile and scratch folders on exit.
These stills cover the displayed feedback using the fake. Use the installed app
with an intact profile to check live account synchronization.

## Describe changes history (demo 74)

`visual-describe-changes` covers the initial **Describe changes** prompt,
which the general dialogs and feature commands demos do not open. The
Windows launcher uses a disposable profile and scratch folders, English
preferences, bundled themes, and the enlarged default demo font. It installs
DemoAccount for synthetic sign-in with an in-memory account and seeds three
saved descriptions from `DemoDescribeChanges/Core Settings.json`. The app
starts with a null OS keyring. The launcher removes its profile and scratch
folders when the take exits.

```bat
set "FMAN_NO_PAUSE=1"
tools\demos_record.bat --demo 74 --stills-only --output "<absolute folder>"
```

Look in `demos/visual-describe-changes/` under the output folder.

| Dark still | Windows 11 Light still | What to check |
| --- | --- | --- |
| `describe-changes-dark-history.png` | `describe-changes-light-history.png` | The full heading wraps, the input is blank, and all three descriptions and both buttons are visible. |
| `describe-changes-dark-filtered.png` | `describe-changes-light-filtered.png` | Typing `NAME DATE` leaves only “Add today's date to the name”. |
| `describe-changes-dark-empty.png` | `describe-changes-light-empty.png` | The unmatched query leaves no rows. The heading, input and buttons still fit. |
| `describe-changes-dark-filled.png` | `describe-changes-light-filled.png` | Down fills the saved description and leaves the prompt open. |

Qt uploads the stills directly. The recorder needs a valid Windows window
handle, even in stills-only mode. The offscreen prompt test can check layout
and keyboard behavior when recording is unavailable. The demo cancels each
prompt with Escape. It never submits a description or applies a file
operation. The stills cover the initial prompt with seeded history. Live AI
requests and results require separate evidence.
