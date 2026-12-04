import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))

import open_with_test_app
import fixtures


class OpenWithTestAppTest(TestCase):
	def test_reads_the_expected_file_and_writes_a_session_receipt(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			fixture = root / 'mapped_drive.txt'
			fixture.write_text(fixtures.MAPPED_DRIVE_CONTENT, encoding='utf-8')
			profile = root / 'profile'
			profile.mkdir()
			(root / 'session.json').write_text(json.dumps({
				'profile': str(profile),
				'mapped_drive': {'path': str(root)},
				'mapped_drive_file': str(fixture),
			}), encoding='utf-8')
			receipt = open_with_test_app.read_fixture(fixture, fixture, root)
			self.assertEqual(fixtures.MAPPED_DRIVE_CONTENT, receipt['content'])
			self.assertEqual(fixture.name, receipt['file'])
			self.assertEqual(receipt, json.loads(
				(root / fixtures.MAPPED_DRIVE_RECEIPT).read_text(encoding='utf-8')))

	def test_rejects_a_requested_file_outside_the_mapped_fixture(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			fixture = root / 'mapped_drive.txt'
			fixture.write_text(fixtures.MAPPED_DRIVE_CONTENT, encoding='utf-8')
			profile = root / 'profile'
			profile.mkdir()
			(root / 'session.json').write_text(json.dumps({
				'profile': str(profile),
				'mapped_drive': {'path': str(root)},
				'mapped_drive_file': str(fixture),
			}), encoding='utf-8')
			outside = root.parent / 'caller.txt'
			outside.write_text('personal data', encoding='utf-8')
			with self.assertRaisesRegex(ValueError, 'expected fixture'):
				open_with_test_app.read_fixture(outside, fixture, root)
			self.assertFalse((root / fixtures.MAPPED_DRIVE_RECEIPT).exists())

	def test_rejects_an_expected_path_outside_the_session_fixture_root(self):
		with TemporaryDirectory() as temp:
			base = Path(temp)
			root = base / 'session'
			root.mkdir()
			fixture_root = root / 'mapped_drive'
			fixture_root.mkdir()
			fixture = fixture_root / fixtures.MAPPED_DRIVE_FILE
			fixture.write_text(fixtures.MAPPED_DRIVE_CONTENT, encoding='utf-8')
			profile = root / 'profile'
			profile.mkdir()
			outside = base / fixtures.MAPPED_DRIVE_FILE
			outside.write_text(fixtures.MAPPED_DRIVE_CONTENT, encoding='utf-8')
			(root / 'session.json').write_text(json.dumps({
				'profile': str(profile),
				'mapped_drive': {'path': str(fixture_root)},
				'mapped_drive_file': str(outside),
			}), encoding='utf-8')
			with self.assertRaisesRegex(ValueError, 'session mapped fixture'):
				open_with_test_app.read_fixture(outside, outside, root)
			self.assertFalse((root / fixtures.MAPPED_DRIVE_RECEIPT).exists())

	def test_rejects_a_receipt_root_outside_the_expected_session(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			fixture = root / 'mapped_drive.txt'
			fixture.write_text(fixtures.MAPPED_DRIVE_CONTENT, encoding='utf-8')
			with self.assertRaisesRegex(ValueError, 'session root'):
				open_with_test_app.read_fixture(fixture, fixture, root / 'missing')


if __name__ == '__main__':
	from unittest import main
	main()
