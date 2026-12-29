# Large Directories

How a pane loads a directory with tens of thousands of entries, and what keeps
the rest of the app responsive while it does.

The reference case is a Windows `%TEMP%` folder with 37,328 entries, 35,673 of
them subfolders. Opening it used to make the **whole window** sluggish — the
cursor, typing, even the other pane — because both panes share one GUI thread
and the loading pane kept that thread busy.

## How a pane loads

Each pane's `Model` owns one worker thread. The worker does the file system
work and hands finished data to the GUI thread to commit.

1. **Listing.** `Model._init(...)` walks `iterdir(...)`. For every entry it
   loads the name and the value of the current sort column — on a local drive,
   one `os.stat` per entry.
2. **First commit.** The sorted rows are committed in one go. Only the rows
   that fit on screen are fully loaded at this point.
3. **Background load.** `_load_remaining_files(...)` then loads everything
   else — icon, size, modified date — for *every* row, not just the visible
   ones. It works in slices of 0.2 s and commits each slice on the GUI thread.

A slow file system gets one extra step: if the listing takes longer than 0.5 s,
`_init(...)` shows what it has so far instead of leaving the pane empty. That
is described in [WINDOWS_NETWORK_SUPPORT.md](WINDOWS_NETWORK_SUPPORT.md).

## What keeps it responsive

Five things, all in the GUI thread's path. The numbers are for 37,000 rows.

### The vertical header is `Fixed`

Every row has the same height, and `UniformRowHeights` computes it once. The
vertical header (hidden, but it still owns the row heights) used to be in
`ResizeToContents` mode all the same. In that mode Qt re-measures **every** row
whenever the model reports changed data — which the background load does five
times a second. Each pass was 37,000 calls into Python.

| Vertical header mode | GUI thread time per background commit |
|---|---|
| `ResizeToContents` | 0.33 s |
| `Fixed` | 0 s |

With a commit every 0.2 s costing 0.33 s, the GUI thread never caught up until
the last row was loaded. This was the lag that outlasted the listing.

A `Fixed` header never asks the view how tall a row is, so the view tells it:
`get_row_height()` calls `setDefaultSectionSize(...)` whenever it computes a new
height, and the icon-size handler recomputes right away. Ported from
RoyiFileManager 0.8.0 — see [ROYI_SYNC.md](ROYI_SYNC.md).

### A huge, fast listing is not streamed

The early rows of a slow listing are spliced in between the rows already shown,
and each gap that receives files costs one Qt insert. In a pane sorted by name
that is a handful of gaps. In a pane sorted by size or modified date the
listing order has nothing to do with the sort order, so nearly every file lands
in a gap of its own: thousands of inserts per flush, seconds of frozen GUI
thread.

So `_init(...)` only streams batches of up to `_INIT_BATCH_MAX_FILES` (1000)
files. More than that in 0.5 s means the file system is fast and the directory
is huge; the listing will be over in a few seconds anyway, and it is committed
once at the end.

The visible effect: a huge local folder shows the loading text until it is
completely listed (about 3 s for the reference folder) rather than filling in
after 0.5 s.

### New files are inserted as runs

`RecordFiles` is what adds files to a pane that already shows some: a streamed
batch, or a file created while you watch. It used to emit one insert per file.
It now sorts the new files, groups the ones that land in the same gap, and
inserts each group at once.

It also sorts by the sort value alone. Sorting `(sort value, file)` pairs
raised `TypeError` as soon as two new files had the same sort value, because
files cannot be ordered — easy to hit in a pane sorted by size.

### The key index is rebuilt lazily

`Rows` keeps a `key -> row number` dictionary so a file's row can be found
without searching. Every insert or removal used to shift the number of every
later row, in a Python loop: O(n) per call, and 91% of the time when thousands
of rows were inserted one after the other. An insert or removal now just drops
the dictionary; `find(...)` rebuilds it the next time someone asks.

### The listing fills the stat cache

`LocalFileSystem.iterdir(...)` uses `os.scandir` and stores each entry's stat
result in the cache used by the file columns and filters. On Windows 11 with
Python 3.14, for `C:\Windows\System32` (~5k entries):

| Method | Time |
|---|---:|
| `os.listdir` + `os.stat` per entry | 0.58 s |
| `os.scandir` + `DirEntry.stat()` | 0.006 s |

Windows does not provide usable `st_dev` and `st_ino` values in these cached
results. `_prepare_move(...)` and `samefile(...)` use `_os_stat(...)` when they
need those real device and inode numbers.

## Shell icons are fetched by the worker

