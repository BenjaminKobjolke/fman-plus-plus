# FMAN-Favorites test fixture

This is a disposable test double used by FMAN's isolated desktop UI driver. It
registers the harmless `go_to_favorite` command so the driver can check the
plugin command source label and Open plugin directory navigation.

This fixture is not the real FMAN-Favorites plugin and does not implement its
favorites, layouts, or home-directory behavior. Its command only displays a
status message and reads or writes no user files or external resources.
