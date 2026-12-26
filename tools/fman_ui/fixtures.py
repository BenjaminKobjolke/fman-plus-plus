"""Create disposable fixture folders for the fman UI automation driver."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import zipfile

from deep_fixture_files import populate_deep_parent, validate_deep_file_count


FIXTURE_FOLDER = 'folder'
AGE_FOLDER = 'ages'
LARGE_FOLDER = 'large'
MAX_LARGE_COUNT = 250000
LARGE_TEXT_MARKER = 'needle'
LARGE_TEXT_MARKER_SPACING = 10000
LARGE_TEXT_TEMPLATE = 'Large-folder fixture file {index:06d}\n'
DEEP_FOLDER = 'deep'
DEEP_LEVELS = 6
MAX_DEEP_SIBLINGS = 5000
ARCHIVE_NAME = 'archive.zip'
ARCHIVE_LEVELS = 4
MAX_ARCHIVE_COUNT = 50000
ARCHIVE_LARGE_FILE = 'large_file.bin'
ARCHIVE_LARGE_FILE_SIZE = 4 * 1024 * 1024 * 1024
ARCHIVE_CREATED = datetime(2020, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
ARCHIVE_MODIFIED = datetime(2021, 6, 7, 8, 9, 10, tzinfo=timezone.utc)
DAY_SECONDS = 86400
CORE_SETTINGS_PATH = ('Plugins', 'User', 'Settings', 'Core Settings.json')
VIDEO_FIXTURE_NAME = 'video.mp4'
DROP_SOURCE_FOLDER = 'drop_source'
DROP_SOURCE_FILE = 'dropped.txt'
DROP_PLUGIN_TEMPLATE = Path(
	'tools/fman_ui/drop_test_plugin/Drop Test Plugin/drop_test_plugin')
MAPPED_DRIVE_FOLDER = 'mapped_drive'
MAPPED_DRIVE_FILE = 'mapped_drive.txt'
MAPPED_DRIVE_CONTENT = 'fman mapped-drive Open with fixture\n'
MAPPED_DRIVE_APP_NAME = 'fman UI Test App'
MAPPED_DRIVE_RECEIPT = 'open_with_receipt.json'
TEST_EDITOR_RECEIPT = 'editor_receipt.json'
VIRTUAL_PHONE_FOLDER = 'virtual_phone'
VIRTUAL_PHONE_DEVICE_NAME = 'Virtual Phone'
VIRTUAL_PHONE_MTP_ROOT = 'mtp://Virtual%20Phone'
VIRTUAL_PHONE_SAMPLE_PATH = Path('Documents') / 'Validation' / 'sample.txt'
VIRTUAL_PHONE_SAMPLE_CONTENT = 'fman virtual phone sample file\n'
APPS_SETTINGS_PATH = ('Plugins', 'User', 'Settings', 'Apps.json')
PLATFORM_TEST_PLUGIN_TEMPLATE = Path(
	'tools/fman_ui/platform_test_plugin/Platform Test Plugin'
)
FAVORITES_PLUGIN_FOLDER = 'FMAN-Favorites'
FAVORITES_PLUGIN_PACKAGE = 'fman_ui_favorites_fixture'
FAVORITES_PLUGIN_TEMPLATE = Path(
	'tools/fman_ui/favorites_test_plugin'
) / FAVORITES_PLUGIN_FOLDER
VIDEO_SOURCE = Path('examples/left_pane/dummy.mp4')
AGE_FIXTURE_DAYS = (
	('age_0d_fresh.txt', 0.1, False),
	('age_2d.txt', 2, False),
	('age_10d.txt', 10, False),
	('age_45d.txt', 45, False),
	('age_200d.txt', 200, False),
	('age_400d_old.txt', 400, False),
	('age_10d_hidden.txt', 10, True),
)


def _hide(path: Path) -> None:
	if os.name == 'nt':
		subprocess.run(['attrib', '+h', str(path)], check=True,
			stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def make_fixture(path: Path, now: float) -> None:
	path = Path(path)
	path.mkdir(parents=True, exist_ok=True)
	(path / 'visible.txt').write_text('visible fixture\n', encoding='utf-8')
	hidden = path / 'hidden.txt'
	hidden.write_text('hidden fixture\n', encoding='utf-8')
	(path / FIXTURE_FOLDER).mkdir(exist_ok=True)
	bracket_folder = path / '[--brackets--]'
	bracket_folder.mkdir(exist_ok=True)
	(bracket_folder / 'visible.txt').write_text(
		'visible fixture in a bracketed folder\n', encoding='utf-8')
	_hide(hidden)
	ages = path / AGE_FOLDER
	ages.mkdir(exist_ok=True)
	for name, days, is_hidden in AGE_FIXTURE_DAYS:
		age_file = ages / name
		age_file.write_text('age fixture\n', encoding='utf-8')
		mtime = now - days * DAY_SECONDS
		os.utime(age_file, (mtime, mtime))
		if is_hidden:
			_hide(age_file)


def copy_video_fixture(path: Path, repo_root: Path) -> None:
	source = Path(repo_root) / VIDEO_SOURCE
	if not source.is_file():
		raise FileNotFoundError('Video fixture source does not exist: %s' % source)
	shutil.copyfile(source, Path(path) / VIDEO_FIXTURE_NAME)


def make_drop_source(session_root: Path) -> Path:
	path = Path(session_root) / DROP_SOURCE_FOLDER
	path.mkdir(parents=True, exist_ok=True)
	file_path = path / DROP_SOURCE_FILE
	file_path.write_text('drop fixture\n', encoding='utf-8')
	return file_path


def make_mapped_drive_fixture(session_root: Path) -> Path:
	path = Path(session_root) / MAPPED_DRIVE_FOLDER
	path.mkdir(parents=True, exist_ok=True)
	file_path = path / MAPPED_DRIVE_FILE
	file_path.write_text(MAPPED_DRIVE_CONTENT, encoding='utf-8')
	return file_path


def make_virtual_phone_fixture(session_root: Path) -> Path:
	storage = Path(session_root) / VIRTUAL_PHONE_FOLDER
	sample = storage / VIRTUAL_PHONE_SAMPLE_PATH
	sample.parent.mkdir(parents=True, exist_ok=True)
	sample.write_text(VIRTUAL_PHONE_SAMPLE_CONTENT, encoding='utf-8')
	return storage


def install_drop_plugin(profile: Path, repo_root: Path) -> Path:
	source = Path(repo_root) / DROP_PLUGIN_TEMPLATE
	if not source.is_dir():
		raise FileNotFoundError('Drop test plugin template does not exist: %s' % source)
	destination = Path(profile) / 'Plugins' / 'User' / 'Drop Test Plugin'
	shutil.copytree(source, destination)
	return destination


def install_platform_test_plugin(profile: Path, repo_root: Path) -> Path:
	source = Path(repo_root) / PLATFORM_TEST_PLUGIN_TEMPLATE
	if not source.is_dir():
		raise FileNotFoundError(
			'Platform test plugin template does not exist: %s' % source)
	destination = Path(profile) / 'Plugins' / 'User' / 'Platform Test Plugin'
	shutil.copytree(source, destination)
	return destination


def install_favorites_plugin(profile: Path, repo_root: Path) -> Path:
	source = Path(repo_root) / FAVORITES_PLUGIN_TEMPLATE
	if not source.is_dir():
		raise FileNotFoundError(
			'Favorites test plugin template does not exist: %s' % source)
	destination = Path(profile) / 'Plugins' / 'User' / FAVORITES_PLUGIN_FOLDER
	shutil.copytree(source, destination)
	return destination


def validate_large_count(count: int) -> None:
	if count < 0 or count > MAX_LARGE_COUNT:
		raise ValueError(
			'--large must be between 0 and %d.' % MAX_LARGE_COUNT)


def _large_file_content(index: int) -> str:
	content = LARGE_TEXT_TEMPLATE.format(index=index)
	if index % LARGE_TEXT_MARKER_SPACING == 0:
		content += LARGE_TEXT_MARKER + '\n'
	return content


def make_large_folder(
	path: Path, count: int, now: float, *, text: bool = False,
) -> None:
	validate_large_count(count)
	if count == 0:
		return
	large = Path(path) / LARGE_FOLDER
	large.mkdir(parents=True, exist_ok=True)
	for index in range(count):
		file_path = large / ('file_%05d.txt' % index)
		content = _large_file_content(index) if text else ''
		file_path.write_text(content, encoding='utf-8')
		mtime = now - (index % 400) * DAY_SECONDS
		os.utime(file_path, (mtime, mtime))


def validate_deep_count(count: int) -> None:
	if count < 0 or count > MAX_DEEP_SIBLINGS:
		raise ValueError('--deep must be between 0 and 5000.')


def make_deep_folder(
	path: Path, count: int, files_per_parent: int = 0,
) -> Path | None:
	validate_deep_count(count)
	validate_deep_file_count(files_per_parent, count)
	if count == 0:
		return None
	current = Path(path) / DEEP_FOLDER
	current.mkdir(parents=True, exist_ok=True)
	for level in range(1, DEEP_LEVELS + 1):
		populate_deep_parent(current, files_per_parent)
		for index in range(count):
			(current / ('sibling_%04d' % index)).mkdir(exist_ok=True)
		current = current / ('level_%d' % level)
		current.mkdir(exist_ok=True)
	return current


def validate_archive_count(count: int) -> None:
	if count < 0 or count > MAX_ARCHIVE_COUNT:
		raise ValueError(
			'--archive must be between 0 and %d.' % MAX_ARCHIVE_COUNT)


def _filetime(moment: datetime) -> int:
	epoch = datetime(1601, 1, 1, tzinfo=timezone.utc)
	delta = moment - epoch
	return (delta.days * 86400 + delta.seconds) * 10_000_000 \
		+ delta.microseconds * 10


def _archive_entry(name: str) -> zipfile.ZipInfo:
	info = zipfile.ZipInfo(name, ARCHIVE_MODIFIED.timetuple()[:6])
	info.compress_type = zipfile.ZIP_STORED
	# 7-Zip reads the creation time only from this field.
	info.extra = struct.pack(
		'<HHIHHQQQ', 0x000A, 32, 0, 1, 24,
		_filetime(ARCHIVE_MODIFIED), _filetime(ARCHIVE_MODIFIED),
		_filetime(ARCHIVE_CREATED),
	)
	return info


def make_archive_fixture(
	path: Path, count: int, include_large_file: bool = False,
) -> Path | None:
	validate_archive_count(count)
	if count == 0:
		return None
	path = Path(path)
	path.mkdir(parents=True, exist_ok=True)
	target = path / ARCHIVE_NAME
	with zipfile.ZipFile(target, 'w', zipfile.ZIP_STORED) as archive:
		if include_large_file:
			with archive.open(
				_archive_entry(ARCHIVE_LARGE_FILE), 'w', force_zip64=True
			) as large_file:
				pattern = bytes(range(256)) * 4096
				for _ in range(ARCHIVE_LARGE_FILE_SIZE // len(pattern)):
					large_file.write(pattern)
		for index in range(count):
			levels = index % (ARCHIVE_LEVELS + 1)
			folders = ['level_%d' % level
				for level in range(1, levels + 1)]
			name = '/'.join(folders + ['file_%05d.txt' % index])
			archive.writestr(
				_archive_entry(name), 'archive fixture %d\n' % index)
	return target


def parse_core_settings(text: str | None) -> dict[str, object] | None:
	if text is None:
		return None
	settings = json.loads(text)
	if not isinstance(settings, dict):
		raise ValueError('--core-settings must be a JSON object.')
	return settings


def write_core_settings(
	profile: Path, settings: dict[str, object] | None,
) -> None:
	if settings is None:
		return
	settings_path = Path(profile).joinpath(*CORE_SETTINGS_PATH)
	settings_path.parent.mkdir(parents=True, exist_ok=True)
	settings_path.write_text(
		json.dumps(settings, indent=2), encoding='utf-8')

