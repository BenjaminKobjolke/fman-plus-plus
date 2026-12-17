"""Load single fman.impl modules into the driver, which runs without fman."""

import importlib.util
from pathlib import Path
from types import ModuleType

_IMPL_DIR = (
	Path(__file__).resolve().parents[2] / 'src' / 'main' / 'python' / 'fman' /
	'impl')


def load_impl_module(name: str) -> ModuleType:
	"""Load fman/impl/<name>.py, which must not import other fman modules."""
	# Loaded by path: importing the fman package would pull Qt into every command.
	spec = importlib.util.spec_from_file_location(name, _IMPL_DIR / (name + '.py'))
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module
