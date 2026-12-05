# Miller columns

Miller columns are an alternate view inside one pane. Choose **Toggle Miller columns view** in
the command palette to switch the active pane between its usual view and Miller columns.

Each column lists one folder. Selecting a folder immediately adds its contents in the next
column; selecting a different folder replaces the columns to its right. The current column
continues to use fman's file selection, keyboard navigation, context menu, and file activation.
Use the horizontal scrollbar to reach columns that do not fit in the pane.

**Toggle Miller columns previews** controls the optional final preview column. It is off by
default and its value is saved in `Core Settings.json`. When enabled, supported files use the
same thumbnail preview policy as the thumbnail view. Files without a supported preview do not
show preview content. Opening a file still uses its existing viewer.
