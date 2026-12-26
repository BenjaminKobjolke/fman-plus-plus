"""FileListView selection tests use a QApplication of their own."""

from fman.impl.view import FileListView
from PyQt5.QtCore import pyqtSignal
from PyQt5.QtGui import QStandardItemModel
from PyQt5.QtWidgets import QApplication
from unittest import TestCase
from unittest.mock import Mock


class SelectionModel(QStandardItemModel):
	sort_order_changed = pyqtSignal(int, int)
	transaction_ended = pyqtSignal()

	def __init__(self):
		super().__init__(5, 2)
		self.urls = ['first', 'second', 'third', 'fourth', 'fifth']
		self.url_calls = 0

	def find(self, url):
		try:
			return self.index(self.urls.index(url), 0)
		except ValueError:
			raise ValueError(url) from None

	def url(self, index):
		self.url_calls += 1
		return self.urls[index.row()]

	def get_location(self) -> str:
		return 'stub://'

	def removeRow(self, row, parent=None):
		del self.urls[row]
		return super().removeRow(row)


class FileListSelectionTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.view = FileListView(None, lambda *_: [])
		self.view.setModel(SelectionModel())
		self.addCleanup(self.view.deleteLater)

	def test_non_contiguous_selection_emits_once(self):
		changed = Mock()
		self.view.selectionModel().selectionChanged.connect(changed)
		self.view.select(['first', 'third', 'unknown', 'fifth'], ignore_errors=True)
		self.assertEqual(
			[0, 2, 4],
			sorted(index.row() for index in self.view.selectionModel().selectedRows())
		)
		changed.assert_called_once()

	def test_deselecting_many_urls_emits_once(self):
		self.view.select(['first', 'second', 'third', 'fourth', 'fifth'])
		changed = Mock()
		self.view.selectionModel().selectionChanged.connect(changed)
		self.view.deselect(['first', 'second', 'unknown', 'fourth'], ignore_errors=True)
		self.assertEqual(['third', 'fifth'], self.view.get_selected_files())
		changed.assert_called_once()

	def test_unknown_url_keeps_earlier_selection(self):
		with self.assertRaises(ValueError):
			self.view.select(['first', 'unknown'])
		self.assertEqual(
			[0], [index.row() for index in self.view.selectionModel().selectedRows()]
		)

	def test_string_is_rejected(self):
		with self.assertRaises(ValueError):
			self.view.select('first')

	def test_selected_files_are_built_once_per_selection(self):
		self.view.select(['first', 'third'])
		self.assertEqual(['first', 'third'], self.view.get_selected_files())
		calls = self.view.model().url_calls
		self.view.get_selected_files().append('mutated')
		self.assertEqual(['first', 'third'], self.view.get_selected_files())
		self.assertEqual(calls, self.view.model().url_calls)

	def test_selection_change_refreshes_selected_files(self):
		self.view.select(['first'])
		self.view.get_selected_files()
		self.view.select(['fifth'])
		self.assertEqual(['first', 'fifth'], self.view.get_selected_files())

	def test_removed_row_refreshes_selected_files(self):
		self.view.select(['first', 'third'])
		self.view.get_selected_files()
		self.view.model().removeRow(0)
		self.assertEqual(['third'], self.view.get_selected_files())
