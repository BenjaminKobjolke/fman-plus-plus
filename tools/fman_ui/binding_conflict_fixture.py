"""Prepare an opt-in shortcut-conflict plugin in one UI driver profile."""

from dataclasses import dataclass
from pathlib import Path
from shutil import copytree
import zipfile


SUPPORT_PLUGIN_FOLDER = 'Binding Conflict Test Support'
SUPPORT_PACKAGE = 'binding_conflict_test_support'
CANDIDATE_FOLDER = 'Space Conflict Fixture'
ARCHIVE_NAME = 'space-conflict-fixture.zip'
INSTALL_COMMAND = 'ui_install_binding_conflict_fixture'
ACTION_COMMAND = 'ui_binding_conflict_action'
ACTION_STATUS = 'UI binding conflict fixture action ran.'
PROFILE_MARKER = 'FMAN_UI_BINDING_CONFLICT_PROFILE'


@dataclass(frozen=True)
class BindingConflictFixture:
	profile: Path
	support_directory: Path
	candidate_directory: Path
	archive_path: Path

	def metadata(self) -> dict[str, str]:
		from fman import PLATFORM

		binding_file = (self.profile / 'Plugins' / 'User' / 'Settings' /
			('Key Bindings (%s).json' % PLATFORM))
		return {
			'candidate_name': CANDIDATE_FOLDER,
			'candidate_directory': str(self.candidate_directory),
			'support_directory': str(self.support_directory),
			'archive_path': str(self.archive_path),
			'installation_command': INSTALL_COMMAND,
			'action_command': ACTION_COMMAND,
			'status_marker': ACTION_STATUS,
			'binding_file': str(binding_file),
		}


def prepare_fixture(profile: Path, repository_root: Path) -> BindingConflictFixture:
	profile = Path(profile).resolve()
	root = Path(repository_root).resolve()
	support_template = (root / 'tools' / 'fman_ui' /
		'binding_conflict_support_plugin' / SUPPORT_PLUGIN_FOLDER)
	candidate_template = (root / 'tools' / 'fman_ui' /
		'binding_conflict_test_plugin' / CANDIDATE_FOLDER)
	for label, template in (('support', support_template),
			('candidate', candidate_template)):
		if not template.is_dir():
			raise FileNotFoundError('Binding conflict %s template does not exist: %s'
				% (label, template))
	support_directory = profile / 'Plugins' / 'User' / SUPPORT_PLUGIN_FOLDER
	if support_directory.exists():
		raise FileExistsError('Binding conflict support fixture already exists.')
	support_directory.parent.mkdir(parents=True, exist_ok=True)
	copytree(support_template, support_directory)
	candidate_directory = profile / 'Plugins' / 'Third-party' / CANDIDATE_FOLDER
	archive_path = support_directory / SUPPORT_PACKAGE / ARCHIVE_NAME
	archive_path.parent.mkdir(parents=True, exist_ok=True)
	with zipfile.ZipFile(archive_path, 'w', zipfile.ZIP_DEFLATED) as archive:
		for path in sorted(candidate_template.rglob('*')):
			if path.is_file():
				archive.write(path, path.relative_to(candidate_template.parent))
	return BindingConflictFixture(
		profile, support_directory, candidate_directory, archive_path)
