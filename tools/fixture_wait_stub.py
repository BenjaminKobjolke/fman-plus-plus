"""Test mixin that skips the fman UI driver's wait for startup fixture folders.

Launch tests mock fman's process and state, so no pane ever reports the fixture
folders and the real wait would time out.
"""

from unittest.mock import patch


class SkipFixtureWait:
	def setUp(self):
		super().setUp()
		waiter = patch('fman_ui.wait_for_fixtures', side_effect=_skip_wait)
		waiter.start()
		self.addCleanup(waiter.stop)


def _skip_wait(_session, state, prompts, *_args):
	# Same result as the real function when no fixture folders are requested.
	state['startup_prompts'] = prompts
	return state
