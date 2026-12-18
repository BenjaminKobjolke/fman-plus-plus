"""Seed the existing isolated recording profile with plugin-update fixtures."""

import json
import os
from pathlib import Path
import socket
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'fman_ui'))
from plugin_update_fixtures import seed_plugin_update_fixtures

DEMO_ID = '57'
PROFILE_NAME = 'fman-demo-profile'
STARTUP_SETTING = 'check_plugin_updates_on_startup'


def seed(profile: Path) -> None:
	expected = Path(tempfile.gettempdir()) / PROFILE_NAME
	# The temp folder itself may be a link (macOS: /var -> /private/var), so
	# resolve only it: a profile that is itself a link must still be refused.
	resolved = Path(tempfile.gettempdir()).resolve() / PROFILE_NAME
	supplied = profile.absolute()
	if (os.environ.get('FMAN_DEMO_ID') != DEMO_ID
			or supplied != expected.absolute()
			or supplied.resolve() != resolved
			or os.environ.get('FMAN_DATA_DIRECTORY') != str(supplied)):
		raise ValueError('Refusing to seed outside the isolated demo profile.')
	settings_path = supplied / 'Local' / 'Settings.json'
	if settings_path.is_symlink():
		raise ValueError('Refusing linked demo settings.')
	settings = {}
	if settings_path.exists():
		settings = json.loads(settings_path.read_text(encoding='utf-8-sig'))
	if not isinstance(settings, dict):
		raise ValueError('Demo local settings must be an object.')
	with socket.socket() as listener:
		listener.bind(('127.0.0.1', 0))
		port = listener.getsockname()[1]
	settings['single_instance'] = False
	settings['quicksearch_width'] = 1100
	settings['scripting_api'] = {
		'enabled': True, 'automation': True, 'port': port,
		'command_access': 'allowlist', 'allowed_commands': [],
		'allowed_hosts': [],
	}
	settings_path.parent.mkdir(parents=True, exist_ok=True)
	seed_plugin_update_fixtures(supplied)
	settings_path.write_text(json.dumps(settings, indent=2), encoding='utf-8')
	core_path = supplied / 'Plugins' / 'User' / 'Settings' / 'Core Settings.json'
	core_path.parent.mkdir(parents=True, exist_ok=True)
	core_path.write_text(
		json.dumps({STARTUP_SETTING: False}, indent=2), encoding='utf-8')


if __name__ == '__main__':
	if len(sys.argv) != 2:
		raise ValueError('Expected the isolated demo profile path.')
	seed(Path(sys.argv[1]))
