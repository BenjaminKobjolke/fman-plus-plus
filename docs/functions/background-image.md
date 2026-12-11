# Set background image

Puts a picture behind fman's window or one of its panes, from the
[command palette](../COMMAND_PALLETTE.md), without writing a theme file.
Applied immediately, remembered across restarts and theme switches.

## Usage

1. Put the cursor on a picture (PNG, JPEG, GIF, BMP, WEBP, ICO, SVG).
2. Press **`Ctrl+Shift+P`** and run **"Set background image"**.
3. Answer three short lists. The first entry of each is preselected, so
   pressing Enter three times gives a wallpaper behind the whole window.

| List | Entries (first is the default) |
|---|---|
| Show the image behind | **Whole window**, Every pane, Active pane, Left pane, Right pane |
| Fit | **Cover (fill, crop)**, Contain (fit inside), Tile, Original size |
| Opacity | **100%**, 75%, 50%, 30%, 15% |

When the cursor is not on a picture, or on one inside an archive or on FTP,
the command asks for a file first. The dialog starts in the pane's folder
when that is a local folder. Escape in the dialog or in any list cancels
without changing anything.

**Clear background image** drops your picture again. The active theme's own
images, if it has any, come back.

## Commands

| Command name             | Palette label           | Default key binding |
|---------------------------|--------------------------|----------------------|
| `set_background_image`    | Set background image     | none (palette only)  |
| `clear_background_image`  | Clear background image   | none (palette only)  |
| `set_background_blur`     | Set background blur      | none (palette only)  |

*Wallpaper*, *background* and *picture* find them too (hidden keywords, see
[the command palette](../COMMAND_PALLETTE.md#hidden-search-keywords)).

## Notes

- **Your picture replaces the theme's images**, the way your window opacity
  beats the theme's. It is not added to them.
- **The file is referenced, not copied.** When you move or delete it, the
  entry is ignored and the theme's images return.
- The anchor is always `center`. `stretch` and the other anchors stay
  available in theme files ([Themes](../THEMES.md#background-images)).
- The targets, fits and the way a pane image shows through file names are
  the same as for a theme's `backgrounds`; see
  [Themes](../THEMES.md#background-images).

## Where it lives

- Commands: `Plugins/Core/core/commands/background_image.py`
  (`SetBackgroundImage`, `ClearBackgroundImage`)
- Resolution and live application: `fman/impl/theme_controller.py`
  (`ThemeController`), validation in `fman/impl/background.py`
- Public API: `fman.set_background_image(path, target='window', fit='cover',
  opacity=1.0)` with an absolute `path`; `path=None` clears it. Raises
  `ValueError` for a missing file or an unknown target, fit or opacity.
- Saved as `background_image` in `%APPDATA%/fman/Local/Settings.json`,
  beside `theme` and `window_opacity`, in the shape of one `backgrounds`
  entry:

```json
"background_image": {
	"image": "C:\\Users\\me\\Pictures\\wall.jpg",
	"target": "window",
	"fit": "cover",
	"opacity": 1.0
}
```

## Background blur

Run **Set background blur** and choose **Off** or a strength from **10%**
through **100%**. The setting is saved as a percentage in the
`background_blur` key of `%APPDATA%/fman/Local/Settings.json`. The public API
provides `fman.get_background_blur()` and
`fman.set_background_blur(value)`, where `value` is a whole percentage from
0 to 100; pass `None` or 0 to turn blur off. Blur applies to theme background
images as well as your own image.
