"""Exercise label updates through Robocopy's task with simulated subprocesses."""

import ntpath
import sys
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fman import PLATFORM
from fman.url import as_url

from robocopy_plugin.jobs import Job, Plan, Source
from robocopy_plugin.settings import Settings
from robocopy_plugin.transfer import Transfer


_CORE = Path(__file__).resolve().parents[3] / 'Core'


class LazyCoreTest(TestCase):
	def test_copy_and_empty_move_run_without_core(self) -> None:
		for move in (False, True):
			plan = Plan('source', 'target', (1, 2, 3), (), Settings(), move)
			transfer = Transfer('Robocopy', plan, None, 'robocopy.exe')
			with patch.dict(sys.modules, {'core': None}), patch(
				'robocopy_plugin.transfer.fman.show_status_message'
			):
				transfer()
			self.assertIn('No work was needed', transfer.summary)


@skipUnless(PLATFORM == 'Windows', 'Robocopy uses Windows paths')
class ColorLabelsTest(TestCase):
	def setUp(self) -> None:
		self.root = Path(self.enterContext(TemporaryDirectory()))
		self.source = self.root / 'source'
		self.destination = self.root / 'target'
		self.source.mkdir()
		self.destination.mkdir()
		self.colors: dict[str, str] = {}
		# The plugin runner leaves Core off sys.path. Load it only for these tests.
		self.enterContext(patch.dict(sys.modules))
		self.enterContext(patch.object(sys, 'path', [str(_CORE), *sys.path]))
		self.enterContext(patch(
			'core.folder_colors.get_setting',
			side_effect=lambda *_args: self.colors,
		))
		self.save = self.enterContext(patch(
			'core.folder_colors.save_setting', side_effect=self._save_colors,
		))
		self.enterContext(patch('robocopy_plugin.transfer.planner.recheck'))
		self.enterContext(patch('robocopy_plugin.transfer.fman.show_status_message'))
		self.enterContext(patch.object(Transfer, '_sync_comments'))
		self.enterContext(patch.object(Transfer, 'show_alert'))

	def _save_colors(self, _file: str, _key: str, colors: dict | None) -> None:
		self.colors = colors or {}

	def _label(self, path: Path, color: str) -> None:
		self.colors[as_url(path)] = color

	def _file(self, path: Path, text: str = 'test') -> Path:
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_text(text, encoding='utf-8')
		return path

	def _job(self, path: Path, target: Path) -> Job:
		is_dir = path.is_dir()
		entry = Source(str(path), path.name, is_dir, (1, 2, 3))
		if is_dir:
			return Job(str(path), str(target), (entry,))
		return Job(str(path.parent), str(target), (entry,), (entry.name,))

	def _transfer(self, *jobs: Job, move: bool = True) -> Transfer:
		plan = Plan(
			str(self.source), str(self.destination), (1, 2, 3), jobs,
			Settings(), move,
		)
		return Transfer('Robocopy', plan, None, 'robocopy.exe')

	def test_complete_directory_uses_job_target_and_confirms_each_label(self) -> None:
		child = self._file(self.source / 'tree' / 'nested' / 'é.txt')
		tree = self.source / 'tree'
		target = self.destination / 'actual name'
		missing = tree / 'stale.txt'
		self._label(tree, 'blue')
		self._label(child, 'red')
		self._label(missing, 'yellow')
		transfer = self._transfer(self._job(tree, target))

		def run(arguments, **_kwargs):
			self.assertEqual(ntpath.normpath(str(target)), arguments[2])
			tree.rename(target)
			self._file(target / missing.name)
			return 1, ''

		with patch('robocopy_plugin.transfer.windows.run', side_effect=run):
			transfer()
		self.assertEqual({
			as_url(target): 'blue', as_url(target / child.relative_to(tree)): 'red',
			as_url(missing): 'yellow',
		}, self.colors)
		self.save.assert_called_once()

	def test_merge_keeps_target_root_and_clears_overwritten_label(self) -> None:
		tree, target = self.source / 'tree', self.destination / 'tree'
		moved = self._file(tree / 'moved.txt')
		replacement = self._file(tree / 'replace.txt', 'new content')
		replaced = self._file(target / replacement.name, 'old')
		self._label(tree, 'blue')
		self._label(target, 'purple')
		self._label(moved, 'red')
		self._label(replaced, 'green')

		def run(*_args, **_kwargs):
			moved.rename(target / moved.name)
			# Robocopy may overwrite in place, keeping the destination's file ID.
			copy2(replacement, replaced)
			replacement.unlink()
			tree.rmdir()
			return 1, ''

		with patch('robocopy_plugin.transfer.windows.run', side_effect=run):
			self._transfer(self._job(tree, target))()
		self.assertEqual({
			as_url(target): 'purple', as_url(target / moved.name): 'red',
		}, self.colors)
		self.save.assert_called_once()

	def test_started_jobs_save_together_after_later_error(self) -> None:
		source = self._file(self.source / 'Report.txt', 'incoming')
		target = self._file(self.destination / 'report.txt', 'old')
		second = self._file(self.source / 'second.txt')
		removed = self._file(self.source / 'removed.txt')
		untouched = self._file(self.destination / removed.name, 'other')
		self._label(source, 'blue')
		self._label(target, 'purple')
		self._label(second, 'orange')
		self._label(removed, 'red')
		self._label(untouched, 'green')
		transfer = self._transfer(
			self._job(source, self.destination), self._job(second, self.destination),
			self._job(removed, self.destination),
		)

		def run(arguments, **_kwargs):
			if source.name in arguments:
				copy2(source, target)
				source.unlink()
				return 1, ''
			if second.name in arguments:
				second.rename(self.destination / second.name)
				return 1, ''
			removed.unlink()
			return 8, 'failed'

		with patch('robocopy_plugin.transfer.windows.run', side_effect=run):
			transfer()
		existing_names = {path.name for path in self.destination.iterdir()}
		self.assertIn(target.name, existing_names)
		self.assertEqual({
			as_url(target): 'blue', as_url(self.destination / second.name): 'orange',
			as_url(removed): 'red', as_url(untouched): 'green',
		}, self.colors)
		self.save.assert_called_once()

	def test_error_or_cancellation_preserves_unconfirmed_labels(self) -> None:
		for failure in ('exit code', 'cancel', 'exception'):
			with self.subTest(failure=failure):
				self._check_interrupted_move(failure)

	def _check_interrupted_move(self, failure: str) -> None:
		tree = self.source / failure
		target = self.destination / failure
		moved = self._file(tree / 'nested' / 'moved.txt')
		kept = self._file(tree / 'kept.txt')
		lost = self._file(tree / 'no-target.txt')
		other = self._file(self.source / (failure + '.txt'))
		other_target = self._file(self.destination / other.name)
		target.mkdir()
		self.colors = {}
		self.save.reset_mock()
		self._label(tree, 'blue')
		self._label(moved.parent, 'orange')
		self._label(moved, 'red')
		self._label(kept, 'green')
		self._label(lost, 'yellow')
		self._label(target, 'purple')
		self._label(other, 'red')
		self._label(other_target, 'green')
		transfer = self._transfer(
			self._job(tree, target), self._job(other, self.destination),
		)

		def run(*_args, **_kwargs):
			moved.parent.rename(target / moved.parent.name)
			copy2(kept, target / kept.name)
			lost.unlink()
			other.unlink()
			if failure == 'cancel':
				raise transfer.Canceled()
			if failure == 'exception':
				raise OSError('process stopped')
			return 8, 'failed'

		with patch('robocopy_plugin.transfer.windows.run', side_effect=run) as runner:
			if failure == 'exception':
				with self.assertRaisesRegex(OSError, 'process stopped'):
					transfer()
			else:
				transfer()
		runner.assert_called_once()
		self.assertEqual({
			as_url(tree): 'blue', as_url(target / moved.parent.name): 'orange',
			as_url(target / moved.relative_to(tree)): 'red', as_url(kept): 'green',
			as_url(lost): 'yellow', as_url(target): 'purple', as_url(other): 'red',
			as_url(other_target): 'green',
		}, self.colors)
		self.save.assert_called_once()

	def test_copy_keeps_source_and_destination_mapping(self) -> None:
		source = self._file(self.source / 'file.txt', 'new')
		target = self._file(self.destination / source.name, 'old')
		self._label(source, 'blue')
		self._label(target, 'green')
		transfer = self._transfer(self._job(source, self.destination), move=False)

		def run(*_args, **_kwargs):
			copy2(source, target)
			return 1, ''

		with patch.dict(sys.modules, {'core': None}), patch(
			'robocopy_plugin.transfer.windows.run', side_effect=run
		):
			transfer()
		self.assertEqual('new', target.read_text(encoding='utf-8'))
		self.assertEqual({as_url(source): 'blue', as_url(target): 'green'}, self.colors)
		self.save.assert_not_called()
