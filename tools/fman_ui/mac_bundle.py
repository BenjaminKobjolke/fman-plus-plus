"""Validate a frozen macOS fman.app and read its version for the UI driver.

Unlike a Windows build folder, an .app legitimately contains symlinks: every
Qt framework PyInstaller bundles links its current version. They are accepted
as long as they stay inside the app; a link leaving it could make the copied
session run or read files the driver does not own.
"""

import os
from pathlib import Path
import plistlib

APP_SUFFIX = '.app'
EXECUTABLE_IN_APP = Path('Contents') / 'MacOS' / 'fman'
INFO_PLIST_IN_APP = Path('Contents') / 'Info.plist'
NOT_AN_APP_MESSAGE = '--frozen-exe must name fman.app or its Contents/MacOS/fman.'


def app_root_of(path: Path) -> Path:
	"""Return the .app folder for a given .app or its main executable."""
	if path.suffix == APP_SUFFIX:
		app = path
	elif path.parts[-3:] == EXECUTABLE_IN_APP.parts:
		app = path.parents[2]
	else:
		raise ValueError(NOT_AN_APP_MESSAGE)
	if app.suffix != APP_SUFFIX or app.is_symlink() or not app.is_dir():
		raise ValueError(NOT_AN_APP_MESSAGE)
	executable = app / EXECUTABLE_IN_APP
	if executable.is_symlink() or not executable.is_file():
		raise ValueError(NOT_AN_APP_MESSAGE)
	return app


def reject_links_leaving(app: Path) -> None:
	root = app.resolve()
	for current, directories, files in os.walk(app, followlinks=False):
		for name in (*directories, *files):
			path = Path(current) / name
			if path.is_symlink() and not path.resolve().is_relative_to(root):
				raise ValueError(
					'The fman.app bundle links to content outside the app: %s'
					% path)


def read_app_version(app: Path) -> str | None:
	try:
		with (app / INFO_PLIST_IN_APP).open('rb') as stream:
			return plistlib.load(stream).get('CFBundleShortVersionString')
	except (OSError, plistlib.InvalidFileException):
		return None
