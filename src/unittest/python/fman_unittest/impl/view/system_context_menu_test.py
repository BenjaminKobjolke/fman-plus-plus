"""The Windows menu in the file views; this suite owns a QApplication."""

from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.models import ActionSelected, \
	FailureStage, MenuCancelled, MenuFailed, Modifiers, ShellInvoked, \
	ShellTarget, TargetKind
from fman.impl.view import Menu
from fman_unittest.impl.system_context_menu.view_case import LOCATION, ViewCase
from PyQt5 import sip
from PyQt5.QtCore import QEvent, QEventLoop, QPointF, Qt, QTimer
from PyQt5.QtGui import QContextMenuEvent, QKeyEvent, QMouseEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication
from unittest import skipUnless
from unittest.mock import patch

A, B = LOCATION + '/a', LOCATION + '/b'
CUT, COPY = ActionSelected(1), ActionSelected(3)
FAILED = MenuFailed(FailureStage.MENU, timed_out=True)


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class SystemContextMenuTest(ViewCase):
	def setUp(self):
		super().setUp()
		self.ordinary_menus = []
		def exec_menu(menu, _):
			actions = [
				action for action in menu.actions() if not action.isSeparator()
			]
			self.ordinary_menus.append([action.text() for action in actions])
			actions[0].trigger()
		patcher = patch.object(Menu, 'exec', exec_menu)
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_chosen_action_sees_the_clicked_file_once(self):
		self.view.select([A])
		self.supervisor.result = COPY
		self._open_menu(self.view, 1)
		self.assertEqual([('copy', [B])], self.calls)
		self.assertEqual([], self.view.get_selected_files())
		self.assertEqual([], self.ordinary_menus)
		request, = self.supervisor.requests
		self.assertEqual(
			ShellTarget(TargetKind.ITEMS, ('C:\\dir\\b',)), request.target
		)
		self.assertEqual(
			['Cut', '-', 'Copy'], [entry.caption for entry in request.entries]
		)

	def test_click_in_a_selection_keeps_it(self):
		self.view.select([A, B])
		self.supervisor.result = CUT
		self._open_menu(self.view, 0)
		self.assertEqual([('cut', [A, B])], self.calls)
		self.assertEqual([A, B], self.view.get_selected_files())

	def test_all_other_view_modes(self):
		self.supervisor.result = CUT
		for name, view, source in self._create_alternative_views():
			for result in (CUT, FAILED, MenuCancelled()):
				with self.subTest(view=name, result=result):
					self.calls.clear()
					self.ordinary_menus.clear()
					self.supervisor.result = result
					self._open_menu(view, 1)
					clicked = source.model().url(source.model().index(1, 0))
					self.assertEqual(
						[] if result == MenuCancelled() else
						[('cut', [clicked])], self.calls
					)
					self.assertEqual(
						1 if result == FAILED else 0, len(self.ordinary_menus)
					)
					self.assertEqual(
						(clicked[len('file://'):].replace('/', '\\'),),
						self.supervisor.requests[-1].target.paths
					)
					self.assertEqual([], source.get_selected_files())

	def test_background_click(self):
		self.view.select([A])
		self._open_menu(self.view, None)
		self.assertEqual(
			ShellTarget(TargetKind.BACKGROUND, ('C:\\dir',)),
			self.supervisor.requests[0].target
		)
		self.assertEqual([A], self.view.get_selected_files())

	def test_nothing_more_happens_after_cancelling_or_a_windows_action(self):
		for result in (
			MenuCancelled(), ShellInvoked(),
			MenuFailed(FailureStage.INVOCATION, 1)
		):
			with self.subTest(result=result):
				self.supervisor.result = result
				self._open_menu(self.view, 1)
				self.assertEqual([], self.calls)
				self.assertEqual([], self.ordinary_menus)
				self.assertEqual([], self.view.get_selected_files())

	def test_failure_shows_the_ordinary_menu_for_the_same_selection(self):
		self.supervisor.result = FAILED
		self._open_menu(self.view, 1)
		self.assertEqual([['Cut', 'Copy']], self.ordinary_menus)
		self.assertEqual([('cut', [B])], self.calls)
		self.assertEqual([], self.view.get_selected_files())

	def test_failure_shows_nothing_when_the_user_left_fman(self):
		self.supervisor.result = FAILED
		self.is_in_front = False
		self._open_menu(self.view, 1)
		self.assertEqual([], self.ordinary_menus)

	def test_ordinary_menu_when_off_crashed_or_unsupported(self):
		def switch_off():
			self.is_enabled = False
		def crash():
			self.is_enabled = True
			self.supervisor.is_available = False
		def leave_local_files():
			self.supervisor.is_available = True
			self.view.model()._location = 'zip://C:/a.zip'
		for prepare in (switch_off, crash, leave_local_files):
			with self.subTest(prepare.__name__):
				self.ordinary_menus.clear()
				prepare()
				self._open_menu(self.view, 1)
				self.assertEqual([], self.supervisor.requests)
				self.assertEqual([['Cut', 'Copy']], self.ordinary_menus)

	def test_result_is_dropped_when_the_view_changed(self):
		def go_elsewhere():
			self.view.model()._location = 'file://C:/other'
		def select_more():
			self.view.select([A])
		def move_cursor():
			self.view.place_cursor_at(B)
		for change in (select_more, move_cursor, go_elsewhere):
			for result in (CUT, FAILED):
				with self.subTest(change=change.__name__, result=result):
					self.view.place_cursor_at(A)
					self.view.clearSelection()
					self.view.model()._location = LOCATION
					self.supervisor.while_open = change
					self.supervisor.result = result
					self._open_menu(self.view, 1)
					self.assertEqual([], self.calls)
					self.assertEqual([], self.ordinary_menus)

	def test_view_can_be_destroyed_while_the_menu_is_open(self):
		self.supervisor.while_open = lambda: sip.delete(self.view)
		self.supervisor.result = CUT
		self._open_menu(self.view, 1)
		self.assertEqual([], self.calls)
		self.assertEqual([], self.ordinary_menus)

	def test_fman_can_quit_while_the_menu_is_open(self):
		self.supervisor.show = \
			lambda *_: QTimer.singleShot(0, self.app.quit)
		QTimer.singleShot(0, lambda: self._open_menu(self.view, 1))
		self.app.exec()
		self.assertEqual([], self.calls)
		self.assertEqual([], self.view.get_selected_files())

	def test_result_before_show_returns(self):
		self.supervisor.show = lambda _, on_result: on_result(CUT)
		self._open_menu(self.view, 1)
		self.assertEqual([('cut', [B])], self.calls)

	def test_input_waits_but_timers_and_painting_do_not(self):
		keys, clicks, ticks, paints = [], [], [], []
		self.view.key_press_event_filter = lambda _: keys.append(1) or True
		self.view.clicked.connect(clicks.append)
		def send_input():
			QTimer.singleShot(0, lambda: ticks.append(1))
			with patch.object(
				type(self.view), '_paint_backgrounds',
				lambda _: paints.append(1)
			):
				self.view.viewport().update()
				self._send_input()
				self.app.processEvents(QEventLoop.AllEvents)
			self.assertEqual((0, 0), (len(keys), len(clicks)))
			self.assertTrue(ticks)
			self.assertTrue(paints)
			# Another menu, for instance requested by a script:
			self._open_menu(self.view, 0)
		self.supervisor.while_open = send_input
		self._open_menu(self.view, 1)
		self.assertEqual(1, len(self.supervisor.requests))
		self.assertEqual([], self.ordinary_menus)
		self._send_input()
		self.assertEqual((1, 1), (len(keys), len(clicks)))

	def test_action_may_open_a_dialog_and_another_menu(self):
		self.supervisor.result = CUT
		keys = []
		def on_call():
			self.on_call = lambda: None
			self.view.key_press_event_filter = lambda _: keys.append(1) or True
			self._send_input()
			self._open_menu(self.view, 0)
		self.on_call = on_call
		self._open_menu(self.view, 1)
		self.assertEqual([1], keys)
		self.assertEqual([('cut', [B]), ('cut', [A])], self.calls)

	def test_action_runs_with_the_focus_back_in_the_view(self):
		other = type(self.window)()
		self.addCleanup(other.deleteLater)
		def leave():
			other.show()
			other.activateWindow()
			self.app.processEvents()
			self.assertIsNot(self.view, QApplication.focusWidget())
		focused = []
		self.on_call = lambda: focused.append(QApplication.focusWidget())
		self.supervisor.while_open = leave
		for result in (CUT, FAILED):
			self.supervisor.result = result
			self._open_menu(self.view, 1)
		self.assertEqual([self.view, self.view], focused)

	def test_right_button_selection_passes_the_keys_on(self):
		self.view.set_right_button_selection(True)
		self.supervisor.result = CUT
		with patch.object(
			QApplication, 'keyboardModifiers', return_value=Qt.ShiftModifier
		):
			self._press_and_hold_right_button()
		self.assertEqual(
			Modifiers.SHIFT, self.supervisor.requests[0].modifiers
		)
		self.assertEqual([('cut', [B])], self.calls)

	def test_keyboard_uses_the_cursor_without_a_selection(self):
		self.view.place_cursor_at(B)
		self.supervisor.result = CUT
		self._open_menu(self.view, 1, QContextMenuEvent.Keyboard)
		self.assertEqual(
			('C:\\dir\\b',), self.supervisor.requests[0].target.paths
		)
		self.assertEqual([('cut', [])], self.calls)

	def _press_and_hold_right_button(self):
		position = QPointF(
			self.view.visualRect(self.view.model().index(1, 0)).center()
		)
		self.view.mousePressEvent(QMouseEvent(
			QEvent.MouseButtonPress, position, Qt.RightButton, Qt.RightButton,
			Qt.NoModifier
		))
		self.view._hold_timer.stop()
		with patch(
			'fman.impl.view.right_button_selection.QCursor.pos',
			return_value=self.view.viewport().mapToGlobal(position.toPoint())
		):
			self.view._open_hold_menu()

	def _send_input(self):
		self.app.sendEvent(
			self.view, QKeyEvent(QEvent.KeyPress, Qt.Key_F5, Qt.NoModifier)
		)
		index = self.view.model().index(0, 0)
		QTest.mouseClick(
			self.view.viewport(), Qt.LeftButton,
			pos=self.view.visualRect(index).center()
		)
