from PyQt5.QtWidgets import QApplication, QWidget
from unittest import TestCase

from core.plugin_info_dialog import _PluginInfoDialog
from fman.impl.quicksearch_text_sizes import TEXT_STEP_PTS


_APP = QApplication.instance() or QApplication([])


class PluginInfoDialogTest(TestCase):
	def _dialog(self, markdown, font_pts=10, parent_size=(1200, 900)):
		parent = QWidget()
		parent.resize(*parent_size)
		dialog = _PluginInfoDialog('Plugin', markdown, font_pts, parent)
		self.addCleanup(dialog.deleteLater)
		self.addCleanup(parent.deleteLater)
		return dialog

	def test_larger_font_makes_dialog_larger(self):
		small = self._dialog('A short description.', 10)
		large = self._dialog('A short description.', 18)
		self.assertGreater(large.width(), small.width())
		self.assertGreater(large.height(), small.height())

	def test_long_description_is_capped_and_short_one_is_not(self):
		parent_size = (500, 400)
		long = self._dialog('Long description. ' * 1000, parent_size=parent_size)
		short = self._dialog('Short.', parent_size=parent_size)
		self.assertLessEqual(long.width(), int(parent_size[0] * .8))
		self.assertLessEqual(long.height(), int(parent_size[1] * .8))
		self.assertLess(short.width(), int(parent_size[0] * .8))
		self.assertLess(short.height(), int(parent_size[1] * .8))

	def test_short_description_is_wider_than_tall(self):
		markdown = '# TortoiseGit4Fman\n\nPlugin to use Tortoise Git directly in fman.'
		dialog = self._dialog(markdown, 16, parent_size=(1900, 1050))
		self.assertGreater(dialog.width(), dialog.height())

	def test_heading_uses_body_size_plus_text_step(self):
		font_pts = 11
		dialog = self._dialog('# Heading\n\nBody', font_pts)
		block = dialog._description.document().firstBlock()
		self.assertEqual(font_pts + TEXT_STEP_PTS,
			block.charFormat().font().pointSize())
