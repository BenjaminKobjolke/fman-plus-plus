"""Run via tools\\run_view_tests.bat; this suite owns a QApplication."""

from fman.impl.view import FileListView
from fman.impl.view.miller_columns_view import MillerColumnsView
from fman_unittest.impl.view.compact_view_test import StubPaneModel
from PyQt5.QtWidgets import QApplication
from unittest import TestCase


class MillerColumnsPaneModel(StubPaneModel):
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
			model = MillerColumnsPaneModel(['folder-child', 'child.txt'])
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
		first_child.setCurrentIndex(first_child.model().index(0, 0))
		self.app.processEvents()
		self.assertEqual(3, len(self.view.columns()))

		self.file_view.setCurrentIndex(self.model.index(1, 0))
		self.app.processEvents()

		self.assertEqual(2, len(self.view.columns()))
		self.assertIs(self.view.active_view(), self.file_view)
		self.assertEqual('stub://folder-b', self.created[-1].objectName())

	def test_selecting_a_file_does_not_create_a_column(self):
		self.file_view.setCurrentIndex(self.model.index(2, 0))
		self.app.processEvents()

		self.assertEqual(1, len(self.view.columns()))
		self.assertIs(self.view.active_view(), self.file_view)

	def test_focus_can_move_between_existing_columns(self):
		self.file_view.setCurrentIndex(self.model.index(0, 0))
		self.app.processEvents()
		self.view.focus_next_column()
		self.app.processEvents()

		self.assertIs(self.view.active_view(), self.created[0])
		self.assertTrue(self.view.focus_previous_column())
		self.app.processEvents()
		self.assertIs(self.view.active_view(), self.file_view)

