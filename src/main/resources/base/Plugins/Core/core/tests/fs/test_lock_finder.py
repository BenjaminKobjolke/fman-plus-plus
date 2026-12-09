import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipIf
from unittest.mock import patch

from fman import PLATFORM

import psutil

from core.fs.local.lock_finder import (
	REASON_OPEN_FILE,
	REASON_WORKING_DIR,
	LockingProcess,
	end_processes,
	find_locking_processes,
	list_files,
)


class LockFinderTest(TestCase):
	@skipIf(PLATFORM != 'Windows', 'Restart Manager is Windows-only')
	def test_finds_a_process_with_a_file_open(self):
		with TemporaryDirectory() as directory:
			paths = [Path(directory, 'open-%d.txt' % i) for i in range(2)]
			for path in paths:
				path.write_text('locked')
			with patch('core.fs.local.lock_finder.RM_CHUNK_SIZE', 1):
				with paths[0].open('r'), paths[1].open('r'):
					progress = []
					processes = find_locking_processes(
						[directory], [str(path) for path in paths], progress.append
					)

		self.assertEqual([1, 2], progress)

		self.assertIn(
			(os.getpid(), REASON_OPEN_FILE),
			[(process.pid, process.reason) for process in processes],
		)
		self.assertEqual(
			1,
			sum(process.pid == os.getpid() and process.reason == REASON_OPEN_FILE
				for process in processes),
		)

	@skipIf(PLATFORM != 'Windows', 'Process working directories are Windows-only')
	def test_finds_a_process_whose_working_directory_is_selected(self):
		with TemporaryDirectory() as directory:
			# The venv python.exe is a launcher; its interpreter child outlives kill()
			# and holds cwd.
			process = subprocess.Popen(
				[sys._base_executable, '-c', 'import time; time.sleep(30)'],
				cwd=directory,
			)
			try:
				processes = find_locking_processes([directory], [])
			finally:
				process.kill()
				process.wait()

		self.assertIn(
			(process.pid, REASON_WORKING_DIR),
			[(item.pid, item.reason) for item in processes],
		)

	def test_end_processes_terminates_a_running_process(self):
		# The venv python.exe is a launcher; its interpreter child outlives terminate().
		process = subprocess.Popen(
			[sys._base_executable, '-c', 'import time; time.sleep(60)']
		)
		try:
			failed = end_processes(
				[LockingProcess(process.pid, 'python', REASON_OPEN_FILE)]
			)
			self.assertEqual([], failed)
			self.assertIsNotNone(process.wait(timeout=10))
		finally:
			process.kill()
			process.wait()

	def test_end_processes_never_ends_fman_itself(self):
		own = LockingProcess(os.getpid(), 'fman', REASON_OPEN_FILE)
		with patch('core.fs.local.lock_finder.psutil.Process') as process_class:
			self.assertEqual([own], end_processes([own]))
		process_class.assert_not_called()

	def test_end_processes_counts_a_vanished_process_as_ended(self):
		gone = LockingProcess(999999, 'gone', REASON_OPEN_FILE)
		with patch(
			'core.fs.local.lock_finder.psutil.Process',
			side_effect=psutil.NoSuchProcess(gone.pid),
		):
			self.assertEqual([], end_processes([gone]))

	def test_end_processes_reports_a_process_it_may_not_end(self):
		elevated = LockingProcess(4, 'System', REASON_OPEN_FILE)
		with patch('core.fs.local.lock_finder.psutil.Process') as process_class:
			process_class.return_value.terminate.side_effect = psutil.AccessDenied(4)
			self.assertEqual([elevated], end_processes([elevated]))

	def test_list_files_walks_nested_directories_and_keeps_plain_files(self):
		with TemporaryDirectory() as directory:
			root = Path(directory)
			nested = root / 'nested'
			nested.mkdir()
			first = root / 'first.txt'
			second = nested / 'second.txt'
			first.touch()
			second.touch()

			self.assertCountEqual(
				[str(first), str(second)], list_files([directory, str(first)])
			)

	def test_list_files_reports_the_growing_file_count_for_each_directory(self):
		with TemporaryDirectory() as directory:
			root = Path(directory)
			nested = root / 'nested'
			nested.mkdir()
			(root / 'first.txt').touch()
			(nested / 'second.txt').touch()

			progress = []
			list_files([directory], progress.append)

		self.assertEqual([1, 2], progress)
