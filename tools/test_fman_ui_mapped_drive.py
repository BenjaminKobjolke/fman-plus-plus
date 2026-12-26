import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
import sys

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))

from cleanup_stages import CleanupLimits, CleanupStage, CleanupStageError
import mapped_drive


@skipUnless(os.name == 'nt', 'Windows-only drive mapping')
class MappedDriveTest(TestCase):
	def test_maps_the_first_unused_letter_to_the_session_fixture(self):
		with TemporaryDirectory() as temp:
			fixture = Path(temp) / 'mapped_drive'
			fixture.mkdir()
			occupied = (1 << (ord('Z') - ord('A'))) | (1 << (ord('Y') - ord('A')))
			run = Mock(return_value=Mock(returncode=0))
			with patch.object(mapped_drive.os, 'name', 'nt'), \
				patch.object(mapped_drive, '_logical_drives_mask',
					return_value=occupied), \
				patch.object(mapped_drive.subprocess, 'run', run):
				mapping = mapped_drive.map_drive(fixture)
		self.assertEqual('X:', mapping.letter)
		self.assertEqual(fixture, mapping.path)
		run.assert_called_once_with(
			['subst', 'X:', str(fixture)], check=False,
			capture_output=True, text=True,
		)

	def test_retries_a_letter_taken_after_the_availability_check(self):
		with TemporaryDirectory() as temp:
			fixture = Path(temp)
			run = Mock(side_effect=[Mock(returncode=1), Mock(returncode=0)])
			with patch.object(mapped_drive.os, 'name', 'nt'), \
				patch.object(mapped_drive, '_logical_drives_mask', return_value=0), \
				patch.object(mapped_drive.subprocess, 'run', run):
				mapping = mapped_drive.map_drive(fixture)
		self.assertEqual('Y:', mapping.letter)
		self.assertEqual(['Z:', 'Y:'], [call.args[0][1] for call in run.call_args_list])

	def test_does_not_remove_a_drive_that_no_longer_points_to_its_fixture(self):
		mapping = mapped_drive.MappedDrive('Z:', Path('C:/session/fixture'))
		run = Mock()
		with patch.object(
				mapped_drive, '_query_dos_device',
				return_value=r'\??\C:\other'):
			result = mapped_drive.unmap_drive(mapping, run=run)
		self.assertFalse(result)
		run.assert_not_called()

	def test_unmaps_only_when_the_drive_still_targets_its_fixture(self):
		mapping = mapped_drive.MappedDrive('Z:', Path('C:/session/fixture'))
		run = Mock(return_value=Mock(returncode=0))
		with patch.object(mapped_drive, '_query_dos_device',
				return_value=r'\??\C:\session\fixture'):
			self.assertTrue(mapped_drive.unmap_drive(mapping, run=run))
		run.assert_called_once_with(
			['subst', 'Z:', '/d'], check=False,
			stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
			timeout=5,
		)

	def test_unmap_timeout_names_the_stage_and_accepts_an_injected_limit(self):
		mapping = mapped_drive.MappedDrive('Z:', Path('C:/session/fixture'))
		limits = CleanupLimits(drive_unmap_seconds=0.1)

		def run(command, *, timeout, **_kwargs):
			self.assertEqual(limits.drive_unmap_seconds, timeout)
			raise subprocess.TimeoutExpired(command, timeout)

		with patch.object(mapped_drive, '_query_dos_device',
				return_value=r'\??\C:\session\fixture'):
			with self.assertRaisesRegex(
					CleanupStageError, 'drive unmapping.*timed out') as error:
				mapped_drive.unmap_drive(mapping, run=run, limits=limits)
		self.assertIs(CleanupStage.DRIVE_UNMAP, error.exception.result.stage)

	def test_failed_unmap_reports_an_owned_mapping_that_remains(self):
		mapping = mapped_drive.MappedDrive('Z:', Path('C:/session/fixture'))
		run = Mock(return_value=Mock(returncode=1))
		with patch.object(mapped_drive, '_query_dos_device',
				return_value=r'\??\C:\session\fixture'):
			with self.assertRaisesRegex(
					CleanupStageError, 'drive unmapping.*exit code 1'):
				mapped_drive.unmap_drive(mapping, run=run)

	def test_failed_unmap_allows_a_mapping_that_disappeared(self):
		mapping = mapped_drive.MappedDrive('Z:', Path('C:/session/fixture'))
		run = Mock(return_value=Mock(returncode=1))
		with patch.object(mapped_drive, '_query_dos_device',
				side_effect=(r'\??\C:\session\fixture', None)):
			self.assertFalse(mapped_drive.unmap_drive(mapping, run=run))

	def test_unmap_timeout_stops_the_subprocess(self):
		mapping = mapped_drive.MappedDrive('Z:', Path('C:/session/fixture'))
		with TemporaryDirectory() as temp:
			pid_file = Path(temp) / 'pid'
			program = '\n'.join((
				'from pathlib import Path',
				'from threading import Event',
				'import os, sys',
				'Path(sys.argv[1]).write_text(str(os.getpid()))',
				'Event().wait()',
			))

			def run(_command, **kwargs):
				return subprocess.run(
					[sys.executable, '-c', program, str(pid_file)], **kwargs)

			with patch.object(mapped_drive, '_query_dos_device',
					return_value=r'\??\C:\session\fixture'):
				started = monotonic()
				with self.assertRaisesRegex(
						CleanupStageError, 'drive unmapping.*timed out'):
					mapped_drive.unmap_drive(mapping, run=run,
						limits=CleanupLimits(drive_unmap_seconds=1))
			self.assertLess(monotonic() - started, 5)
			self.assertFalse(psutil.pid_exists(int(pid_file.read_text())))

	def test_mapping_is_windows_only(self):
		with patch.object(mapped_drive.os, 'name', 'posix'):
			with self.assertRaisesRegex(RuntimeError, 'Windows'):
				mapped_drive.map_drive(Path('/tmp/fixture'))

	def test_reports_when_no_drive_letter_is_available(self):
		with TemporaryDirectory() as temp:
			mask = sum(1 << (ord(letter[0]) - ord('A'))
				for letter in mapped_drive.DRIVE_LETTERS)
			run = Mock()
			with patch.object(mapped_drive.os, 'name', 'nt'), \
				patch.object(mapped_drive, '_logical_drives_mask', return_value=mask), \
				patch.object(mapped_drive.subprocess, 'run', run):
				with self.assertRaisesRegex(RuntimeError, 'No unused drive letter'):
					mapped_drive.map_drive(Path(temp))
			run.assert_not_called()


if __name__ == '__main__':
	from unittest import main
	main()
