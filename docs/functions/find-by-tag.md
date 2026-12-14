# Find by comment and Find by colour

Search [file comments](../FILE_COMMENTS.md) and [folder colors](folder-colors.md)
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
2. The list shows every coloured folder below the current folder, as
   `relative/path` with its colour beside it. Type words to narrow it: they
   match the path and the colour, so `green` keeps only the green folders.
3. Press **`Enter`**. The folder's parent opens with the cursor on it.

The first row, **Show only one colour…**, asks for a colour (red, orange,
yellow, green, blue or purple) and then lists only the folders with that
colour.

The current folder itself is not listed, and neither are colored folders that
were moved or deleted outside fman. When no folder below is coloured, or none
has the picked colour, the status bar says so.
