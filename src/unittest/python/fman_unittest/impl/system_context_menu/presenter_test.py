"""The menu with real helpers and its error messages; owns a QApplication."""

from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.models import ActionSelected
from fman.impl.system_context_menu.presenter import ContextMenuPresenter
from fman.impl.view import Menu
from fman_unittest.impl.system_context_menu.helper_process_case import \
	SupervisorCase
from fman_unittest.impl.system_context_menu.view_case import LOCATION, ViewCase
from PyQt5.QtWidgets import QApplication, QMenu
from unittest import skipUnless
from unittest.mock import patch


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class RealHelperTest(SupervisorCase, ViewCase):
	setUpClass = ViewCase.setUpClass

	def setUp(self):
		SupervisorCase.setUp(self)
		supervisor = self.supervisor
		ViewCase.setUp(self)
		self.supervisor = supervisor
		self.presenter = ContextMenuPresenter(
			supervisor, self.window, lambda: True, lambda: True
		)
		self.ordinary_menus = []
		patcher = patch.object(
			Menu, 'exec', lambda menu, _: self.ordinary_menus.append(menu)
		)
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_chosen_fman_action_runs_once(self):
		self.behavior = 'select_first'
		self._open_menu(self.view, 1)
		self.assertEqual([('cut', [LOCATION + '/b'])], self.calls)
		self._wait_for_exit()
		self.assertEqual([], self.ordinary_menus)

	def test_hang_and_crash_leave_fman_usable(self):
		for behavior in ('hang_in_call', 'crash_in_call'):
			with self.subTest(behavior=behavior):
				self.behavior = behavior
				self.ordinary_menus.clear()
				self._open_menu(self.view, 1)
				self.assertEqual(1, len(self.ordinary_menus))
				self._wait_for_exit()
		# The crash switched the Windows menu off:
		self.behavior = 'select_first'
		self._open_menu(self.view, 1)
		self.assertEqual(2, len(self.ordinary_menus))
		self.assertEqual([], self.calls)
		self.wait_until(lambda: len(self.reports) == 2)

	def test_failed_action_is_reported_long_after_its_menu(self):
		self.behavior = 'fail_in_action'
		self._open_menu(self.view, 1)
		self.assertEqual([], self.ordinary_menus)
		self.wait_until(lambda: self.reports)
		(message, _), = self.reports
		self.assertIn('may not have finished', message)


class ReportTest(ViewCase):
	def test_waits_until_no_menu_or_dialog_is_open(self):
		timer = self.presenter._report_timer
		self.assertFalse(timer.isActive())
		self.supervisor.failed.emit()
		self.assertTrue(timer.isActive())
		report = self.supervisor.report_failures
		menu = QMenu(self.window)
		menu.addAction('a')
		menu.popup(self.window.pos())
		timer.timeout.emit()
		self.assertIs(menu, QApplication.activePopupWidget())
		menu.close()
		self.window.dialog = object()
		timer.timeout.emit()
		self.window.dialog = None
		self.supervisor.result = ActionSelected(1)
		self.supervisor.while_open = timer.timeout.emit
		self._open_menu(self.view, 1)
		report.assert_not_called()
		timer.timeout.emit()
		report.assert_called_once_with()
		self.assertFalse(timer.isActive())
