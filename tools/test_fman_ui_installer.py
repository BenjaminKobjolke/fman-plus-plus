"""Tests for the isolated Windows installer update driver."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import psutil
import native_dialogs
import installer_snapshot
from parser import parser


class FakeRegistry:
	def __init__(self, values=None, keys=None):
		self.values = dict(values or {})
		self.keys = set(keys or ())

	def read_value(self, key, name):
		return self.values.get((key, name))

	def write_value(self, key, name, value, value_type):
		self.values[(key, name)] = (value, value_type)

	def delete_value(self, key, name):
		self.values.pop((key, name), None)

	def key_exists(self, key):
		return key in self.keys

	def delete_key(self, key):
		self.keys.discard(key)


def _dialogs_for_process_tree(pid):
	try:
		children = psutil.Process(pid).children(recursive=True)
	except psutil.NoSuchProcess:
		children = []
	return [dialog for process_id in [pid, *(child.pid for child in children)]
		for dialog in native_dialogs.dialogs_for_process(process_id)]


class InstallerParserTest(TestCase):
	def test_parses_all_actions_and_answer_choices(self):
		cases = (
			(['installer', 'launch', '--setup', 'X', '--windows', '2'],
				('launch', None, 2)),
			(['installer', 'start'], ('start', None, 2)),
			(['installer', 'update'], ('update', None, 2)),
			(['installer', 'state'], ('state', None, 2)),
			(['installer', 'close-window', '--index', '0'],
				('close-window', None, 2)),
			(['installer', 'answer', 'retry'], ('answer', 'retry', 2)),
			(['installer', 'answer', 'cancel'], ('answer', 'cancel', 2)),
			(['installer', 'cleanup'], ('cleanup', None, 2)),
		)
		for argv, expected in cases:
			with self.subTest(argv=argv):
				args = parser().parse_args(argv)
				self.assertEqual('installer', args.action)
				self.assertEqual(expected, (
					args.installer_action, getattr(args, 'choice', None),
					getattr(args, 'windows', 2)))

	def test_answer_rejects_other_choices(self):
		with self.assertRaises(SystemExit):
			parser().parse_args(['installer', 'answer', 'other'])


class InstallerSnapshotTest(TestCase):
	def test_round_trip_restores_path_shortcuts_and_absent_keys(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			shortcut = root / 'fman++.lnk'
			shortcut.write_bytes(b'existing shortcut')
			missing = root / 'fman.lnk'
			registry = FakeRegistry(
				{(installer_snapshot.ENVIRONMENT_KEY, 'Path'): ('old-path', 2)},
				{installer_snapshot.FMAN_KEY},
			)
			with patch.object(installer_snapshot, 'shortcut_paths',
					return_value=(shortcut, missing)):
				snapshot = installer_snapshot.take_snapshot(registry)
				shortcut.write_bytes(b'changed')
				missing.write_bytes(b'created')
				registry.write_value(installer_snapshot.ENVIRONMENT_KEY,
					'Path', 'changed', 1)
				registry.keys.update({installer_snapshot.UNINSTALL_KEY})
				installer_snapshot.restore_snapshot(snapshot, registry)
			self.assertEqual(b'existing shortcut', shortcut.read_bytes())
			self.assertFalse(missing.exists())
			self.assertEqual(('old-path', 2), registry.read_value(
				installer_snapshot.ENVIRONMENT_KEY, 'Path'))
			self.assertEqual({installer_snapshot.FMAN_KEY}, registry.keys)




if __name__ == '__main__':
	from unittest import main
	main()
