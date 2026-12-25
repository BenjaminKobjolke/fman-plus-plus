from fman import main
from fman.impl.system_context_menu import HELPER_ARG, helper
from unittest import TestCase
from unittest.mock import patch

import os


class DispatchTest(TestCase):
	def setUp(self):
		self._start(patch('atexit.register'))
		self._start(patch.object(
			main._skip_interpreter_teardown, 'exit_code', 1
		))
		self.exit = self._start(patch.object(main.sys, 'exit'))
		self.run_helper = self._start(
			patch.object(helper, 'run_helper', return_value=7)
		)
		self.get_context = self._start(patch(
			'fman.impl.application_context.get_application_context'
		))
		self.portable = self._start(patch(
			'fman.impl.portable.portable_data_directory', return_value=None
		))

	def test_helper_runs_instead_of_the_application(self):
		self._main(HELPER_ARG, 'channel')
		self.run_helper.assert_called_once_with(['channel'])
		self.exit.assert_called_once_with(7)
		self.assertEqual(7, main._skip_interpreter_teardown.exit_code)
		self.portable.assert_not_called()
		self.get_context.assert_not_called()

	def test_flag_after_a_path_starts_the_application(self):
		self._main('C:/folder', HELPER_ARG)
		self.run_helper.assert_not_called()
		self.get_context.assert_called_once_with()

	def _start(self, patcher):
		self.addCleanup(patcher.stop)
		return patcher.start()

	def _main(self, *args):
		with patch.object(main.sys, 'argv', ['fman', *args]):
			main.main()


class HelperArgumentsTest(TestCase):
	def test_starting_the_helper_by_hand_only_exits(self):
		token = {helper.TOKEN_VARIABLE: 'token'}
		for args, environment in (
			([], token), (['channel'], {}), (['a', 'b'], token)
		):
			with self.subTest(args=args), \
				patch.dict(os.environ, environment), \
				patch.object(helper, 'QLocalSocket') as socket:
				self.assertNotEqual(0, helper.run_helper(args))
				socket.assert_not_called()
				self.assertNotIn(helper.TOKEN_VARIABLE, os.environ)
