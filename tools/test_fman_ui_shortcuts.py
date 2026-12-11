"""Tests for the folder shortcut fixtures of the fman UI driver."""

import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import shortcut_fixtures
from shortcut_fixtures import (
	LOCAL_SHORTCUT, OFFLINE_SHORTCUT, OFFLINE_TARGET, make_shortcut_fixtures,
)


@skipUnless(os.name == 'nt', 'folder shortcuts are a Windows fixture')
class ShortcutFixturesTest(TestCase):
	def test_make_shortcut_fixtures_writes_both_shortcuts_into_left(self):
		with TemporaryDirectory() as temp:
			left = Path(temp)
			with patch.object(shortcut_fixtures, '_write_shortcut') as write:
				fixtures = make_shortcut_fixtures(left)
			self.assertEqual(
				[call(left / LOCAL_SHORTCUT, left / 'folder')], write.call_args_list)
			self.assertEqual(
				shortcut_fixtures.OFFLINE_TEMPLATE.read_bytes(),
				fixtures.offline.read_bytes(),
			)
			self.assertEqual({
				'local': str(left / LOCAL_SHORTCUT),
				'offline': str(left / OFFLINE_SHORTCUT),
				'offline_target': OFFLINE_TARGET,
			}, fixtures.to_dict())

	def test_offline_template_targets_the_unreachable_share(self):
		from win32com.client import Dispatch
		template = Dispatch('WScript.Shell').CreateShortcut(
			str(shortcut_fixtures.OFFLINE_TEMPLATE))
		self.assertEqual(OFFLINE_TARGET, template.TargetPath)

	def test_write_shortcut_round_trips_a_local_target(self):
		# Only the local target: writing the offline one may touch the network.
		from win32com.client import Dispatch
		with TemporaryDirectory() as temp:
			target = Path(temp) / 'folder'
			target.mkdir()
			path = Path(temp) / 'link.lnk'
			shortcut_fixtures._write_shortcut(path, target)
			read_back = Dispatch('WScript.Shell').CreateShortcut(str(path))
			self.assertEqual(
				os.path.normcase(str(target)),
				os.path.normcase(read_back.TargetPath))


if __name__ == '__main__':
	from unittest import main
	main()
