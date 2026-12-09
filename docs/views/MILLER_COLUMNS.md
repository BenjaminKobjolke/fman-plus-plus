# Miller columns

Miller columns are an alternate view inside one pane. Choose **Toggle Miller columns view** in
the command palette to switch the active pane between its usual view and Miller columns.

Each column lists one folder. Selecting a folder immediately adds its contents in the next
column; selecting a different folder replaces the columns to its right. The current column
continues to use fman's file selection, keyboard navigation, context menu, and file activation.
Use the horizontal scrollbar to reach columns that do not fit in the pane.

fman remembers the view when it closes. On the next start, a pane that was in Miller columns
reopens with the same columns, and the same column is active. If a saved folder no longer
exists, the columns stop before it. If the first folder is gone, the pane opens the nearest
existing parent folder. A folder given on the command line opens alone, in Miller columns. In
incognito mode, fman restores only the folder that was open when incognito mode began.

Right and Tab move to the next column, Left and Shift+Tab to the previous one. On the last
column Tab (and on the first column Shift+Tab) switches to the other pane as usual; with only
one pane visible, they stay inside the columns and do nothing at the ends. To keep Tab
and Shift+Tab inside the columns, set `"miller_columns_tab_switches_pane": false` in
`Core Settings.json`; the setting is read when fman starts.

**Toggle Miller columns previews** controls the optional final preview column. It is off by
default and its value is saved in `Core Settings.json`. When enabled, supported files use the
same thumbnail preview policy as the thumbnail view. Files without a supported preview do not
show preview content. Opening a file still uses its existing viewer.
