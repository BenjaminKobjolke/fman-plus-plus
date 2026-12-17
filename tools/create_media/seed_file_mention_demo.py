"""Prepare real large-folder fixtures for focused FileMention recordings."""

import json
import os
from pathlib import Path
import sys

FILE_COUNT = 250_000
CAP = 200_000
DEMO_IDS = (62, 63)
PROFILE_PREFIX = 'fman-file-mention-'


def make_empty_files(root: Path, count: int) -> None:
	"""Seed names needed by the recording without per-file timestamp writes."""
	target = root / 'large'
	target.mkdir()
	for index in range(count):
		(target / f'file_{index:05d}.txt').touch()


def _checked_paths(
	demo_id: int, root: Path, profile: Path,
) -> tuple[Path, Path]:
	"""Resolve both folders, refusing anything but the launcher's own."""
	if demo_id not in DEMO_IDS:
		raise ValueError('Unsupported FileMention demo')
	if root.is_symlink():
		raise ValueError('Fixture root must not be a symlink')
	if root.name != f'{demo_id}-left':
		raise ValueError(
			'Expected the disposable demo left folder, got %r' % str(root)
		)
	if profile.is_symlink():
		raise ValueError('Profile must not be a symlink')
	root = root.resolve(strict=True)
	profile = profile.resolve(strict=True)
	profile_root = Path(
		os.environ['FMAN_FILE_MENTION_PROFILE_ROOT']
	).resolve(strict=True)
	if not root.is_dir() or not profile.is_dir():
		raise ValueError('Fixture root and profile must be directories')
	if profile.parent != profile_root:
		raise ValueError(
			'Profile parent %s is outside the launcher temp folder %s' % (
				profile.parent, profile_root))
	if not profile.name.startswith(f'{PROFILE_PREFIX}{demo_id}-'):
		raise ValueError('Unexpected disposable profile name: %s' % profile.name)
	return root, profile


def seed(demo_id: int, root: Path, profile: Path) -> None:
	root, profile = _checked_paths(demo_id, root, profile)
	target = root / 'large'
	settings = profile / 'Plugins/User/Settings/Core Settings.json'
	manifest = profile / 'Local/file-mention-demo.json'
	if any(p.exists() or p.is_symlink() for p in (target, manifest)):
		raise FileExistsError('Refusing to overwrite an existing fixture')
	if any((profile / 'Local').glob('file_index.sqlite3*')):
		raise FileExistsError('Expected a fresh file index')
	values = json.loads(settings.read_text(encoding='utf-8'))
	expected = {'quicksearch_progress': 'count'}
	if demo_id == 62:
		expected['file_index_max_entries'] = CAP
	if values != expected:
		raise ValueError('Unexpected disposable Core settings')
	make_empty_files(root, FILE_COUNT)
	disk_count = sum(1 for entry in target.iterdir() if entry.is_file())
	if disk_count != FILE_COUNT:
		raise RuntimeError('Incomplete large-folder fixture')
	manifest.parent.mkdir(parents=True, exist_ok=True)
	manifest.write_text(json.dumps({
		'demo_id': demo_id, 'disk_count': disk_count,
		'folder': str(target), 'core_settings': values,
	}), encoding='utf-8')


if __name__ == '__main__':
	if len(sys.argv) != 4:
		raise SystemExit('Usage: seed_file_mention_demo.py <id> <left> <profile>')
	seed(int(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
