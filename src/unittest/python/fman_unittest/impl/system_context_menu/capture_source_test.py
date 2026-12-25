"""Capturing a menu's source from real file views; owns a QApplication."""

from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.models import Modifiers, ShellTarget, \
	TargetKind
from fman.impl.system_context_menu.presentation import capture_source, \
	to_physical
from fman.impl.system_context_menu.targets import resolve_target
from fman.impl.view import FileListView
from fman.url import join
from fman_unittest.impl.view.miller_columns_view_test import \
	MillerColumnsPaneModel
from PyQt5.QtCore import QModelIndex, QPoint, QRect, Qt
from PyQt5.QtGui import QContextMenuEvent, QScreen
from PyQt5.QtWidgets import QApplication
from unittest import TestCase, skipUnless
from unittest.mock import MagicMock


class LocalModel(MillerColumnsPaneModel):
	def url(self, index):
		return join(self.get_location(), self.item(index.row()).text())

	def find(self, url):
		return super().find('stub://' + url.rsplit('/', 1)[-1])


class CaptureSourceTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.sources = []
		self.view = self._create_view('file://C:/dir', ['a', 'b', 'c'])

	def test_right_click_captures_the_adjusted_selection(self):
		self.view.select(['file://C:/dir/a'])
		source = self._show_menu(self.view, 1)
		self.assertEqual(('file://C:/dir/b',), source.selected)
		self.assertEqual('file://C:/dir/b', source.clicked)
		self.assertFalse(source.by_keyboard)
		self.assertEqual([], self.view.get_selected_files())

	def test_right_click_in_selection_captures_all_of_it(self):
		self.view.select(['file://C:/dir/a', 'file://C:/dir/c'])
		source = self._show_menu(self.view, 2)
		self.assertEqual(
			{'file://C:/dir/a', 'file://C:/dir/c'}, set(source.selected)
		)

	def test_background_click_has_no_clicked_item(self):
		self.view.select(['file://C:/dir/a'])
		source = self._show_menu(self.view, None)
		self.assertIsNone(source.clicked)
		self.assertEqual('file://C:/dir', source.directory)

	def test_keyboard_captures_cursor_position_and_modifiers(self):
		self.view.place_cursor_at('file://C:/dir/c')
		source = self._show_menu(
			self.view, 2, QContextMenuEvent.Keyboard, y_offset=7,
			modifiers=Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier
		)
		self.assertTrue(source.by_keyboard)
		self.assertEqual((), source.selected)
		self.assertEqual('file://C:/dir/c', source.cursor)
		self.assertEqual((-300, 47), source.position)
		self.assertEqual(Modifiers.SHIFT | Modifiers.CONTROL, source.modifiers)

	def test_position_undoes_the_scaling_of_its_screen(self):
		for geometry, scale, position, expected in (
			(QRect(0, 0, 1280, 720), 1.5, QPoint(100, 200), (150, 300)),
			(QRect(-1920, -40, 960, 540), 2, QPoint(-1900, -20), (-1880, 0)),
			(QRect(-1920, 0, 1920, 1080), 1, QPoint(-300, 47), (-300, 47))
		):
			with self.subTest(geometry=geometry):
				screen = MagicMock(spec=QScreen)
				screen.geometry.return_value = geometry
				screen.devicePixelRatio.return_value = scale
				self.assertEqual(expected, to_physical(position, screen))

	@skipUnless(is_windows(), 'Windows shell targets')
	def test_miller_child_column_uses_its_own_directory(self):
		child = self._create_view('file://C:/dir/a', ['child'])
		self.view.select(['file://C:/dir/b'])
		self.assertEqual(
			ShellTarget(TargetKind.ITEMS, (r'C:\dir\a\child',)),
			resolve_target(self._show_menu(child, 0))
		)
		self.assertEqual(
			ShellTarget(TargetKind.BACKGROUND, (r'C:\dir\a',)),
			resolve_target(self._show_menu(child, None))
		)

	def _create_view(self, location, names):
		def get_context_menu(event, clicked, source_view, y_offset):
			self.sources.append(
				capture_source(source_view, event, clicked, y_offset)
			)
			return []
		view = FileListView(None, get_context_menu)
		view.setModel(LocalModel(names, location))
		self.addCleanup(view.deleteLater)
		return view

	def _show_menu(
		self, view, row, reason=QContextMenuEvent.Mouse, y_offset=0,
		modifiers=Qt.NoModifier
	):
		event = QContextMenuEvent(
			reason, QPoint(1, 1), QPoint(-300, 40), modifiers
		)
		index = QModelIndex() if row is None else view.model().index(row, 0)
		view.show_context_menu(event, index, y_offset)
		return self.sources[-1]
