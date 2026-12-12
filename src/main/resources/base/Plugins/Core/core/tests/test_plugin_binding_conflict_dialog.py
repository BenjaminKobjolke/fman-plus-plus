from core.plugin_binding_conflict_dialog import PluginBindingConflictDialog
from core.plugin_binding_conflicts import BindingConflict
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication
from unittest import TestCase


class PluginBindingConflictDialogTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def test_all_rows_start_checked_and_unchecked_conflicts_are_returned(self):
		conflicts = [
			BindingConflict('Space', 'toggle_selection', 'plugin_action'),
			BindingConflict('F1', 'help', 'plugin_help'),
		]
		dialog = PluginBindingConflictDialog('Example', conflicts)
		self.addCleanup(dialog.deleteLater)

		self.assertEqual(Qt.Checked, dialog._list.item(0).checkState())
		self.assertEqual(Qt.Checked, dialog._list.item(1).checkState())
		self.assertGreaterEqual(
			dialog._list.width(), dialog._list.sizeHintForColumn(0) + 88,
		)
		self.assertEqual(
			'Space: toggle_selection → plugin_action',
			dialog._list.item(0).text(),
		)
		dialog._list.item(1).setCheckState(Qt.Unchecked)
		self.assertEqual([conflicts[1]], dialog.refused_conflicts())
