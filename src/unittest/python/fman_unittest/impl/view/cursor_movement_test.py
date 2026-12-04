"""Shift cursor movement tests for the standard and compact file views."""

from fman.impl.view import FileListView
from fman.impl.view.compact_view import CompactFileView
from fman_unittest.impl.view.compact_view_test import StubPaneModel
from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtGui import QKeyEvent
from PyQt5.QtWidgets import QApplication
from unittest import TestCase


class CursorMovementTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self._models = []

	def _create_view(self, compact):
		model = StubPaneModel(['name-%02d.txt' % i for i in range(5)])
		self._models.append(model)
		file_view = FileListView(None, lambda *_: [])
		file_view.setModel(model)
		if compact:
			view = CompactFileView(file_view)
			view.setModel(model)
			view.setSelectionModel(file_view.selectionModel())
		else:
			view = file_view
		self.addCleanup(view.deleteLater)
		if compact:
			self.addCleanup(file_view.deleteLater)
		return model, view

	def _selected_rows(self, view):
		return sorted(index.row() for index in view.selectionModel().selectedRows())

	def test_repeated_shift_down_selects_each_row_passed(self):
		for compact in (False, True):
			with self.subTest(compact=compact):
				model, view = self._create_view(compact)
				view.setCurrentIndex(model.index(0, 0))

				view.move_cursor_down(toggle_selection=True)
				view.move_cursor_down(toggle_selection=True)

				self.assertEqual(2, view.currentIndex().row())
				self.assertEqual([0, 1], self._selected_rows(view))

	def test_reversing_shift_direction_undoes_last_selection_step(self):
		for compact in (False, True):
			with self.subTest(compact=compact):
				model, view = self._create_view(compact)
				view.setCurrentIndex(model.index(0, 0))
				view.move_cursor_down(toggle_selection=True)
				view.move_cursor_down(toggle_selection=True)

				view.move_cursor_up(toggle_selection=True)

				self.assertEqual(1, view.currentIndex().row())
				self.assertEqual([0], self._selected_rows(view))

	def test_repeated_reverse_direction_undoes_each_selection_step(self):
		for compact in (False, True):
			with self.subTest(compact=compact):
				model, view = self._create_view(compact)
				view.setCurrentIndex(model.index(0, 0))
				view.move_cursor_down(toggle_selection=True)
				view.move_cursor_down(toggle_selection=True)

				view.move_cursor_up(toggle_selection=True)
				view.move_cursor_up(toggle_selection=True)

				self.assertEqual(0, view.currentIndex().row())
				self.assertEqual([], self._selected_rows(view))

	def test_shift_release_starts_a_fresh_direction_gesture(self):
		for compact in (False, True):
			with self.subTest(compact=compact):
				model, view = self._create_view(compact)
				view.setCurrentIndex(model.index(0, 0))
				view.move_cursor_down(toggle_selection=True)
				view.move_cursor_down(toggle_selection=True)
				view.keyReleaseEvent(
					QKeyEvent(QEvent.KeyRelease, Qt.Key_Shift, Qt.NoModifier)
				)

				view.move_cursor_up(toggle_selection=True)

				self.assertEqual(1, view.currentIndex().row())
				self.assertEqual([0, 1, 2], self._selected_rows(view))
