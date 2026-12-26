"""The pane's home cursor, which "remember last visited" restores from.

A loaded folder's rows end a model transaction, and the file view places the
cursor on the first row before location_loaded reaches the pane. So the pane
cannot tell "nobody placed the cursor" from "a cursor is set" at that point;
it has to know whether the navigation's callback placed it.
"""

from fman import DirectoryPane
from fman.impl.widgets import DirectoryPaneWidget
from PyQt5.QtWidgets import QApplication, QWidget
from unittest import TestCase
from unittest.mock import MagicMock


_APP = QApplication.instance() or QApplication([])

_FOLDER = 'file:///A'
_FIRST_ROW = 'file:///A/a.txt'
_OTHER_ROW = 'file:///A/z.txt'


class PaneHomeCursorTest(TestCase):

	def setUp(self):
		self.view = _FakeFileView()
		self.model = _FakeModel(self.view)
		self.widget = DirectoryPaneWidget.__new__(DirectoryPaneWidget)
		QWidget.__init__(self.widget)
		self.widget._model = self.model
		self.widget._view_mode = _FakeViewMode(self.view)
		self.widget._file_view = MagicMock()
		self.widget._loading_timer = MagicMock()
		self.widget._home_cursor = None
		self.widget._callback_placed_cursor = False

	def tearDown(self):
		self.widget.deleteLater()

	def test_pane_passes_load_delay_to_model(self):
		pane = DirectoryPane(None, self.widget, None)

		pane.set_path(_FOLDER, load_delay_ms=150)

		self.assertEqual(150, self.model.load_delay_ms)

	def test_first_row_is_home_when_no_callback_placed_the_cursor(self):
		self.widget.set_location(_FOLDER)
		self._load()

		self.assertEqual(_FIRST_ROW, self.widget.get_home_cursor())

	def test_first_row_is_home_when_the_callback_left_the_cursor_alone(self):
		self.widget.set_location(_FOLDER, callback=lambda: None)
		self._load()

		self.assertEqual(_FIRST_ROW, self.widget.get_home_cursor())

	def test_first_row_is_home_when_a_batch_placed_it_before_the_callback(self):
		self.widget.set_location(_FOLDER, callback=lambda: None)
		# A batched folder's earlier transaction already put it on the first row:
		self.view.cursor = _FIRST_ROW
		self._load()

		self.assertEqual(_FIRST_ROW, self.widget.get_home_cursor())

	def test_no_home_when_the_callback_placed_the_cursor(self):
		self.widget.set_location(
			_FOLDER, callback=lambda: self.view.place_cursor_at(_OTHER_ROW)
		)
		self._load()

		self.assertIsNone(self.widget.get_home_cursor())
		self.assertEqual(_OTHER_ROW, self.view.get_file_under_cursor())

	def test_callback_of_an_earlier_navigation_does_not_leak(self):
		self.widget.set_location(
			_FOLDER, callback=lambda: self.view.place_cursor_at(_OTHER_ROW)
		)
		self._load()
		self.view.cursor = None
		self.widget.set_location(_FOLDER)
		self._load()

		self.assertEqual(_FIRST_ROW, self.widget.get_home_cursor())

	def _load(self):
		self.model.init_rows()
		self.widget._on_location_loaded(_FOLDER)


class _FakeFileView:
	def __init__(self):
		self.cursor = None
	def get_file_under_cursor(self):
		return self.cursor
	def place_cursor_at(self, url):
		self.cursor = url
	def move_cursor_home(self, toggle_selection=False):
		self.cursor = _FIRST_ROW


class _FakeViewMode:
	def __init__(self, view):
		self._view = view
	def is_miller_columns(self):
		return False
	def active_file_view(self):
		return self._view
	def set_loading(self, message):
		pass


class _FakeModel:
	"""Plays Model._init's order: callback, transaction end, then loaded."""
	def __init__(self, view):
		self._view = view
		self._callback = None
	def set_location(
		self, url, sort_column='', ascending=True, callback=None, onerror=None,
		load_delay_ms=0
	):
		self._callback = callback
		self.load_delay_ms = load_delay_ms
	def init_rows(self):
		if self._callback is not None:
			self._callback()
		# FileListView._on_transaction_ended:
		if self._view.get_file_under_cursor() is None:
			self._view.move_cursor_home()
