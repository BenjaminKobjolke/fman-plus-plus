"""Load standalone fman and fixture modules without starting either package."""

import importlib.util
from functools import cache
from pathlib import Path
from types import ModuleType

_REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
_IMPL_DIR = _REPOSITORY_ROOT / 'src' / 'main' / 'python' / 'fman' / 'impl'
DEMO_ACCOUNT_PACKAGE = Path('tools/create_media/DemoAccount/demo_account')


def load_impl_module(name: str) -> ModuleType:
	"""Load fman/impl/<name>.py, which must not import other fman modules."""
	return _load_module(_IMPL_DIR / (name + '.py'))


@cache
def load_driver_sync_names() -> ModuleType:
	"""Read the private sync file definitions without importing DemoAccount."""
	package = _REPOSITORY_ROOT / DEMO_ACCOUNT_PACKAGE
	return _load_module(package / 'driver_sync_names.py')


def _load_module(path: Path) -> ModuleType:
	# Loaded by path: importing the fman package would pull Qt into every command.
	spec = importlib.util.spec_from_file_location(path.stem, path)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module
