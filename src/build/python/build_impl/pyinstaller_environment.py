"""Keep fbs' PyInstaller subprocess on the active build interpreter."""

import sys
from typing import Any, Callable, Protocol, Sequence


Run = Callable[..., Any]


class FreezeModule(Protocol):
	"""The part of ``fbs.freeze`` the adapter replaces."""
	run: Run


def install(freeze_module: FreezeModule) -> None:
	"""Patch fbs.freeze.run once, translating only PyInstaller commands."""
	if getattr(freeze_module, '_fman_python_patched', False):
		return
	original = freeze_module.run

	def run(args: Sequence[str], *positional: Any, **kwargs: Any) -> Any:
		if args and args[0] == 'pyinstaller':
			args = [sys.executable, '-m', 'PyInstaller', *args[1:]]
		return original(args, *positional, **kwargs)

	freeze_module.run = run
	setattr(freeze_module, '_fman_python_patched', True)
