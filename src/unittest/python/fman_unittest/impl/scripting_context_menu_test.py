"""Exercise context-menu automation inside real Qt popup loops."""

from contextlib import contextmanager
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import DEFAULT, patch

from PyQt5.QtCore import QItemSelectionModel, QPoint, QTimer
from PyQt5.QtWidgets import QApplication, QMenu, QTableView, QWidget

from fman.impl.context_menu_entries import MENU_SEPARATOR, Submenu
from fman.impl.demo_context_menu import open_context_menu_submenu
from fman.impl.scripting.automation import AutomationActions
from fman.impl.scripting.context_menu import ContextMenuSnapshot
from fman.impl.system_context_menu.input_guard import InputGuard
from fman.impl.view import FileListView
from fman.impl.view.compact_view import CompactFileView
from fman.url import as_url
from fman_unittest.impl.system_context_menu.capture_source_test import LocalModel


class ScriptingContextMenuTest(TestCase):
	@classmethod
	def setUpClass(cls) -> None:
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self) -> None:
		directory = Path(self.enterContext(TemporaryDirectory()))
		folder = directory / 'folder'
		folder.mkdir()
		(folder / 'child.txt').write_text('contents', encoding='utf-8')
		(directory / 'cursor').touch()
		(directory / 'selected').touch()
		self.cursor, self.selected, self.folder = (
			as_url(directory / name) for name in ('cursor', 'selected', 'folder')
		)
		self.model = LocalModel(['cursor', 'selected', 'folder'], as_url(directory))
		self.calls = []
		self.window = QWidget()
		self.addCleanup(self.window.close)
		self.window.resize(360, 260)
		self.view = FileListView(
			self.window, self._get_entries, get_command_view=lambda: self.command_view,
		)
		self.command_view = self.view
		self.view.resize(360, 260)
		self.view.setModel(self.model)
		self.view.setCurrentIndex(self.model.find(self.cursor))
		self.view.selectionModel().select(
			self.model.find(self.selected),
			QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows,
		)
		self.window.show()
		self.app.processEvents()
		self.automation = AutomationActions(self.window, None)

	def test_chooses_nested_leaf_while_clicked_folder_is_selected(self) -> None:
		def inspect_and_choose(menu: QMenu) -> None:
			self.assertEqual(self.cursor, self.view.get_file_under_cursor())
			snapshot = self.automation.get_context_menu()
			rename = next(a for a in snapshot.actions if a.caption == 'Rename')
			self.assertEqual(('Manage', 'Rename'), rename.path)
			self.assertTrue(rename.enabled)
			self.assertTrue(rename.visible)
			self.assertEqual([], self.calls)
			self.automation.choose_context_menu(snapshot.menu_id, rename.action_id)
			self.assertFalse(menu.isVisible())
			self.assertEqual([(self.folder,)], self.calls)

		self._in_folder_menu(inspect_and_choose)
		self.assertEqual([], self.view.get_selected_files())
		self.assertEqual([(self.folder,)], self.calls)

	def test_chooses_from_an_open_submenu(self) -> None:
		def inspect_and_choose(menu: QMenu) -> None:
			open_context_menu_submenu('Manage')
			child = QApplication.activePopupWidget()
			self.assertIs(child, menu.actions()[0].menu())
			snapshot = self.automation.get_context_menu()
			self.automation.choose_context_menu(
				snapshot.menu_id, snapshot.actions[0].action_id,
			)
			self.assertFalse(child.isVisible())
			self.assertFalse(menu.isVisible())

		self._in_folder_menu(inspect_and_choose)
		self.assertEqual([(self.folder,)], self.calls)

	def test_chooses_from_a_compact_view_sharing_the_selection(self) -> None:
		compact = CompactFileView(self.view)
		compact.resize(self.view.size())
		compact.setModel(self.model)
		compact.setSelectionModel(self.view.selectionModel())
		self.command_view = compact
		self.view.hide()
		compact.show()

		def inspect_and_choose(menu: QMenu) -> None:
			snapshot = self.automation.get_context_menu()
			self.automation.choose_context_menu(
				snapshot.menu_id, snapshot.actions[0].action_id,
			)

		self._in_folder_menu(inspect_and_choose)
		self.assertEqual([(self.folder,)], self.calls)

	def test_rejects_duplicate_hidden_disabled_and_non_leaf_actions(self) -> None:
		def inspect_and_choose(menu: QMenu) -> None:
			menu.actions()[-2].setEnabled(False)
			menu.actions()[-1].setVisible(False)
			snapshot = self.automation.get_context_menu()
			self.assertEqual(
				['Rename', 'Duplicate', 'Duplicate', 'Disabled', 'Hidden'],
				[action.caption for action in snapshot.actions],
			)
			_, *duplicates, disabled, hidden = snapshot.actions
			self.assertEqual(2, len({action.action_id for action in duplicates}))
			self.assertFalse(disabled.enabled)
			self.assertFalse(hidden.visible)
			for action in (*duplicates, disabled, hidden):
				with self.subTest(caption=action.caption), self._refused(
					'ambiguous|disabled|hidden'
				):
					self.automation.choose_context_menu(
						snapshot.menu_id, action.action_id
					)
			self.assertEqual([], self.calls)
			self.assertTrue(menu.isVisible())

		self._in_folder_menu(inspect_and_choose)

	def test_refuses_absent_and_unrelated_popups(self) -> None:
		with self._refused('No fman'):
			self.automation.get_context_menu()
		popup = QMenu(self.view)
		self.addCleanup(popup.close)
		popup.addAction('Rename', self._unexpected_action)
		popup.popup(QPoint(50, 50))
		with self._refused('No fman'):
			self.automation.get_context_menu()
		self.assertEqual([], self.calls)

	def test_refuses_a_real_menu_from_another_window(self) -> None:
		def inspect_from_other_window(menu: QMenu) -> None:
			other = AutomationActions(QWidget(), None)
			with self._refused('No fman'):
				other.get_context_menu()

		self._in_folder_menu(inspect_from_other_window)

	def test_refuses_closed_or_replaced_menu(self) -> None:
		def inspect_and_close(menu: QMenu) -> None:
			snapshot = self.automation.get_context_menu()
			menu.close()
			self._refuse_choice(snapshot, 'No fman|stale')
			self.saved = snapshot

		self._in_folder_menu(inspect_and_close)
		self._in_folder_menu(lambda menu: self._refuse_choice(self.saved, 'stale'))
		self.assertEqual([], self.calls)

	def test_refuses_when_an_unattached_child_covers_the_menu(self) -> None:
		def inspect_and_cover(menu: QMenu) -> None:
			snapshot = self.automation.get_context_menu()
			child = QMenu(menu)
			child.addAction('Rename', self._unexpected_action)
			child.popup(QPoint(50, 50))
			try:
				self._refuse_choice(snapshot, 'No fman|stale')
			finally:
				child.close()

		self._in_folder_menu(inspect_and_cover)
		self.assertEqual([], self.calls)

	def test_refuses_when_active_popup_chain_changes(self) -> None:
		def inspect_then_open_submenu(menu: QMenu) -> None:
			snapshot = self.automation.get_context_menu()
			open_context_menu_submenu('Manage')
			self._refuse_choice(snapshot, 'stale')
			menu.actions()[0].menu().close()

		self._in_folder_menu(inspect_then_open_submenu)
		self.assertEqual([], self.calls)

	def test_refuses_an_older_read_and_an_unknown_action(self) -> None:
		def inspect_twice(menu: QMenu) -> None:
			first = self.automation.get_context_menu()
			latest = self.automation.get_context_menu()
			self._refuse_choice(first, 'stale')
			with self._refused('unknown'):
				self.automation.choose_context_menu(
					latest.menu_id, first.actions[0].action_id,
				)
			self.automation.choose_context_menu(
				latest.menu_id, latest.actions[0].action_id,
			)
			self._refuse_choice(latest, 'No fman|stale')

		self._in_folder_menu(inspect_twice)
		self.assertEqual([(self.folder,)], self.calls)

	def test_refuses_a_changed_action_tree(self) -> None:
		def inspect_and_change(menu: QMenu) -> None:
			snapshot = self.automation.get_context_menu()
			submenu = menu.actions()[0].menu()
			submenu.removeAction(submenu.actions()[0])
			submenu.addAction('Re&name', self._unexpected_action)
			self._refuse_choice(snapshot, 'stale')

		self._in_folder_menu(inspect_and_change)
		self.assertEqual([], self.calls)

	def test_refuses_a_changed_source_view(self) -> None:
		def inspect_and_change(menu: QMenu) -> None:
			snapshot = self.automation.get_context_menu()
			other_window = QWidget()
			try:
				self.view.setParent(other_window)
				self._refuse_choice(snapshot, 'No fman|stale')
			finally:
				self.view.setParent(self.window)
				self.view.show()

		self._in_folder_menu(inspect_and_change)
		self.assertEqual([], self.calls)

	def test_refuses_a_changed_source_location(self) -> None:
		def inspect_and_change(menu: QMenu) -> None:
			snapshot = self.automation.get_context_menu()
			with patch.object(self.model, 'get_location', return_value=self.folder):
				self._refuse_choice(snapshot, 'stale')

		self._in_folder_menu(inspect_and_change)
		self.assertEqual([], self.calls)

	def test_refuses_when_the_pane_uses_another_view(self) -> None:
		def inspect_and_change(menu: QMenu) -> None:
			snapshot = self.automation.get_context_menu()
			self.command_view = QTableView(self.window)
			self.command_view.show()
			self._refuse_choice(snapshot, 'stale')

		self._in_folder_menu(inspect_and_change)
		self.assertEqual([], self.calls)

	def test_refuses_when_a_close_signal_changes_the_source(self) -> None:
		def inspect_and_choose(menu: QMenu) -> None:
			menu.aboutToHide.connect(self.view.clearSelection)
			snapshot = self.automation.get_context_menu()
			self._refuse_choice(snapshot, 'stale')
			self.assertFalse(menu.isVisible())

		self._in_folder_menu(inspect_and_choose)
		self.assertEqual([], self.calls)

	def test_refuses_a_changed_source_selection(self) -> None:
		def inspect_and_change(menu: QMenu) -> None:
			snapshot = self.automation.get_context_menu()
			self.view.clearSelection()
			self._refuse_choice(snapshot, 'stale')
			with self._refused('stale'):
				self.automation.get_context_menu()

		self._in_folder_menu(inspect_and_change)
		self.assertEqual([], self.calls)

	@skipUnless(sys.platform == 'win32', 'Windows native context menu')
	def test_refuses_during_native_helper_without_dispatching_input(self) -> None:
		def inspect_during_native_helper(menu: QMenu) -> None:
			snapshot = self.automation.get_context_menu()
			with InputGuard(), patch.object(
				QApplication, 'postEvent'
			) as post, patch.object(
				QApplication, 'sendEvent'
			) as send, patch(
				'fman.impl.system_context_menu.recovery.HelperSession.start'
			) as start_helper, patch.multiple(
				'win32api', keybd_event=DEFAULT, mouse_event=DEFAULT,
				PostThreadMessage=DEFAULT, ShellExecute=DEFAULT,
			) as windows_dispatch:
				self._refuse_choice(snapshot, 'Windows context menu.*unsupported')
				with self._refused('Windows context menu.*unsupported'):
					self.automation.get_context_menu()
				for dispatch in (post, send, start_helper, *windows_dispatch.values()):
					dispatch.assert_not_called()

		self._in_folder_menu(inspect_during_native_helper)
		self.assertEqual([], self.calls)

	def _refuse_choice(self, snapshot: ContextMenuSnapshot, message: str) -> None:
		with self._refused(message):
			self.automation.choose_context_menu(
				snapshot.menu_id, snapshot.actions[0].action_id,
			)

	def _get_entries(self, event, clicked, view, offset):
		return [
			Submenu('&Manage', (('Re&name', '', self._record_selection),)),
			MENU_SEPARATOR,
			('&Duplicate', '', self._unexpected_action),
			('D&uplicate', '', self._unexpected_action),
			('&Disabled', '', self._unexpected_action),
			('&Hidden', '', self._unexpected_action),
		]

	def _record_selection(self) -> None:
		self.calls.append(tuple(self.view.get_selected_files()))

	def _unexpected_action(self) -> None:
		self.calls.append(('unexpected action',))

	def _in_folder_menu(self, check) -> None:
		errors = []
		visited = []

		def inside_popup() -> None:
			menu = QApplication.activePopupWidget()
			try:
				self.assertIsInstance(menu, QMenu)
				visited.append(menu)
				check(menu)
			except Exception as error:
				errors.append(error)
			finally:
				if isinstance(menu, QMenu):
					menu.close()

		view = self.command_view
		point = view.visualRect(self.model.find(self.folder)).center()
		self.automation._post_click(view.viewport(), point, 'right', False)
		QTimer.singleShot(0, inside_popup)
		self.app.processEvents()
		if errors:
			raise errors[0]
		self.assertEqual(1, len(visited))

	@contextmanager
	def _refused(self, message: str):
		from fman.impl.scripting.context_menu import ContextMenuUnavailable

		with self.assertRaisesRegex(ContextMenuUnavailable, message):
			yield
