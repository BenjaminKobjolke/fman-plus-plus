"""Opt-in command that installs the session-owned shortcut fixture."""

import json
import os
from pathlib import Path

from fman import ApplicationCommand, DATA_DIRECTORY
from core.plugin_installation import install_zip, load_installed_plugin


PROFILE_MARKER = 'FMAN_UI_BINDING_CONFLICT_PROFILE'
SUPPORT_FOLDER = 'Binding Conflict Test Support'
CANDIDATE_NAME = 'Space Conflict Fixture'
ARCHIVE_NAME = 'space-conflict-fixture.zip'
AUTOMATION_SETTINGS = Path('Local') / 'Settings.json'


def _owned_support_directory(profile: Path) -> Path:
	marker = os.environ.get(PROFILE_MARKER)
	if not marker or Path(marker).resolve() != profile.resolve():
		raise RuntimeError('Shortcut conflict fixture is not enabled for this profile.')
	support = profile / 'Plugins' / 'User' / SUPPORT_FOLDER
	resolved_support = support.resolve(strict=True)
	if (resolved_support.parent != (profile / 'Plugins' / 'User').resolve()
			or not resolved_support.is_relative_to(profile)):
		raise RuntimeError('Shortcut conflict support files are outside this profile.')
	return resolved_support


class UiInstallBindingConflictFixture(ApplicationCommand):
	def __call__(self):
		profile = Path(DATA_DIRECTORY).resolve()
		support = _owned_support_directory(profile)
		settings = profile / AUTOMATION_SETTINGS
		if not settings.is_file():
			raise RuntimeError('Automation settings are missing from this profile.')
		try:
			automation = json.loads(settings.read_text(encoding='utf-8'))[
				'scripting_api']['automation']
		except (KeyError, TypeError, ValueError) as error:
			raise RuntimeError(
				'Automation must be enabled for this profile.') from error
		if automation is not True:
			raise RuntimeError('Automation must be enabled for this profile.')
		plugin_directory = (profile / 'Plugins' / 'Third-party' / CANDIDATE_NAME)
		if plugin_directory.exists():
			raise RuntimeError('Shortcut conflict candidate already exists.')
		archive = support / 'binding_conflict_test_support' / ARCHIVE_NAME
		if not archive.is_file() or archive.is_symlink() or \
				not archive.resolve().is_relative_to(support):
			raise RuntimeError('Shortcut conflict archive is missing.')
		installed = install_zip(CANDIDATE_NAME, archive.read_bytes())
		if not load_installed_plugin(installed, self.window):
			if Path(installed).exists():
				raise RuntimeError(
					'Cancelled install left the candidate directory behind.')
			return
		if not Path(installed).is_dir():
			raise RuntimeError('Installed shortcut conflict candidate disappeared.')
