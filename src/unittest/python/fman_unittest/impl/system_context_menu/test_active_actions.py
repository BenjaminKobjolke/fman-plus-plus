from fman import NO, YES
from fman.impl.system_context_menu.active_actions import ActiveActions
from fman.impl.system_context_menu.recovery import HelperSupervisor
from unittest import TestCase
from unittest.mock import MagicMock


class ActiveActionsTest(TestCase):
	def setUp(self):
		self.supervisor = MagicMock(spec=HelperSupervisor)
		self.supervisor.active_action_count = 1
		self.show_alert = MagicMock(return_value=NO)
		self.actions = ActiveActions(self.supervisor, self.show_alert)

	def test_stop_explains_that_nothing_is_undone(self):
		self.show_alert.return_value = YES
		self.actions.offer_to_stop()
		self.assertIn('not undo', self._text())
		self.supervisor.stop_actions.assert_called_once_with()

	def test_stop_can_be_declined(self):
		self.actions.offer_to_stop()
		self.supervisor.stop_actions.assert_not_called()

	def test_nothing_to_stop(self):
		self.supervisor.active_action_count = 0
		self.show_alert.return_value = YES
		self.actions.offer_to_stop()
		self.assertIn('No Windows action', self._text())
		self.supervisor.stop_actions.assert_not_called()

	def test_quit_asks_only_while_an_action_runs(self):
		self.supervisor.active_action_count = 0
		self.assertTrue(self.actions.confirm_quit())
		self.show_alert.assert_not_called()

	def test_quit_can_be_declined(self):
		self.assertFalse(self.actions.confirm_quit())
		self.supervisor.close.assert_not_called()

	def test_quit_stops_the_action(self):
		self.show_alert.return_value = YES
		self.assertTrue(self.actions.confirm_quit())
		self.assertIn('not undo', self._text())
		self.supervisor.close.assert_called_once_with()

	def test_staying_is_the_default(self):
		for ask in (self.actions.offer_to_stop, self.actions.confirm_quit):
			with self.subTest(ask=ask):
				ask()
				self.assertEqual(
					NO, self.show_alert.call_args.kwargs['default_button']
				)

	def test_counts_several_actions(self):
		self.supervisor.active_action_count = 3
		self.actions.confirm_quit()
		self.assertIn('3 Windows actions are', self._text())

	def _text(self):
		return self.show_alert.call_args.args[0]
