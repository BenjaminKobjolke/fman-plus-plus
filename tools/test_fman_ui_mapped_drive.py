from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))

import mapped_drive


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
			['subst', 'Z:', '/d'], check=False, capture_output=True, text=True,
		)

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
