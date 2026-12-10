"""Windows known folders by their `shell:` name, as the Run dialog opens them.

Windows' Known Folder Manager owns the name table (`startup`, `SendTo`,
`Local AppData`, ...), so fman keeps no copy of it and moved or redirected
folders still resolve to where they really are.
"""

import os

SHELL_PREFIX = 'shell:'

def is_shell_name(query: str) -> bool:
	return query.lower().startswith(SHELL_PREFIX)

def known_folder_path(name: str) -> str | None:
	# Imported late like core/elevation.py: Windows only.
	import pythoncom
	from win32com.shell import shell
	# Commands run on a worker thread, where nobody has initialized COM yet.
	pythoncom.CoInitialize()
	try:
		manager = pythoncom.CoCreateInstance(
			shell.CLSID_KnownFolderManager, None,
			pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IKnownFolderManager
		)
		folder = manager.GetFolderByName(name)
		# An unknown name gives None here:
		return folder.GetPath() if folder is not None else None
	except pythoncom.com_error:
		# Virtual folders such as the Recycle Bin have no folder on disk.
		return None

def resolve_shell_name(query: str) -> str | None:
	"""`shell:<name>[\\subpath]` -> the folder's path, or None."""
	name, _, rest = query[len(SHELL_PREFIX):].replace('/', '\\').partition('\\')
	path = known_folder_path(name.strip())
	if path is None:
		return None
	return os.path.join(path, rest) if rest else path
