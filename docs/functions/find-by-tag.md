# Find by comment and Find by colour

Search [file comments](../FILE_COMMENTS.md) and [colour labels](folder-colors.md)
like tags: two command palette entries list what is commented or coloured below
the current folder.

Both work in local folders only. They have no default shortcut; bind one in
**Key Bindings.json** if you use them often.

## Find by comment

1. Run **Find by comment** from the command palette.
2. Type part of a comment. The list shows every file and folder below the
   current folder whose comment matches, as `relative/path` with the comment's
   first line beside it. An empty query lists every commented item.
3. Press **`Enter`**. A folder opens; for a file, its folder opens with the
   cursor on it.

Matching is case-insensitive and looks at the whole comment, every line of a
multi-line comment included. The best matches come first: the typed text as
it is, then every typed word in any order, then the typed letters in order.

### Tags

A tag is plain comment text. Comment two files `#export`, then search for
`#export` from a parent folder to find both. The search is a substring
search, so `#export` also finds `#exports`.

### Walk and limits

The folders are read level by level while the popup is open, like the
[file mention popup](file-mention.md) (`@`): near hits show up first and the
list grows as the walk goes on. Only folders holding a `descript.ion` are
read for comments. The folders listed in `file_mention_excluded` are skipped,
and the walk stops after 200,000 commented items.

## Find by colour

1. Run **Find by colour** from the command palette (typing `folder color`
   or `tag` finds it too).
2. The list shows existing files and folders with manual labels below the
   current folder, as `relative/path` with the label colour beside it. Type
   words from the path or colour to narrow the results.
3. Press **`Enter`** to open the result's parent and place the cursor on the
   item. This also applies to folder results.

The first row, **Show only one colour…**, asks for a colour (red, orange,
yellow, green, blue or purple) and then lists only the items with that colour.

The search excludes the current folder itself and stored paths that no longer
exist. If there are no labelled items below the current folder, or no items
with the chosen colour, the status bar says so.
