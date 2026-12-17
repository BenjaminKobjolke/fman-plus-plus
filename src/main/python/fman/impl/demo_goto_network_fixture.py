"""Provide isolated synthetic SMB results to the real Go To and file systems."""

from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
from typing import Any

from fman.impl.demo_goto_network_steps import DEMO_ID


ONLINE_SERVER = 'fman-demo-online'
OFFLINE_SERVER = 'fman-demo-offline'
VISITED_PATHS = (
	r'\\fman-demo-online\Projects',
	r'\\fman-demo-offline\Archive',
)


class NetworkDemoFixture:
	"""Own temporary share contents, patched I/O boundaries and profile state."""

	def __init__(self, profile: Path) -> None:
		self.profile = profile
		self.visited_paths = {path: 1 for path in VISITED_PATHS}
		self.patches: list[Any] = []
		self._stack = ExitStack()
		self._scratch = tempfile.TemporaryDirectory(prefix='fman-goto-network-')
		self._visited_file = profile / 'Plugins/User/Settings/Visited Paths.json'
		self._old_visited = None
		self._had_visited = False
		self._closed = False

	def start(self) -> 'NetworkDemoFixture':
		try:
			self._patch_network()
			self._patch_local_share_io()
			self._had_visited = self._visited_file.exists()
			if self._had_visited:
				self._old_visited = self._visited_file.read_bytes()
			_seed_profile(self.profile, self.visited_paths)
			return self
		except Exception:
			self.close()
			raise

	def close(self) -> None:
		if self._closed:
			return
		self._closed = True
		self._stack.close()
		if self._had_visited:
			self._visited_file.parent.mkdir(parents=True, exist_ok=True)
			self._visited_file.write_bytes(self._old_visited)
		elif self._visited_file.exists():
			self._visited_file.unlink()
		self._scratch.cleanup()
		self.patches.clear()

	def _patch_network(self) -> None:
		from core.fs.local.windows.network import NetworkFileSystem
		from core import network_suggestions
		from core.fs.local.windows.shares import ShareConnection

		def exists(_fs, path):
			return not path or path.casefold() == ONLINE_SERVER.casefold()

		def iterdir(_fs, path):
			if not path:
				yield ONLINE_SERVER
				yield OFFLINE_SERVER
			elif path.casefold() == ONLINE_SERVER.casefold():
				yield 'Projects'
				yield 'Public'
			else:
				raise FileNotFoundError(path)

		self._set_patch(NetworkFileSystem, 'exists', exists)
		self._set_patch(NetworkFileSystem, 'iterdir', iterdir)
		self._stack.enter_context(self._replace(
			network_suggestions, 'list_connections',
			lambda: [ShareConnection('', path) for path in VISITED_PATHS]))
		old_lookups = network_suggestions._LOOKUPS
		self._stack.callback(
			setattr, network_suggestions, '_LOOKUPS', old_lookups)
		network_suggestions._LOOKUPS = network_suggestions.NetworkLookups(
			list_servers=lambda: [ONLINE_SERVER, OFFLINE_SERVER],
			list_shares=lambda server: (
				['Projects', 'Public'] if server.casefold() == ONLINE_SERVER.casefold()
				else []
			),
			start_thread=lambda callback: callback(),
		)

	def _patch_local_share_io(self) -> None:
		from core.fs.local import LocalFileSystem

		root = Path(self._scratch.name)
		projects = root / 'Projects'
		projects.mkdir()
		(projects / 'Brief.txt').write_text('Synthetic project brief', encoding='utf-8')
		(projects / 'Roadmap.txt').write_text('Synthetic roadmap', encoding='utf-8')
		public = root / 'Public'
		public.mkdir()
		(public / 'Readme.txt').write_text('Synthetic public share', encoding='utf-8')
		original = LocalFileSystem._url_to_os_path
		original_exists = LocalFileSystem.exists

		def exists(fs, path):
			unc = path.replace('/', '\\').casefold().rstrip('\\')
			if unc in (
				('\\\\' + ONLINE_SERVER).casefold(),
				('\\\\' + OFFLINE_SERVER).casefold(),
			):
				return False
			return original_exists(fs, path)

		def to_os_path(_fs, path):
			unc = path.replace('/', '\\').casefold()
			for server, share_root in (
				(ONLINE_SERVER, root), (OFFLINE_SERVER, root / 'offline'),
			):
				prefix = ('\\\\' + server + '\\').casefold()
				if unc.startswith(prefix):
					remainder = path.replace('/', '\\').split('\\')[3:]
					return str(share_root.joinpath(*remainder))
			return original(_fs, path)

		self._set_patch(LocalFileSystem, '_url_to_os_path', to_os_path)
		self._set_patch(LocalFileSystem, 'exists', exists)

	def _set_patch(self, target: Any, name: str, replacement: Any) -> None:
		self._stack.enter_context(self._replace(target, name, replacement))
		self.patches.append((target, name))

	@staticmethod
	def _replace(target: Any, name: str, replacement: Any):
		from unittest.mock import patch

		return patch.object(target, name, replacement)


def activate_network_demo_fixture(
		demo_id: int, profile: str | Path
) -> NetworkDemoFixture:
	"""Activate only for the focused demo in a throwaway recorder profile."""
	if demo_id != DEMO_ID:
		raise RuntimeError('Network fixture requested by the wrong demo.')
	profile = Path(profile).expanduser().resolve()
	temp_root = Path(tempfile.gettempdir()).resolve()
	try:
		profile.relative_to(temp_root)
	except ValueError:
		raise RuntimeError('Network fixture profile is outside the temp directory.')
	if profile == temp_root or not profile.name.startswith('fman-demo-profile'):
		raise RuntimeError('Network fixture requires a disposable FMAN demo profile.')
	from fman import DATA_DIRECTORY
	if profile == Path(DATA_DIRECTORY).expanduser().resolve():
		raise RuntimeError('Network fixture refuses the normal FMAN profile.')
	return NetworkDemoFixture(profile).start()


def _seed_profile(profile: Path, visited_paths: dict[str, int]) -> None:
	path = profile / 'Plugins/User/Settings/Visited Paths.json'
	path.parent.mkdir(parents=True, exist_ok=True)
	path.write_text(json.dumps(visited_paths, indent=2), encoding='utf-8')