On Windows, `QFileIconProvider.icon()` returns a lazy icon. The actual shell
lookup happens when Qt first paints it, on the GUI thread; repainting program
icons can ask the shell again. In a current Windows 11 profile (Qt 5.15.2,
PyQt5 5.15.11, Python 3.14), listing ordinary folders took under 5 ms, while
the first GUI-thread pixmap pass took seconds in cold shell caches. Painting
one screen of System32 program rows took 42–54 ms per paint with lazy icons,
versus 5–6 ms with finished pixmaps.

| Directory | Entries | `os.listdir` | `os.stat` all | Shell icon provider | First `pixmap()` pass | Repaint `pixmap()` pass |
|---|---:|---:|---:|---:|---:|---:|
| `C:\Windows\System32` | 5272 | 2.6 ms | 110 ms | 6.7 ms | 3178 ms | 765 ms |
| `C:\Windows` | 127 | 0.2 ms | 2.6 ms | 0.2 ms | 256 ms | 10 ms |
| Downloads, cold shell cache | 34 | 0.1 ms | 4.7 ms | 0.1 ms | 3561 ms | 11 ms |
| Downloads, warm shell cache | 34 | – | – | – | 64 ms | 10 ms |
| fman source directory | 57 | 0.1 ms | 0.7 ms | 0.1 ms | 14 ms | 0.1 ms |

`ShellIconProvider` now asks the shell and materializes 16, 32 and 48 px
pixmaps in the pane worker. Ordinary files share a finished icon per suffix;
folders and `.exe`, `.lnk` and `.ico` retain their own icons. A lock serializes
the two panes' calls into Qt's shared shell helper thread. At the 64 px view
cap, Qt scales the 48 px pixmap; add another size if that looks soft.

Repeat the profile in a Windows desktop session (the first run after boot
measures a cold shell cache):

```bash
uv run python tools/profile_directory_phases.py "C:\Windows\System32" "%USERPROFILE%\Downloads"
```

The tool separates enumeration, stat, lazy icon lookup, first and second
pixmap passes, worker-side materialization and table painting. It also checks
that every materialized 16 px image matches Qt's lazy icon.

## Known remaining slow paths

Not fixed, because none of them blocks the GUI thread for long. Measure before
changing any of them: `python -m fman.main --profile`.

- **Every row is loaded in the background**, visible or not. Several seconds of
  worker time, competing with the GUI thread for the interpreter lock.
- **Every pane reloads when fman becomes the active window** — the stand-in for
  a file watcher, which fman does not run on Windows. A reload clears the
  directory's cache and repeats the listing and the load of every row.
- **A changed local folder reloads the same way** on Windows, also while fman is
  in the background. An unchanged one costs a single `os.stat` every two
  seconds. See [FOLDER_REFRESH.md](functions/FOLDER_REFRESH.md).

## Implementation

- `src/main/python/fman/impl/view/__init__.py` —
  `FileListView._init_vertical_header()` sets the header to `Fixed`.
- `src/main/python/fman/impl/view/uniform_row_heights.py` —
  `get_row_height()` and `_on_icon_size_changed(...)` hand the height to the
  header.
- `src/main/python/fman/impl/model/model.py` — `_INIT_BATCH_SECS`,
  `_INIT_BATCH_MAX_FILES` and the flush in `_init(...)`.
- `src/main/python/fman/impl/model/record_files.py` — `RecordFiles.__call__()`
  groups the inserts.
- `src/main/python/fman/impl/model/table.py` — `Rows`, the lazy `_keys`.
- `src/main/python/fman/impl/model/shell_icons.py` — materializes Windows shell
  icons in the pane worker.
- `src/main/resources/base/Plugins/Core/core/fs/local/__init__.py` — lists local
  folders and fills the stat cache.
- `src/main/resources/base/Plugins/Core/core/fs/local/transfers.py` — uses real
  device numbers for same-drive move decisions.
- `tools/profile_directory_phases.py` — measures directory loading and icon
  painting phases.

## Tests

- `src/main/resources/base/Plugins/Core/core/tests/fs/test_local.py` — stat
  cache prefill, stat fallbacks, same-file checks and same-drive moves.

```bash
powershell -Command "cd 'D:\GIT\BenjaminKobjolke\fman'; cmd /c '.\tools\run_model_tests.bat'"
powershell -Command "cd 'D:\GIT\BenjaminKobjolke\fman'; cmd /c '.\tools\run_view_tests.bat'"
```

- `test_model.py` — `ModelRecordFilesTest.test_new_files_are_inserted_as_runs`,
  `test_new_files_with_equal_sort_values`;
  `InitStreamsFilesTest.test_huge_fast_listing_commits_once`.
- `test_table.py` — `RowsFindTest`: `find(...)` after insert, remove, move and
  update.
- `test_shell_icons.py` — Windows shell icon caching, materialization and
  worker-thread loading.
