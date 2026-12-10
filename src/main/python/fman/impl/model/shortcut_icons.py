"""Icons for Windows shortcut (.lnk) files, read without resolving the target.

QFileInfo treats a .lnk as a symlink: isDir() and friends - which Qt's own icon
engine asks - stat the shortcut's target. For a shortcut to an unreachable
network share that blocks for about 21 s per file (upstream #729).
SHGetFileInfoW draws the same icon from the shortcut file alone.
"""

import ctypes
from ctypes import wintypes
from fman.impl.model.shell_overlays import SHFILEINFO, SHGFI_ADDOVERLAYS, \
	SHGFI_ICON, SHGFI_LARGEICON, SHGFI_OVERLAYINDEX, SHGFI_SMALLICON, \
	SHGFI_SYSICONINDEX
from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QIcon

# The flags Qt's QWindowsFileIconEngine passes, so a local shortcut looks
# exactly as before.
_SHGFI_FLAGS = \
	SHGFI_ICON | SHGFI_SYSICONINDEX | SHGFI_ADDOVERLAYS | SHGFI_OVERLAYINDEX
_SHGFI_SIZES = (SHGFI_SMALLICON, SHGFI_LARGEICON)
_MIN_LARGEST_SIZE = 48


def shortcut_icon(path: str) -> QIcon:
	"""The shell's small and large icon for the shortcut at native `path`."""
	import pythoncom
	from PyQt5.QtWinExtras import QtWin
	# SHGetFileInfoW needs COM on this thread; repeated calls are harmless.
	pythoncom.CoInitialize()
	shell32 = ctypes.WinDLL('shell32')
	user32 = ctypes.WinDLL('user32')
	user32.DestroyIcon.argtypes = (wintypes.HICON,)
	result = QIcon()
	for size_flag in _SHGFI_SIZES:
		info = SHFILEINFO()
		shell32.SHGetFileInfoW(
			path, 0, ctypes.byref(info), ctypes.sizeof(info),
			_SHGFI_FLAGS | size_flag
		)
		if info.hIcon:
			try:
				result.addPixmap(QtWin.fromHICON(info.hIcon))
			finally:
				user32.DestroyIcon(info.hIcon)
	largest = max(result.availableSizes(), key=QSize.width, default=None)
	if largest is not None and largest.width() < _MIN_LARGEST_SIZE:
		# shortcut: 48 px is the large icon upscaled, read the shell's
		# SHIL_EXTRALARGE image list if zoomed shortcuts look soft.
		result.addPixmap(result.pixmap(largest).scaled(
			_MIN_LARGEST_SIZE, _MIN_LARGEST_SIZE, Qt.KeepAspectRatio,
			Qt.SmoothTransformation
		))
	return result
