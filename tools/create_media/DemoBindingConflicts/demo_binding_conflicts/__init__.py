"""Demo 56 only: install a local sample through Core's real review flow."""

import os
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from fman import ApplicationCommand, DATA_DIRECTORY


DEMO_ID = 56
SAMPLE_PLUGIN_NAME = 'binding_conflict_sample'
SAMPLE_DIRECTORY = Path('tools') / 'create_media' / 'BindingConflictSample' \
	/ SAMPLE_PLUGIN_NAME


def require_isolated_demo_profile() -> Path:
	"""Reject every context except demo 56's disposable launcher profile."""
	if os.environ.get('FMAN_DEMO_ID') != str(DEMO_ID):
		raise RuntimeError('This command is only available in demo 56.')
	launcher_profile = os.environ.get('FMAN_DEMO_PROFILE')
	if not launcher_profile:
		raise RuntimeError('Demo 56 launcher profile is missing.')
	expected = Path(launcher_profile).resolve()
	actual = Path(DATA_DIRECTORY).resolve()
	if actual != expected or expected.name.casefold() != 'fman-demo-profile':
		raise RuntimeError('Demo 56 requires its isolated temporary profile.')
	repo_root = os.environ.get('FMAN_DEMO_REPO_ROOT')
	if not repo_root:
		raise RuntimeError('Demo 56 checkout path is missing.')
	return Path(repo_root).resolve()


def build_sample_plugin_archive() -> bytes:
	"""Read the committed fixture and package its contents in memory."""
	repo_root = require_isolated_demo_profile()
	sample_directory = repo_root / SAMPLE_DIRECTORY
	files = (
		(sample_directory / '__init__.py', '__init__.py'),
		(sample_directory.parent / 'Key Bindings.json', 'Key Bindings.json'),
	)
	buffer = BytesIO()
	with ZipFile(buffer, 'w', ZIP_DEFLATED) as archive:
		for path, archive_name in files:
			if not path.is_file():
				raise RuntimeError('Demo 56 sample plugin file is missing.')
			archive.writestr(archive_name, path.read_bytes())
	return buffer.getvalue()


class DemoInstallBindingConflictSample(ApplicationCommand):
	aliases = ('Install shortcut conflict sample',)

	def __call__(self) -> bool:
		from core.plugin_installation import (
			_THIRDPARTY_PLUGINS_DIR, install_zip, load_installed_plugin,
			remove_plugin_dir,
		)

		require_isolated_demo_profile()
		plugin_dir = os.path.join(_THIRDPARTY_PLUGINS_DIR, SAMPLE_PLUGIN_NAME)
		# Checked before the try, so the cleanup only removes what this run made.
		if os.path.exists(plugin_dir):
			raise RuntimeError('Demo 56 sample plugin already exists.')
		try:
			install_zip(SAMPLE_PLUGIN_NAME, build_sample_plugin_archive())
			if load_installed_plugin(plugin_dir, self.window):
				raise RuntimeError(
					'Demo 56 expected the shortcut review to be cancelled.'
				)
			return False
		finally:
			if os.path.exists(plugin_dir):
				remove_plugin_dir(plugin_dir)
