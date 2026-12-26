"""Set up two panes over a real local filesystem for colour label tests."""
from pathlib import Path
from unittest.mock import Mock, patch

from core.folder_colors import load_colors
from core.fs.local import LocalFileSystem
from core.tests.mock_progress_dialog import MockProgressDialog
from core.tests.test_color_label_results import LabelProfileTestCase
from core.undo_history import history
from fman import DirectoryPane
from fman.impl.plugins.mother_fs import MotherFileSystem
from fman.url import as_url


class ColorLabelCommandTestCase(LabelProfileTestCase):
	def setUp(self) -> None:
		super().setUp()
		history.clear()
		self.addCleanup(history.clear)
		self.local = LocalFileSystem()
		self.fs = MotherFileSystem(None)
		self.fs.add_child(self.local.scheme, self.local)
		self.enterContext(patch('fman.fs._get_mother_fs', return_value=self.fs))
		self.pane = Mock(spec=DirectoryPane)
		self.other_pane = Mock(spec=DirectoryPane)
		self.pane.window = Mock()
		self.pane.window.get_panes.return_value = (self.pane, self.other_pane)
		self.repaint = self.enterContext(patch('core.commands.folder_colors.apply'))

	def _use_progress_dialog(self) -> None:
		self.dialog = MockProgressDialog(self)
		self.enterContext(patch('fman._get_ui', return_value=Mock(
			create_progress_dialog=Mock(return_value=self.dialog)
		)))
		self.enterContext(patch.object(self.dialog, 'cancel', create=True))

	def _assert_labels(self, expected: dict[Path | str, str]) -> None:
		wanted = {
			as_url(path) if isinstance(path, Path) else path: color
			for path, color in expected.items()
		}
		self.assertEqual(wanted, load_colors())
		with patch('fman._get_plugin_support', return_value=self.reopen_profile()):
			self.assertEqual(wanted, load_colors())
