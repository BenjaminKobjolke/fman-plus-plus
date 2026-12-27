"""Verify file-heavy deep fixtures and their isolated launch wiring."""

from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
from launch_cleanup import StaleSweepResult
from deep_fixture_files import validate_deep_file_count
from fixtures import make_deep_folder, make_large_folder


def _deep_levels(left: Path) -> list[Path]:
	levels = [left / 'deep']
	for level in range(1, 7):
		levels.append(levels[-1] / f'level_{level}')
	return levels


class DeepFixtureFilesTest(TestCase):
	def test_creates_empty_files_and_preserves_every_sibling_directory(self) -> None:
		with TemporaryDirectory() as temp:
			left = Path(temp)
			levels = _deep_levels(left)
			self.assertEqual(
				levels[-1], make_deep_folder(left, 2, files_per_parent=3))
			for parent, child in zip(levels, levels[1:]):
				with self.subTest(parent=parent.name):
					files = {entry.name: entry.stat().st_size
						for entry in parent.iterdir() if entry.is_file()}
					self.assertEqual({
						'file_00000.txt': 0, 'file_00001.txt': 0, 'file_00002.txt': 0,
					}, files)
					folders = {entry.name for entry in parent.iterdir()
						if entry.is_dir()}
					self.assertEqual(
						{'sibling_0000', 'sibling_0001', child.name}, folders)
			self.assertEqual([], list(levels[-1].iterdir()))

	def test_creates_thousands_of_files_in_each_parent(self) -> None:
		with TemporaryDirectory() as temp:
			left = Path(temp)
			levels = _deep_levels(left)
			self.assertEqual(
				levels[-1], make_deep_folder(left, 2, files_per_parent=2000))
			for parent in levels[:-1]:
				with self.subTest(parent=parent.name):
					files = sum(entry.is_file() for entry in parent.iterdir())
					self.assertEqual(2000, files)
			self.assertEqual([], list(levels[-1].iterdir()))

	def test_default_and_explicit_zero_keep_the_directory_only_layout(self) -> None:
		with TemporaryDirectory() as temp:
			for options in ({}, {'files_per_parent': 0}):
				with self.subTest(options=options):
					left = Path(temp) / str(len(options))
					levels = _deep_levels(left)
					self.assertEqual(levels[-1], make_deep_folder(left, 1, **options))
					for parent, child in zip(levels, levels[1:]):
						entries = list(parent.iterdir())
						folders = {entry.name for entry in entries if entry.is_dir()}
						self.assertEqual(
							{'sibling_0000', child.name}, folders)
						self.assertEqual(2, len(entries))
					self.assertEqual([], list(levels[-1].iterdir()))

	def test_disabled_deep_fixture_keeps_large_folder_separate(self) -> None:
		with TemporaryDirectory() as temp:
			left = Path(temp)
			self.assertIsNone(make_deep_folder(left, 0, files_per_parent=0))
			self.assertEqual([], list(left.iterdir()))
			make_large_folder(left, 2, now=1700000000)
			large = left / 'large'
			self.assertEqual([large], list(left.iterdir()))
			self.assertEqual(
				{'file_00000.txt': b'', 'file_00001.txt': b''},
				{entry.name: entry.read_bytes() for entry in large.iterdir()})

	def test_invalid_counts_leave_the_fixture_path_untouched(self) -> None:
		with TemporaryDirectory() as temp:
			left = Path(temp)
			for siblings, files in ((1, -1), (1, 40001), (0, 1), (1, 1.5)):
				with self.subTest(siblings=siblings, files=files):
					with self.assertRaisesRegex(ValueError, '--deep-files'):
						make_deep_folder(left, siblings, files_per_parent=files)
					self.assertEqual([], list(left.iterdir()))

	def test_validation_accepts_both_file_count_limits(self) -> None:
		validate_deep_file_count(0, 0)
		validate_deep_file_count(40000, 1)


