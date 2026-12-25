"""File views with a stand-in for the helper; needs a QApplication."""

from fman.impl.system_context_menu.models import MenuCancelled
from fman.impl.system_context_menu.presenter import ContextMenuPresenter
from fman.impl.view import FileListView
from fman.impl.view.compact_view import CompactFileView
from fman.impl.view.miller_columns_view import MillerColumnsView
from fman.impl.view.thumbnail_settings import ThumbnailSettings
from fman.impl.view.thumbnail_view import ThumbnailFileView
from fman_unittest.impl.system_context_menu.capture_source_test import \
	LocalModel
from functools import partial
from PyQt5.QtCore import QObject, QPoint, QTimer, pyqtSignal
from PyQt5.QtGui import QContextMenuEvent
from PyQt5.QtWidgets import QApplication, QVBoxLayout, QWidget
from unittest import TestCase
from unittest.mock import Mock

LOCATION = 'file://C:/dir'


class StubSupervisor(QObject):
	"""Answers from the event loop, like a helper process."""
	failed = pyqtSignal()

	def __init__(self):
		super().__init__()
		self.is_available = True
		self.result = MenuCancelled()
		self.requests = []
		self.while_open = lambda: None
		self.report_failures = Mock()

	def show(self, request, on_result):
		self.requests.append(request)
		QTimer.singleShot(0, partial(self._answer, on_result))

	def _answer(self, on_result):
		self.while_open()
		on_result(self.result)


class Window(QWidget):
	def __init__(self):
		super().__init__()
		self.setLayout(QVBoxLayout())
		self.dialog = None

	def get_open_dialog(self):
		return self.dialog


class ViewCase(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.window = Window()
		self.addCleanup(self.window.deleteLater)
		self.supervisor = StubSupervisor()
		self.is_enabled = self.is_in_front = True
		self.calls = []
		self.on_call = lambda: None
		self.presenter = ContextMenuPresenter(
			self.supervisor, self.window, lambda: self.is_enabled,
			lambda: self.is_in_front
		)
		self.view = self._create_view(LOCATION, ['a', 'b', 'folder'])
		self.window.layout().addWidget(self.view)
		self.window.resize(400, 300)
		self.window.show()
		self.window.activateWindow()
		self.view.setFocus()
		self.app.processEvents()

	def _create_view(self, location, names):
		view = FileListView(self.window, self._get_context_menu)
		view.setModel(LocalModel(names, location))
		view.request_rows = Mock()
		return view

	def _get_context_menu(self, event, clicked, view, y_offset):
		# A generator, like ContextMenuProvider's.
		entries = (entry for entry in (
			('Cut', 'Ctrl+X', partial(self._call, 'cut', view)),
			('-', '', None),
			('Copy', '', partial(self._call, 'copy', view))
		))
		return self.presenter.present(entries, view, event, clicked, y_offset)

	def _call(self, name, view):
		self.calls.append((name, view.get_selected_files()))
		self.on_call()

	def _open_menu(self, view, row, reason=QContextMenuEvent.Mouse):
		if row is None:
			position = QPoint(
				view.viewport().width() - 1, view.viewport().height() - 1
			)
		else:
			position = view.visualRect(view.model().index(row, 0)).center()
		view.contextMenuEvent(QContextMenuEvent(
			reason, position, view.viewport().mapToGlobal(position)
		))

	def _create_alternative_views(self):
		"""Each with the view that must be the source of the menu."""
		compact = CompactFileView(self.view)
		thumbnails = ThumbnailFileView(self.view, Mock(
			_settings=ThumbnailSettings(), get=Mock(return_value=None)
		))
		for view in (compact, thumbnails):
			view.setModel(self.view.model())
			view.setSelectionModel(self.view.selectionModel())
			self._show(view)
			yield type(view).__name__, view, self.view
		columns = MillerColumnsView(
			self.view,
			lambda url, _: self._create_view(url, ['child', 'other']),
			lambda url: url.endswith('/folder')
		)
		self._show(columns)
		self.view.place_cursor_at(LOCATION + '/folder')
		self.app.processEvents()
		child = columns.columns()[1]
		yield 'MillerColumnsView', child, child

	def _show(self, view):
		view.resize(400, 300)
		view.show()
		self.app.processEvents()
		self.addCleanup(view.deleteLater)
