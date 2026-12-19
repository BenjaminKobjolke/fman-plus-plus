"""Prepare child processes launched by a frozen Windows fman."""

import ctypes
import os

from fman.impl.util.frozen_path import remove_dirs_below


def prepare_frozen_environment(bundle_root: str) -> None:
	"""Remove PyInstaller search state inherited by child processes."""
	ctypes.windll.kernel32.SetDllDirectoryW(None)
	os.environ['PATH'] = remove_dirs_below(
		os.environ.get('PATH', ''), bundle_root
	)
	for name in tuple(os.environ):
		if name.startswith('QT_'):
			del os.environ[name]