class DeepFixtureLaunchTest(TestCase):
	def test_cli_parses_file_count_and_defaults_to_zero(self) -> None:
		parser = fman_ui._parser()
		self.assertEqual(0, parser.parse_args(['launch']).deep_files)
		args = parser.parse_args(['launch', '--deep', '2', '--deep-files', '3'])
		self.assertEqual(3, args.deep_files)
		with redirect_stderr(StringIO()) as stderr, self.assertRaises(SystemExit):
			parser.parse_args(['launch', '--deep-files', '1.5'])
		self.assertIn('--deep-files', stderr.getvalue())

	def test_launch_rejects_invalid_options_before_resolving_session_root(self) -> None:
		parser = fman_ui._parser()
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'sessions'
			cases = (
				['--deep', '1', '--deep-files', '-1'],
				['--deep', '1', '--deep-files', '40001'],
				['--deep-files', '1'],
				['--deep', '1', '--deep-files', '1', '--left', temp],
				['--deep', '1', '--deep-files', '1', '--mapped-drive'],
			)
			for options in cases:
				with self.subTest(options=options):
					args = parser.parse_args(['launch', *options])
					with patch.object(fman_ui, '_root', return_value=root) as get_root:
						with self.assertRaisesRegex(ValueError, '--deep-files'):
							fman_ui._launch(args)
						get_root.assert_not_called()
					self.assertFalse(root.exists())

	def test_launch_populates_parents_before_start_and_persists_path(self) -> None:
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'sessions'
			right = Path(temp) / 'provided-right'
			right.mkdir()
			sentinel = right / 'keep.txt'
			sentinel.write_text('keep', encoding='utf-8')
			args = fman_ui._parser().parse_args([
				'launch', '--deep', '2', '--deep-files', '3', '--right', str(right),
			])
			with patch.object(fman_ui, '_start_fman',
					side_effect=self._assert_ready_at_start) as start_fman:
				session = self._launch(args, root)
			start_fman.assert_called_once()
			self.assertEqual(
				str(_deep_levels(Path(session['left']))[-1]), session['deep'])
			session_file = root / session['session_id'] / fman_ui.SESSION_FILE
			stored = json.loads(session_file.read_text(encoding='utf-8'))
			self.assertEqual(session['deep'], stored['deep'])
			self.assertEqual(right, Path(session['right']))
			self.assertEqual([sentinel], list(right.iterdir()))
			self.assertEqual('keep', sentinel.read_text(encoding='utf-8'))

	def test_default_and_legacy_launches_keep_the_existing_layouts(self) -> None:
		parser = fman_ui._parser()
		with TemporaryDirectory() as temp, patch.object(fman_ui, '_start_fman'):
			root = Path(temp) / 'sessions'
			default = self._launch(parser.parse_args(['launch']), root)
			self.assertNotIn('deep', default)
			self.assertFalse((Path(default['left']) / 'deep').exists())

			legacy_args = parser.parse_args(['launch', '--deep', '2'])
			del legacy_args.deep_files
			legacy = self._launch(legacy_args, root)
			levels = _deep_levels(Path(legacy['left']))
			self.assertEqual(str(levels[-1]), legacy['deep'])
			for parent, child in zip(levels, levels[1:]):
				self.assertEqual(
					{'sibling_0000', 'sibling_0001', child.name},
					{entry.name for entry in parent.iterdir()})
			self.assertEqual([], list(levels[-1].iterdir()))
			self.assertFalse((Path(legacy['right']) / 'deep').exists())

	def _assert_ready_at_start(self, session, _session_root) -> None:
		levels = _deep_levels(Path(session['left']))
		for parent in levels[:-1]:
			self.assertEqual(3, sum(entry.is_file() for entry in parent.iterdir()))
		self.assertEqual([], list(levels[-1].iterdir()))
		self.assertFalse((Path(session['right']) / 'deep').exists())

	def _launch(self, args, root: Path) -> dict:
		with patch.object(fman_ui, '_root', return_value=root), \
			patch.object(fman_ui, 'reap_stale', return_value=StaleSweepResult()), \
			patch.object(fman_ui, '_reserve_port', return_value=45678), \
			patch.object(fman_ui, 'detached_popen'), patch('fixtures._hide'):
			return fman_ui._launch(args)
