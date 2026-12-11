# Set window glass

Blurs the desktop behind fman's window (Windows *acrylic*), while file names,
icons and all other text stay fully opaque. From the
[command palette](../COMMAND_PALLETTE.md); applied immediately, remembered
across restarts.

## Usage

1. Press **`Ctrl+Shift+P`** and run **"Set window glass"**.
2. A quicksearch list offers **Theme default**, **Off**, **Light**,
   **Medium** and **Strong**. The level in use is preselected and marked
   `current`.
3. Pick one (Enter, or click). The window turns to glass right away.

The strength is how much of the theme's own background colors stays over the
blur: **Light** keeps 85 %, **Medium** 70 % and **Strong** 50 %. The tab row,
path bar, column header and status bars use their own theme colors at the same
strength as the file list. **Off** is the ordinary opaque window. The cursor
row keeps its fill at every strength.

**Theme default** drops your choice again, so the active theme decides — see
[Themes](../THEMES.md#glass). No bundled theme turns glass on, so for them
Theme default means off.

## When it cannot show

The command checks first and, instead of the list, shows a message saying
why when glass cannot work. Nothing changes then:

- **Not Windows 11, version 22H2 or later** (also macOS and Linux). Windows
  10 is not supported.
- **Windows "Transparency effects" are off** (Settings > Personalization >
  Colors). Switch them on, then run the command again.
- **The title bar is hidden.** A frameless window gets no blur from Windows;
  show it with **Toggle title bar** first. Hiding the title bar later drops
  the glass and brings it back when the bar is shown again.

## Commands

| Command name        | Palette label     | Default key binding |
|----------------------|--------------------|----------------------|
| `set_window_glass`   | Set window glass   | none (palette only)  |

*Glass*, *blur*, *acrylic*, *frosted* and *transparent background* find it
too — they are hidden keywords. See
[the command palette](../COMMAND_PALLETTE.md#hidden-search-keywords).

## Notes

- **Glass beats opacity.** Windows gives a faded window no blur, so while
  glass shows, the window is drawn at full opacity. Your saved
  [window opacity](window-opacity.md) is kept and comes back when glass is
  off; **Set window opacity** says so when you pick one while glass is on.
- **Only the main window is glass.** Alerts and progress dialogs stay
  opaque.
- **Your setting beats the theme's**, like opacity: it survives every theme
  switch until you pick **Theme default**.

## Where it lives

- Command: `Plugins/Core/core/commands/theme.py` (`SetWindowGlass`)
- Levels and strengths: `fman/impl/glass.py`; what Windows can do and the
  backdrop itself: `fman/impl/window_glass.py`
- Resolution: `fman/impl/theme_controller.py` (`ThemeController`); applying
  it to the window: `MainWindow.set_glass` in `fman/impl/widgets.py`
- Public API: `fman.get_window_glass()`, `fman.set_window_glass(value)`
  (`value=None` clears the override) and
  `fman.get_window_glass_unsupported_reason()`
- Saved as `window_glass` in `%APPDATA%/fman/Local/Settings.json`, beside
  `window_opacity`
