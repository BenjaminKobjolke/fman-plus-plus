"""Exercise signed-in sync with real Core commands in private fman processes."""

import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING
from unittest import main, skipUnless

sys.path.insert(0, str(Path(__file__).resolve().with_name('fman_ui')))
from fixtures import CORE_SETTINGS_PATH
from fman_ui_sync_test_session import (
	SYNC_DIALOG_SETTING, SYNC_NAMES, SyncFixtureSessionCase,
)
from sync_fixture_args import SYNC_FIXTURE_HOLD

if TYPE_CHECKING:
	from create_media.DemoAccount.demo_account.driver_sync_names import SyncScenario


_STARTUP_CONTROL = 'Sync fixture startup observation control'


@skipUnless(sys.platform == 'win32', 'Windows checkout driver integration')
class SyncFixtureIntegrationTest(SyncFixtureSessionCase):
	"""Verify quiet signed-in startup and the evidence recorded for it."""

	def test_startup_applies_both_changes_with_dialog_switch_on_and_off(self) -> None:
		with self._session() as session:
			state = self._startup(session)
			settings = self._profile(session).joinpath(*CORE_SETTINGS_PATH[:-1],
				'Core Settings (Windows).json')
			for dialog_enabled in (True, False):
				self._call(session, 'command', 'toggle_sync_result_dialog',
					'--settle', '0')
				for scenario in (SYNC_NAMES.SyncScenario.SETTINGS_CHANGED,
						SYNC_NAMES.SyncScenario.PLUGINS_CHANGED):
					with self.subTest(dialog_enabled=dialog_enabled, scenario=scenario):
						state = self._restart_with_change(session, state, scenario)
						self.assertIs(dialog_enabled,
							json.loads(settings.read_bytes())[SYNC_DIALOG_SETTING])

	def test_startup_observer_records_a_deliberate_message_and_dialog(self) -> None:
		with self._session() as session:
			old_start = self._startup(session)['start_id']
			# Use the first settings callback so the startup snapshot must see
			# both observations, even when the two startup workers overlap.
			# Let pre-show timers fire before the dialog's wait loop is ready.
			package = self._profile(session) / SYNC_NAMES.SYNC_PLUGIN_DIRECTORY
			plugin = package / '__init__.py'
			with plugin.open('a', encoding='utf-8') as file:
				file.write(
					'\nfrom fman import _get_app_ctxt, show_status_message\n'
					'from fman.impl.util.qt.thread import run_in_main_thread\n'
					'from fman.impl.widgets import MessageBox\n'
					'from PyQt5.QtCore import QEventLoop, Qt, QTimer\n'
					'\nclass StartupEvidenceControl:\n'
					'    def before_command(self, name):\n'
					'        if name == "SyncSettings":\n'
					'            self.show()\n'
					'    def after_command(self, name):\n'
					'        pass\n'
					'    @run_in_main_thread\n'
					'    def show(self):\n'
					'        window = _get_app_ctxt().main_window\n'
					f'        show_status_message({_STARTUP_CONTROL!r})\n'
					'        box = MessageBox(window)\n'
					f'        box.setText({_STARTUP_CONTROL!r})\n'
					'        box.setStandardButtons(MessageBox.Ok)\n'
					'        def wait_before_show(dialog):\n'
					'            if dialog is box:\n'
					'                loop = QEventLoop()\n'
					'                QTimer.singleShot(750, loop.quit)\n'
					'                loop.exec()\n'
					'        window.before_dialog.connect(wait_before_show)\n'
					'        box.shown.connect(box.accept, Qt.QueuedConnection)\n'
					'        try:\n'
					'            window.exec_dialog(box)\n'
					'        finally:\n'
					'            window.before_dialog.disconnect(wait_before_show)\n'
					'\n_get_app_ctxt().command_callback.add_listener(StartupEvidenceControl())\n'
				)
			self._restart(session)
			state = self._startup(session)
			self.assertNotEqual(old_start, state['start_id'])
			startup = state['startup']
			self.assertTrue(startup['history_complete'])
			self.assertIn(_STARTUP_CONTROL, startup['status_history'])
			self.assertGreater(startup['dialog_count'], 0)
			self.assertIn(_STARTUP_CONTROL, _dialog_texts(state))

	def _restart_with_change(
		self, session: str, prior: dict, scenario: 'SyncScenario',
	) -> dict:
		self._prepare(session, scenario)
		settings_changed = scenario == SYNC_NAMES.SyncScenario.SETTINGS_CHANGED
		if settings_changed:
			document = self._remote_keywords(session)
		else:
			self._assert_plugin_awaits_upload(session)
		self._call(session, SYNC_FIXTURE_HOLD, '--target', 'settings')
		self._restart(session)
		state = self._startup(session)
		self.assertNotEqual(prior['start_id'], state['start_id'])
		self.assertEqual(('idle', None, None),
			(state['hold'], state['hold_id'], state['preparation']))
		self.assertCountEqual(
			[(name, phase) for name in ('SyncSettings', 'SyncPlugins')
				for phase in ('start', 'end')],
			[(event['command'], event['phase']) for event in state['commands']])
		startup = state['startup']
		self.assertTrue(startup['history_complete'], startup)
		for message in startup['status_history']:
			self.assertNotRegex(message, r'^(Syncing |(Settings|Plugins) (sync:|are ))')
		self.assertEqual((0, []), (startup['dialog_count'], state['dialogs']))
		self.assertIsNone(self._call(session, 'dialog')['dialog'])
		if settings_changed:
			self.assertEqual(document['content'],
				json.loads(self._keywords_path(session).read_bytes()))
		else:
			self._assert_uploaded_plugin(session)
		return state


def _dialog_texts(state: dict) -> list[str]:
	return [dialog['text'] for dialog in state['dialogs']]


if __name__ == '__main__':
	main(verbosity=2)
