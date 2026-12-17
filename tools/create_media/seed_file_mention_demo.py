"""Prepare real large-folder fixtures for focused FileMention recordings."""

import importlib.util
import json
import os
from pathlib import Path
import sys
import time

FILE_COUNT = 250_000
CAP = 200_000
DEMO_IDS = (62, 63)
PROFILE_PREFIX = 'fman-file-mention-'


def seed(demo_id: int, root: Path, profile: Path) -> None:
	if demo_id not in DEMO_IDS:
		raise ValueError('Unsupported FileMention demo')
	if root.is_symlink() or root.name != f'{demo_id}-left':
		raise ValueError('Expected the disposable demo left folder')
	if profile.is_symlink():
		raise ValueError('Profile must not be a symlink')
	root = root.resolve(strict=True)
	profile = profile.resolve(strict=True)
	temp = Path(os.environ['TEMP']).resolve(strict=True)
	if not root.is_dir() or not profile.is_dir():
		raise ValueError('Fixture root and profile must be directories')
	if profile.parent != temp or not profile.name.startswith(
			f'{PROFILE_PREFIX}{demo_id}-'):
		raise ValueError('Expected a disposable recording profile in TEMP')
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
	source = Path(__file__).resolve().parents[1] / 'fman_ui/fixtures.py'
	spec = importlib.util.spec_from_file_location('mention_demo_fixtures', source)
	if spec is None or spec.loader is None:
		raise RuntimeError('Cannot load the existing fixture generator')
	fixtures = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(fixtures)
	fixtures.make_large_folder(root, FILE_COUNT, time.time())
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
