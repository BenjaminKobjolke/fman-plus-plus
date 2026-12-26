"""Optional plugins and fixtures installed into a UI automation session."""

from argparse import Namespace
from pathlib import Path

from binding_conflict_fixture import (
	prepare_fixture as prepare_binding_conflict_fixture,
)
from command_error_fixture import stage_fixture
from document_fixtures import install_document_fixtures
from fixtures import (
	install_drop_plugin, install_favorites_plugin, install_platform_test_plugin,
)
from network_share import make_network_share
from shortcut_fixtures import make_shortcut_fixtures
from sync_fixture import stage_sync_fixture


def install_launch_extras(
	args: Namespace, session: dict, session_root: Path, now: float,
	repository_root: Path,
) -> None:
	"""Install the optional plugins and fixtures the launch arguments request."""
	profile = Path(session['profile'])
	if getattr(args, 'drop_plugin', False):
		install_drop_plugin(profile, repository_root)
		session['drop_plugin'] = True
	if getattr(args, 'platform_test_plugin', False):
		install_platform_test_plugin(profile, repository_root)
		session['platform_test_plugin'] = True
	if getattr(args, 'favorites_plugin', False):
		favorites_plugin_dir = install_favorites_plugin(
			profile, repository_root)
		session['favorites_plugin_dir'] = str(favorites_plugin_dir)
	if getattr(args, 'binding_conflict_plugin', False):
		fixture = prepare_binding_conflict_fixture(
			profile, repository_root)
		session['binding_conflict_fixture'] = fixture.metadata()
	if getattr(args, 'command_error_fixture', False):
		stage_fixture(session, profile, repository_root)
	if getattr(args, 'sync_fixture', False):
		stage_sync_fixture(session, repository_root)
	if getattr(args, 'network_share', False):
		fixture = make_network_share(session_root, now)
		session['network_share'] = fixture.url
		session['network_share_unc'] = fixture.unc
	if getattr(args, 'shortcuts', False):
		session['shortcuts'] = make_shortcut_fixtures(
			Path(session['left'])).to_dict()
	if getattr(args, 'document_fixtures', False):
		manifest = install_document_fixtures(
			session_root, getattr(args, 'document_pdfs', 0))
		session['document_fixtures'] = manifest.to_launch_dict()
