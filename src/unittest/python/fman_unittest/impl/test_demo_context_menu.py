"""Exercise the demo player's named steps with real Qt popup menus."""

from unittest import TestCase
from unittest.mock import Mock, patch

from automated_screenshot_connector import DemoClient, DemoScript
from PyQt5.QtCore import QPoint
from PyQt5.QtWidgets import QApplication, QMenu, QWidget

from fman.impl.demo import ChooseContextMenuAction, DemoPlayer
from fman.impl.scripting.automation import AutomationActions


class DemoContextMenuTest(TestCase):
	"""Open and select menu items through the demo dispatch table."""

	@classmethod
	def setUpClass(cls) -> None:
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self) -> None:
		window = QWidget()
		self.addCleanup(window.close)
		self.root = QMenu(window)
		self.addCleanup(self.root.close)
		self.submenu = self.root.addMenu('&Colour')
		self.addCleanup(self.submenu.close)
		self.player = DemoPlayer(
			window, Mock(spec=DemoClient), DemoScript(id=72, name='test', steps=()),
			1, Mock(spec=AutomationActions), plugin_support=None,
		)

	def test_open_keeps_root_visible_and_leaf_closes_owned_chain(self) -> None:
		other = QMenu()
		self.addCleanup(other.close)
		other.addAction('Unrelated')
		other.popup(QPoint(450, 120))
		states = []
		self.submenu.addAction(
			'&Blue', lambda: states.append(
				(self.root.isVisible(), self.submenu.isVisible(), other.isVisible())
			)
		)
		self._popup_root()
		self.assertTrue(self._open_submenu('Colour'))
		self.assertTrue(self.root.isVisible())
		self.assertTrue(self.submenu.isVisible())
		self.assertIs(self.submenu, QApplication.activePopupWidget())

		self.assertTrue(self.player._run_custom_step(ChooseContextMenuAction('Blue')))
		self.assertEqual([(False, False, True)], states)

	def test_flat_action_closes_root_before_callback(self) -> None:
		visible = []
		self.root.addAction('Set &colour...', lambda: visible.append(
			self.root.isVisible()
		))
		self._popup_root()
		step = ChooseContextMenuAction('Set colour...')
		self.assertTrue(self.player._run_custom_step(step))
		self.assertEqual([False], visible)

	def test_missing_duplicate_leaf_and_disabled_submenu_fail(self) -> None:
		self.root.addAction('&Copy')
		self.root.addMenu('&Duplicate')
		self.root.addMenu('D&uplicate')
		self.root.addMenu('Disabled').setEnabled(False)
		self._popup_root()
		for caption, message in (
			('Missing', 'found 0'),
			('Duplicate', 'found 2'),
			('Copy', 'no submenu'),
			('Disabled', 'disabled'),
		):
			with self.subTest(caption=caption), patch.object(
				self.player, '_fail'
			) as fail, self.assertLogs('fman.impl.demo', 'ERROR') as logs:
				self.assertFalse(self._open_submenu(caption))
			fail.assert_called_once_with()
			self.assertIn(message, logs.output[0])

	def _popup_root(self) -> None:
		self.root.popup(QPoint(20, 20))
		self.app.processEvents()

	def _open_submenu(self, caption: str) -> bool:
		from fman.impl.demo_context_menu import OpenContextMenuSubmenu

		advanced = self.player._run_custom_step(OpenContextMenuSubmenu(caption))
		self.app.processEvents()
		return advanced
