from core.plugin_binding_conflict_dialog import PluginBindingConflictDialog
from core.plugin_binding_conflict_dialog import show_plugin_binding_conflict_dialog
from core.plugin_binding_conflicts import BindingConflict
from PyQt5.QtCore import QEventLoop, QThread, QTimer
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QLabel
from threading import Thread
import time
from unittest import TestCase
from unittest.mock import patch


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
		self.assertIn(
			'Plugin Example wants to change these shortcuts:',
			[widget.text() for widget in dialog.findChildren(QLabel)],
		)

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

	def test_presenter_runs_dialog_lifecycle_on_the_gui_thread(self):
		conflicts = [BindingConflict('Space', 'select', 'plugin_select')]
		observed = []
		app_thread = self.app.thread()
		original_dialog = PluginBindingConflictDialog

		class RecordingDialog(original_dialog):
			def __init__(self, *args, **kwargs):
				observed.append(('create', QThread.currentThread()))
				super().__init__(*args, **kwargs)

			def exec_(self):
				observed.append(('execute', QThread.currentThread()))
				return super().exec_()

			def refused_conflicts(self):
				observed.append(('read', QThread.currentThread()))
				return super().refused_conflicts()

			def close(self):
				observed.append(('close', QThread.currentThread()))
				return super().close()

			def deleteLater(self):
				observed.append(('dispose', QThread.currentThread()))
				return super().deleteLater()

		finished = []
		loop = QEventLoop()
		self._dialog_deadline = time.monotonic() + 4.5
		with patch(
				'core.plugin_binding_conflict_dialog.PluginBindingConflictDialog',
				RecordingDialog):
			worker = Thread(
				target=lambda: finished.append(
					show_plugin_binding_conflict_dialog('Example', conflicts)
				), daemon=True,
			)
			worker.start()
			QTimer.singleShot(0, lambda: self._accept_active_dialog())
			QTimer.singleShot(5000, loop.quit)
			loop.exec_()

		self.assertFalse(worker.is_alive(), 'presenter did not return to worker')
		self.assertEqual([[]], finished)
		self.assertTrue(observed)
		self.assertTrue(all(thread == app_thread for _, thread in observed))
		self.assertEqual(
			['create', 'execute', 'read', 'dispose'],
			[kind for kind, _thread in observed],
		)

	def test_presenter_returns_none_when_cancelled_and_cleans_up(self):
		with patch(
				'core.plugin_binding_conflict_dialog.PluginBindingConflictDialog'
		) as dialog:
			dialog.return_value.exec_.return_value = 0
			self.assertIsNone(show_plugin_binding_conflict_dialog(
				'Example', [BindingConflict('Space', 'select', 'plugin_select')]
			))
		dialog.return_value.close.assert_not_called()
		dialog.return_value.deleteLater.assert_called_once_with()

	def test_presenter_returns_empty_list_when_every_conflict_is_accepted(self):
		with patch(
				'core.plugin_binding_conflict_dialog.PluginBindingConflictDialog'
		) as dialog:
			dialog.return_value.exec_.return_value = 1
			dialog.return_value.refused_conflicts.return_value = []
			self.assertEqual([], show_plugin_binding_conflict_dialog(
				'Example', [BindingConflict('Space', 'select', 'plugin_select')]
			))
		dialog.return_value.refused_conflicts.assert_called_once_with()
		dialog.return_value.close.assert_not_called()
		dialog.return_value.deleteLater.assert_called_once_with()

	def test_presenter_cleans_up_and_propagates_presentation_errors(self):
		with patch(
				'core.plugin_binding_conflict_dialog.PluginBindingConflictDialog'
		) as dialog:
			dialog.return_value.exec_.side_effect = ValueError('presentation failed')
			with self.assertRaisesRegex(ValueError, 'presentation failed'):
				show_plugin_binding_conflict_dialog(
					'Example', [BindingConflict('Space', 'select', 'plugin_select')]
				)
		dialog.return_value.close.assert_not_called()
		dialog.return_value.deleteLater.assert_called_once_with()

	def _accept_active_dialog(self):
		dialog = self.app.activeModalWidget()
		if dialog is not None:
			dialog.accept()
		elif time.monotonic() < self._dialog_deadline:
			QTimer.singleShot(10, self._accept_active_dialog)
