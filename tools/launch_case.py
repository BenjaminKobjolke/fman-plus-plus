"""Launch a mocked driver session for the fman UI launch tests."""

import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
from launch_cleanup import StaleSweepResult
from fixture_wait_stub import SkipFixtureWait


class LaunchCase(SkipFixtureWait, TestCase):
	def _launch(self, temp, *, large=0, large_text=False, deep=0, archive=0,
			archive_large_file=False,
			core_settings=None, left=None, right=None,
			previous_version=None, first_start=False, demo=None,
		network_share=False, platform_test_plugin=False, shortcuts=False,
		favorites_plugin=False):
		patches = (
			patch.dict(os.environ, {'TEMP': temp}),
			patch.object(fman_ui, '_reserve_port', return_value=45678),
			patch.object(fman_ui, '_root', return_value=Path(temp) / 'fman-ui'),
			patch.object(fman_ui, '_wait_for_state', return_value={'ok': True}),
			patch.object(fman_ui, 'process_start_time', return_value=10.5),
			patch.object(fman_ui, 'fman_process_identity',
				return_value=(456, 20)),
			patch.object(fman_ui, 'reap_stale', return_value=StaleSweepResult()),
			patch.object(fman_ui.subprocess, 'Popen'),
			patch.object(fman_ui.subprocess, 'run'),
			patch.object(fman_ui, '_api', return_value={
				'width': 1280, 'height': 800,
				'available_width': 1920, 'available_height': 1080,
			}),
			patch.object(fman_ui, 'read_startup_prompts', return_value={
				'demo_mode': False, 'update_check_scheduled': True,
				'dialog': None,
			}),
		)
		with patches[0], patches[1], patches[2], patches[3], patches[4], \
			patches[5], patches[6], patches[7] as popen, patches[8], \
			patches[9] as api, patches[10]:
			popen.return_value.pid = 123
			session = fman_ui._launch(SimpleNamespace(
				left=left, right=right, large=large, large_text=large_text,
				deep=deep, archive=archive, archive_large_file=archive_large_file,
				core_settings=core_settings,
				previous_version=previous_version, first_start=first_start,
				demo=demo, network_share=network_share,
				platform_test_plugin=platform_test_plugin, shortcuts=shortcuts,
				favorites_plugin=favorites_plugin))
			self.popen_calls = popen.call_args_list
			self.api_calls = api.call_args_list
			return session
