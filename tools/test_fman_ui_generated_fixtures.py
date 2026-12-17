"""Tests for the isolated fman UI driver's generated archive and folder fixtures."""

from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import zipfile
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fixtures
from listing_check import ListingSnapshot


class GeneratedFixturesTest(TestCase):
	def test_make_archive_fixture_stores_created_and_modified_times(self):
		with TemporaryDirectory() as temp, \
			patch.object(fixtures, 'ARCHIVE_LARGE_FILE_SIZE', 1024 * 1024):
			root = Path(temp) / 'fixture'
			archive = fixtures.make_archive_fixture(
				root, 3, include_large_file=True)
			with zipfile.ZipFile(archive) as zipped:
				for info in zipped.infolist():
					extra = info.extra
					while extra:
						tag, size = struct.unpack_from('<HH', extra)
						if tag == 0x000A:
							ntfs = extra[4:4 + size]
							break
						extra = extra[4 + size:]
					else:
						self.fail('Archive entry is missing its NTFS timestamps')
					reserved, attribute_tag, attribute_size, mtime, atime, ctime = (
						struct.unpack('<IHHQQQ', ntfs))
					self.assertEqual(0x000A, tag)
					self.assertEqual(32, size)
					self.assertEqual(0, reserved)
					self.assertEqual(1, attribute_tag)
					self.assertEqual(24, attribute_size)
					self.assertEqual(132675269500000000, mtime)
					self.assertEqual(mtime, atime)
					self.assertEqual(132224078450000000, ctime)
					self.assertEqual(
						fixtures.ARCHIVE_MODIFIED.timetuple()[:6], info.date_time)

	def test_make_archive_fixture_creates_small_files_without_large_file_by_default(
		self,
	):
		with TemporaryDirectory() as temp, \
			patch.object(fixtures, 'ARCHIVE_LARGE_FILE_SIZE', 1024 * 1024):
			root = Path(temp) / 'fixture'
			archive = fixtures.make_archive_fixture(root, 7)
			self.assertEqual(root / 'archive.zip', archive)
			with zipfile.ZipFile(archive) as zipped:
				infos = zipped.infolist()
				entries = {info.filename: info for info in infos}
				self.assertNotIn(fixtures.ARCHIVE_LARGE_FILE, entries)
				self.assertEqual(7, sum(
					Path(name).name.startswith('file_')
					and name.endswith('.txt')
					for name in entries))
				self.assertTrue(any(name.startswith(
					'level_1/level_2/level_3/level_4/') for name in entries))
				self.assertTrue(all(info.compress_type == zipfile.ZIP_STORED
					for info in infos))

	def test_make_archive_fixture_includes_large_file_when_requested(self):
		with TemporaryDirectory() as temp, \
			patch.object(fixtures, 'ARCHIVE_LARGE_FILE_SIZE', 1024 * 1024):
			root = Path(temp) / 'fixture'
			archive = fixtures.make_archive_fixture(
				root, 3, include_large_file=True)
			with zipfile.ZipFile(archive) as zipped:
				entries = {info.filename: info for info in zipped.infolist()}
				large = entries[fixtures.ARCHIVE_LARGE_FILE]
				self.assertEqual(1024 * 1024, large.file_size)
				self.assertEqual(zipfile.ZIP_STORED, large.compress_type)
				with zipped.open(fixtures.ARCHIVE_LARGE_FILE) as large_file:
					self.assertEqual(bytes(range(256)) * 4,
						large_file.read(1024))

	def test_make_archive_fixture_zero_does_not_create_file(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fixture'
			self.assertIsNone(fixtures.make_archive_fixture(root, 0))
		self.assertFalse(root.exists())

	def test_validate_archive_count_rejects_invalid_counts(self):
		for count in (-1, fixtures.MAX_ARCHIVE_COUNT + 1):
			with self.subTest(count=count), self.assertRaisesRegex(
				ValueError, r'--archive must be between 0 and 50000\.'):
				fixtures.validate_archive_count(count)

	def test_make_large_folder_creates_ordered_files_with_cycling_ages(self):
		now = 1_800_000_000
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fixture'
			fixtures.make_large_folder(root, 3, now)
			files = sorted((root / fixtures.LARGE_FOLDER).iterdir())
			self.assertEqual(['file_00000.txt', 'file_00001.txt', 'file_00002.txt'],
				[path.name for path in files])
			for index, path in enumerate(files):
				self.assertEqual('', path.read_text(encoding='utf-8'))
				self.assertAlmostEqual(
					now - (index % 400) * fixtures.DAY_SECONDS,
					path.stat().st_mtime, delta=1,
				)

	def test_populated_fixture_matches_listing_snapshot_contract(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fixture'
			fixtures.make_large_folder(root, 3, 1_800_000_000)
			large = root / fixtures.LARGE_FOLDER
			files = sorted(large.iterdir())
			readout = ListingSnapshot.from_response({
				'path': large.as_uri(),
				'row_count': len(files),
				'samples': [path.as_uri() for path in files[:5]],
			})
			self.assertEqual(3, readout.row_count)
			self.assertEqual(3, len(readout.samples))

	def test_large_count_accepts_boundary_values_without_creating_fixtures(self):
		for count in (0, 50001, 200001, 250000):
			with self.subTest(count=count):
				fixtures.validate_large_count(count)

	def test_make_large_text_folder_writes_sparse_searchable_content(self):
		now = 1_800_000_000
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fixture'
			fixtures.make_large_folder(root, 3, now, text=True)
			files = sorted((root / fixtures.LARGE_FOLDER).iterdir())
			self.assertIn('needle', files[0].read_text(encoding='utf-8'))
			self.assertNotIn('needle', files[1].read_text(encoding='utf-8'))
			self.assertTrue(files[1].read_text(encoding='utf-8'))
			self.assertNotIn('needle', fixtures._large_file_content(9999))
			self.assertIn('needle', fixtures._large_file_content(10000))
			self.assertNotIn('needle', fixtures._large_file_content(1))
			for index, path in enumerate(files):
				self.assertAlmostEqual(
					now - (index % 400) * fixtures.DAY_SECONDS,
					path.stat().st_mtime, delta=1)

	def test_make_large_folder_zero_does_not_create_directory(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fixture'
			fixtures.make_large_folder(root, 0, 1_800_000_000)
		self.assertFalse((root / fixtures.LARGE_FOLDER).exists())

	def test_make_large_folder_rejects_invalid_counts(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fixture'
			for count in (-1, 250001):
				with self.subTest(count=count), self.assertRaises(ValueError):
					fixtures.make_large_folder(root, count, 1_800_000_000)
		self.assertFalse(root.exists())

	def test_make_deep_folder_creates_siblings_at_each_level(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fixture'
			deep = fixtures.make_deep_folder(root, 3)
			self.assertEqual(root / 'deep' / 'level_1' / 'level_2' /
				'level_3' / 'level_4' / 'level_5' / 'level_6', deep)
			for level in range(fixtures.DEEP_LEVELS):
				parent = root / 'deep'
				for index in range(1, level + 1):
					parent /= 'level_%d' % index
				self.assertEqual(
					['sibling_0000', 'sibling_0001', 'sibling_0002'],
					sorted(path.name for path in parent.iterdir()
						if path.name.startswith('sibling_')),
				)
			self.assertEqual([], list((deep).iterdir()))

	def test_make_deep_folder_zero_does_not_create_directory(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fixture'
			self.assertIsNone(fixtures.make_deep_folder(root, 0))
		self.assertFalse(root.exists())

	def test_validate_deep_count_rejects_invalid_counts(self):
		for count in (-1, fixtures.MAX_DEEP_SIBLINGS + 1):
			with self.subTest(count=count), self.assertRaisesRegex(
				ValueError, r'--deep must be between 0 and 5000\.'):
				fixtures.validate_deep_count(count)
