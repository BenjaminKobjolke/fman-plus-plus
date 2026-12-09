"""Run via tools\\run_view_tests.bat; this suite owns a QApplication."""

from fman.impl.view import FileListView
from fman.impl.view.miller_columns_view import MillerColumnsView
from fman_unittest.impl.view.compact_view_test import StubPaneModel
from fman.impl.util.qt.thread import is_in_main_thread
from PyQt5.QtCore import QEvent, Qt, pyqtSignal
from PyQt5.QtGui import QKeyEvent
from PyQt5.QtWidgets import QApplication
from threading import Thread
from unittest import TestCase


class MillerColumnsPaneModel(StubPaneModel):
	location_loaded = pyqtSignal(str)

	def __init__(self, names, location='stub://'):
		super().__init__(names)
		self._location = location

	def get_location(self):
		return self._location

	def set_num_rows_to_preload(self, _num_rows):
		pass


class MillerColumnsViewTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.model = MillerColumnsPaneModel(['folder-a', 'folder-b', 'file.txt'])
		self.file_view = FileListView(None, lambda *_: [])
		self.file_view.setModel(self.model)
		self.created = []

		def create_column(url, _parent):
			model = MillerColumnsPaneModel(['folder-child', 'child.txt'], url)
			view = FileListView(None, lambda *_: [])
			view.setModel(model)
			view.setObjectName(url)
			self.created.append(view)
			return view

		self.view = MillerColumnsView(
			self.file_view, create_column,
			lambda url: url.endswith(('folder-a', 'folder-b', 'folder-child'))
		)
		self.view.show()
		self.app.processEvents()
		self.addCleanup(self.view.deleteLater)

	def test_selecting_a_folder_adds_a_column_and_keeps_parent_active(self):
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		self.app.processEvents()

		self.assertEqual(2, len(self.view.columns()))
		self.assertIs(self.view.active_view(), self.file_view)
		self.assertEqual('stub://folder-a', self.created[0].objectName())

	def test_changing_folder_selection_replaces_deeper_columns(self):
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		self.app.processEvents()
		first_child = self.view.columns()[1]
		self.view.focus_next_column()
		first_child.setCurrentIndex(first_child.model().index(0, 0))
		self.app.processEvents()
		self.assertEqual(3, len(self.view.columns()))

		self.view.focus_previous_column()
		self.file_view.setCurrentIndex(self.model.index(1, 0))
		self.app.processEvents()

		self.assertEqual(2, len(self.view.columns()))
		self.assertIs(self.view.active_view(), self.file_view)
		self.assertEqual('stub://folder-b', self.created[-1].objectName())

	def test_cursor_placed_in_a_loaded_child_keeps_parent_active(self):
		# A child column puts its cursor on its first row once it has loaded.
		# That must not move the active column away from the one being used.
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		self.app.processEvents()
		child = self.view.columns()[1]
		child.setCurrentIndex(child.model().index(1, 0))
		self.app.processEvents()

		self.assertIs(self.view.active_view(), self.file_view)

	def test_cursor_placed_in_an_inactive_column_opens_no_column(self):
		# Otherwise every loaded column opens its first folder, down the tree.
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		self.app.processEvents()
		child = self.view.columns()[1]
		child.setCurrentIndex(child.model().index(0, 0))
		self.app.processEvents()

		self.assertEqual(2, len(self.view.columns()))

	def test_focusing_the_last_column_opens_the_folder_under_its_cursor(self):
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		self.app.processEvents()
		child = self.view.columns()[1]
		child.setCurrentIndex(child.model().index(0, 0))
		self.view.focus_next_column()
		self.app.processEvents()

		self.assertEqual(3, len(self.view.columns()))

	def test_turning_on_opens_the_folder_under_the_cursor(self):
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		view = MillerColumnsView(
			self.file_view, lambda url, _parent: self._new_column(url),
			lambda url: url.endswith('folder-a')
		)
		self.addCleanup(view.deleteLater)

		self.assertEqual(2, len(view.columns()))

	def test_removing_the_active_column_activates_the_column_left_of_it(self):
		activated = []
		self.view.active_view_changed.connect(activated.append)
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		self.app.processEvents()
		self.view.focus_next_column()
		self.view.reset()

		self.assertIs(self.view.active_view(), self.file_view)
		self.assertIs(activated[-1], self.file_view)

	def test_reset_from_a_command_thread_runs_in_the_main_thread(self):
		# Plugin commands call pane.set_path(...) - and so reset() - from a
		# worker thread. Deleting columns there leaves dangling models.
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		self.app.processEvents()
		threads = []
		remove = self.view._remove_columns_after
		def record(index):
			threads.append(is_in_main_thread())
			remove(index)
		self.view._remove_columns_after = record
		worker = Thread(target=self.view.reset)
		worker.start()
		while worker.is_alive():
			self.app.processEvents()
		worker.join()

		self.assertEqual([True], threads)
		self.assertEqual(1, len(self.view.columns()))

	def test_tab_and_shift_tab_move_between_columns(self):
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		self.app.processEvents()

		self.assertTrue(self._press(self.file_view, Qt.Key_Tab))
		self.assertIs(self.view.active_view(), self.created[0])
		self.assertTrue(self._press(self.created[0], Qt.Key_Backtab))
		self.assertIs(self.view.active_view(), self.file_view)
		self.view.focus_next_column()
		self.assertTrue(
			self._press(self.created[0], Qt.Key_Tab, Qt.ShiftModifier)
		)
		self.assertIs(self.view.active_view(), self.file_view)

	def test_tab_at_the_last_column_switches_pane_by_default(self):
		self.file_view.setCurrentIndex(self.model.index(2, 0))
		self.app.processEvents()
		self.assertFalse(self._press(self.file_view, Qt.Key_Tab))
		self.assertFalse(self._press(self.file_view, Qt.Key_Backtab))

	def test_tab_can_be_kept_inside_the_columns(self):
		self.view.set_tab_switches_pane(False)
		self.file_view.setCurrentIndex(self.model.index(2, 0))
		self.app.processEvents()

		self.assertTrue(self._press(self.file_view, Qt.Key_Tab))
		self.assertTrue(self._press(self.file_view, Qt.Key_Backtab))
		self.assertIs(self.view.active_view(), self.file_view)

	def test_tab_stays_inside_the_columns_with_only_one_pane_visible(self):
		view = MillerColumnsView(
			self.file_view, lambda url, _parent: self._new_column(url),
			lambda url: False, other_pane_visible=lambda: False
		)
		self.addCleanup(view.deleteLater)
		event = QKeyEvent(QEvent.KeyPress, Qt.Key_Tab, Qt.NoModifier)

		self.assertTrue(view.eventFilter(self.file_view, event))

	def _press(self, view, key, modifiers=Qt.NoModifier):
		event = QKeyEvent(QEvent.KeyPress, key, modifiers)
		return self.view.eventFilter(view, event)

	def _new_column(self, url):
		view = FileListView(None, lambda *_: [])
		view.setModel(MillerColumnsPaneModel(['child.txt']))
		view.setObjectName(url)
		return view

	def test_selecting_a_file_does_not_create_a_column(self):
		self.file_view.setCurrentIndex(self.model.index(2, 0))
		self.app.processEvents()

		self.assertEqual(1, len(self.view.columns()))
		self.assertIs(self.view.active_view(), self.file_view)

	def test_restores_saved_columns_and_active_column(self):
		self._restore(
			['stub://', 'stub://folder-b', 'stub://folder-child'], 1
		)

		self.assertEqual(
			['stub://', 'stub://folder-b', 'stub://folder-child'],
			self.view.column_locations()
		)
		self.assertIs(self.view.active_view(), self.view.columns()[1])
		self.assertEqual(1, self.view.active_index())

	def test_restore_replaces_a_column_the_root_already_opened(self):
		# The pane puts the root's cursor on its first row before restoring.
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		self.app.processEvents()

		self._restore(['stub://', 'stub://folder-b'], 0)

		self.assertEqual(
			['stub://', 'stub://folder-b'], self.view.column_locations()
		)
		self.assertIs(self.view.active_view(), self.file_view)

	def test_restore_when_the_cursor_already_is_on_the_saved_folder(self):
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		self.app.processEvents()

		self._restore(['stub://', 'stub://folder-a'], 0)

		self.assertEqual(
			['stub://', 'stub://folder-a'], self.view.column_locations()
		)
		self.assertIs(self.view.active_view(), self.file_view)

	def test_restore_stops_at_a_folder_that_is_gone(self):
		self._restore(['stub://', 'stub://folder-b', 'stub://gone'], 2)

		# The active index is clamped to the last restored column. Focusing it
		# may then open the folder under its cursor, as focusing it always does.
		self.assertEqual(
			['stub://', 'stub://folder-b'], self.view.column_locations()[:2]
		)
		self.assertIs(self.view.active_view(), self.view.columns()[1])

	def test_restore_ignores_the_chain_when_the_root_differs(self):
		self._restore(['stub://elsewhere', 'stub://folder-b'], 1)

		self.assertNotIn('stub://folder-b', self.view.column_locations())
		self.assertIs(self.view.active_view(), self.file_view)

	def _restore(self, urls, active_index):
		# Child models do not load by themselves here: announce each load,
		# as the real model does from its worker thread.
		self.view.restore_columns(urls, active_index)
		index = 1
		while index < len(self.view.columns()):
			model = self.view.columns()[index].model()
			model.location_loaded.emit(model.get_location())
			index += 1
		self.app.processEvents()

	def test_focus_can_move_between_existing_columns(self):
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		self.app.processEvents()
		self.view.focus_next_column()
		self.app.processEvents()

		self.assertIs(self.view.active_view(), self.created[0])
		self.assertTrue(self.view.focus_previous_column())
		self.app.processEvents()
		self.assertIs(self.view.active_view(), self.file_view)