- `uniform_row_heights_test.py` — the header gets the row height, also after
  the icon size changes. A `*_test.py` file: it needs a `QApplication` of its
  own and stays out of `python build.py test`.

None of these measures time. To check the effect by hand, open a folder with
tens of thousands of entries, then move the cursor, type, and use the other
pane while and after it fills. Repeat with the pane sorted by modified date,
and after switching away from fman and back.
# Visual coverage

Demo 61 (`visual-large-local-folder`) captures the first and last rows of a
5,000-file local fixture. Its `large-local-folder-top` and
`large-local-folder-bottom` stills show names and populated Size/Modified
columns. The focused cache-reuse regression test establishes that metadata
reads avoid fallback stat calls after listing. Neither the test nor the images
establish a measured wall-clock speedup; the existing directory profile
measures direct `listdir`/`stat` calls rather than `LocalFileSystem.iterdir`.
Same-drive move validation remains with source todo #20522's validation task.

## Cumulative scrolling diagnostic (upstream #766)

`tools/profile_scrolling.py` drives the real left pane through batched Down and
Up keys, opens a separate 32-file folder before and after the long traversal,
then restarts the same isolated profile and measures it again. The diagnostic
is deliberately limited to the first 500 rows of a 5,000- or 20,000-file
fixture. It runs up to five cycles over five minutes, with a minimum of two
cycles, and records JSON after each completed cycle. Run each command with a
new output directory:

```powershell
uv run python tools/profile_scrolling.py --count 5000 --output tickets/21322/profiling/5000-plain-new1000 --window 1000x700
uv run python tools/profile_scrolling.py --count 5000 --output tickets/21322/profiling/5000-plain-new1280 --window 1280x800
uv run python tools/profile_scrolling.py --count 20000 --output tickets/21322/profiling/20000-plain-new1000 --window 1000x700
uv run python tools/profile_scrolling.py --count 20000 --output tickets/21322/profiling/20000-plain-new1280 --window 1280x800
uv run python tools/profile_scrolling.py --count 20000 --profiled --output tickets/21322/profiling/20000-profiled-new1000 --window 1000x700
uv run python tools/profile_scrolling.py --count 20000 --profiled --output tickets/21322/profiling/20000-profiled-new1280 --window 1280x800
```

The six runs completed on Windows at build 1.9.10, checkout commit `82756930`,
with a 3840x2328 available desktop. Each had five cycles. Times below compare
the first and last cycle over 499 row moves; profiled rows include cProfile
overhead and are not comparable to plain timings.

| Files | Window | Mode | Down first → last (s) | Up first → last (s) | Restart Down (s) |
|---:|:---:|:---:|---:|---:|---:|
| 5,000 | 1000x700 | plain | 2.77 → 14.73 | 5.42 → 15.21 | 2.08 |
| 5,000 | 1280x800 | plain | 2.26 → 17.26 | 4.35 → 18.68 | 2.09 |
| 20,000 | 1000x700 | plain | 2.09 → 15.47 | 3.99 → 16.50 | 1.98 |
| 20,000 | 1280x800 | plain | 2.46 → 15.67 | 4.15 → 16.24 | 2.21 |
| 20,000 | 1000x700 | profiled | 4.71 → 14.08 | 4.94 → 15.84 | 2.06 |
| 20,000 | 1280x800 | profiled | 4.11 → 16.24 | 5.74 → 19.46 | 2.08 |

Plain 499-row batch rates declined across cycles, while the restart traversal
returned near the first-cycle duration. Small-folder probes took 0.28–0.59 s
before the large traversal and 3.27–4.48 s after it; after restart they took
0.50–0.53 s. This reproduces a session-age slowdown in this matrix and its
recovery after restart. The 500-row cap does not reproduce the original
full-folder, held-arrow interaction, and batch timings include loopback API
overhead. The evidence supports a cumulative rendering/session problem but
does not identify a cause or establish that a production fix is appropriate.
The profiled runs' cProfile output is diagnostic evidence only; Python
profiling cannot attribute native Qt work or worker/GIL contention by itself.
Across plain runs, per-direction process CPU rose from 2.4–5.4 s in cycle one
to 14.1–18.5 s in cycle five. RSS changes per pass stayed between 0 and 0.3 MB;
handle changes varied from 22 to 119 in Down passes and 95 to 101 in Up passes.
Plain per-batch median/P95 latency ranges moved from 0.071–0.170/0.113–0.287 s
to 0.460–0.584/0.518–0.809 s across directions and window sizes.
The profiled runs also show time in `FileListView.paintEvent`, delegate paint,
cursor movement and model cell loading, but those cumulative profiles include
the driver's HTTP requests and waits, so they do not prove which work causes
the slowdown. No narrowly attributable production fix is established.
