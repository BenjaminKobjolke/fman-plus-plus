"""Seed demo 61 using the desktop driver's existing large-folder fixture."""

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'fman_ui'))

from fixtures import LARGE_FOLDER, make_large_folder

FILE_COUNT = 5000
ROOT_NAME = '61-left'


def seed(root: Path) -> None:
	root = Path(root)
	if root.is_symlink() or root.name != ROOT_NAME:
		raise ValueError('Expected the disposable demo 61 left folder')
	root = root.resolve(strict=True)
	if not root.is_dir():
		raise ValueError('Demo root must be a directory')
	target = root / LARGE_FOLDER
	if target.exists() or target.is_symlink():
		raise FileExistsError(target)
	make_large_folder(root, FILE_COUNT, time.time(), text=True)
	if sum(1 for entry in target.iterdir()) != FILE_COUNT:
		raise RuntimeError('Incomplete large-folder fixture')


if __name__ == '__main__':
	if len(sys.argv) != 2:
		raise SystemExit('Usage: seed_large_local_demo.py <61-left>')
	seed(Path(sys.argv[1]))
