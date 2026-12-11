# File coloring

File coloring gives file names a color based on their extension. It is off by default. Run **Toggle file coloring** in the command palette to turn it on or off; the command applies the setting in both panes and reports the new state.

## Core settings

These options live in `Core Settings.json`:

| Setting | Default | Effect |
|---------|---------|--------|
| `file_coloring` | `false` | Enables the built-in file color rules. Use **Toggle file coloring** to change it while fman is running. |
| `file_color_rules` | See below | Ordered list of filename patterns and colors. The first matching rule wins. |
| `flag_disguised_programs` | `true` | Shows programs named like documents in the warning color, also with file coloring off. See [Disguised programs](#disguised-programs). |
| `confirm_disguised_programs` | `true` | Asks before opening a program named like a document. See [Disguised programs](#disguised-programs). |

Example:

```json
{
  "file_coloring": true,
  "file_color_rules": [
    {"patterns": ["*.jpg", "*.png", "*.svg"], "color": "file_image_fg"},
    {"patterns": ["*.zip", "*.7z", "*.rar"], "color": "#fd971f"},
    {"patterns": ["*.exe", "*.bat", "*.ps1"], "color": "pane_new_fg"}
  ]
}
```

Patterns use case-insensitive filename matching and support shell-style wildcards such as `*.png`. A color can be a hex value or a theme color name; theme names follow the active theme. The default rules use the `file_image_fg`, `file_archive_fg`, `file_media_fg` and `file_program_fg` theme tokens, so their colors follow the active theme. The default rules cover common image, archive, audio/video and program extensions. Invalid settings use the defaults, and malformed rules are ignored.

The file color replaces the ordinary text color. Hidden files remain faded, and file-age shading remains layered over the color. Selected files and the row under the cursor keep their usual colors. See [File coloring in the plugin API](../PLUGINS_API.md#file-coloring) to color files from a plugin.

When an icon set is active, its icons follow the same coloring choice. With
file coloring on, files matched by a rule use that rule's category color;
unmatched files and folders use the active theme's `file_icon_fg` and
`folder_icon_fg`. With file coloring off, all icon-set files and folders use
those theme icon colors. The separate **Set icon color** choice overrides
both. System icons are provided by the operating system and are not tinted.

To color a single folder by hand instead of by extension, see [Folder colors](folder-colors.md).

## Disguised programs

A program whose name pretends to be a document, such as `invoice.pdf.exe` or `photo.jpg.scr`, is a common malware trick. fman flags a name when its last extension is a program extension and the one before it is a document or media extension:

- Program extensions: `exe`, `scr`, `bat`, `cmd`, `com`, `pif`, `ps1`, `msi`, `vbs`, `js`, `jar`, `hta`, `lnk`.
- Document and media extensions: `pdf`, `doc`, `docx`, `xls`, `xlsx`, `ppt`, `pptx`, `odt`, `rtf`, `txt`, `csv`, `jpg`, `jpeg`, `png`, `gif`, `bmp`, `mp3`, `mp4`, `wav`, `avi`, `mov`, `zip`, `rar`, `7z`.

Such a name shows in the `file_disguised_fg` theme color. This warning comes before folder colors and the file color rules, and it shows even with file coloring off. Run **Toggle disguised program color** in the command palette to turn it on or off (`flag_disguised_programs`).

Opening one with Enter, a double-click or **Open selected files** first asks whether to run it, with **No** preselected. Answering No leaves that file unopened; other files open as usual. Run **Toggle disguised program warning** to turn the question on or off (`confirm_disguised_programs`).
