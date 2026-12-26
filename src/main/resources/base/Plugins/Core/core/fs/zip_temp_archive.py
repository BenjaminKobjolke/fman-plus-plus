"""Clean up the work file a killed 7-Zip process leaves next to an archive."""
from fman import PLATFORM
from fman.url import as_os_path, as_url
from pathlib import Path

import os.path

# 7-Zip commands that rewrite an existing archive in place:
_7ZIP_UPDATE_COMMANDS = ('a', 'd', 'rn', 'u')

def remove_7zip_temp_archive(args, cwd=None):
	"""
	While updating an archive, 7-Zip writes a sibling '<archive>.tmp' and
	renames it when done. Interrupting it with Ctrl+C used to let it clean
	that up itself, but we cancel by killing the process - so remove the
	leftover here.
	"""
	operands = [arg for arg in args if not arg.startswith('-')]
	if len(operands) < 2 or operands[0] not in _7ZIP_UPDATE_COMMANDS:
		return
	temp_archive_path = os.path.join(cwd or '.', operands[1] + '.tmp')
	if PLATFORM == 'Windows':
		# Native path: adds the extended-length prefix for long paths.
		temp_archive_path = as_os_path(as_url(temp_archive_path))
	temp_archive = Path(temp_archive_path)
	try:
		temp_archive.unlink()
	except OSError:
		# Never existed, or 7-Zip removed it / still holds it open. Leaving a
		# stray .tmp behind must not break canceling.
		pass
