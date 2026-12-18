"""Validate and copy an unpacked Windows or macOS fman build into a session."""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import shutil
import stat
import sys

from build_info import FrozenArtifactInfo, describe_build
from mac_bundle import (
	EXECUTABLE_IN_APP, app_root_of, read_app_version, reject_links_leaving,
)
from native_dialogs import read_file_version


FROZEN_EXECUTABLE_NAME = 'fman.exe'
SESSION_APP_DIRECTORY = 'app'
PORTABLE_DATA_DIRECTORY = 'Data'
HASH_CHUNK_SIZE = 1024 * 1024
LINKED_BUNDLE_MESSAGE = 'The fman bundle must not contain linked or reparse content.'
UNSUPPORTED_PLATFORM_MESSAGE = '--frozen-exe is supported on Windows and macOS only.'


def frozen_platform() -> str | None:
	"""'windows' or 'mac' where a frozen build can be launched, else None."""
	if os.name == 'nt':
		return 'windows'
	if sys.platform == 'darwin':
		return 'mac'
	return None


@dataclass(frozen=True)
class FrozenLaunchTarget:
	"""The selected source artifact and its session-owned executable copy."""

	source_executable: Path
	executable: Path
	version: str | None
	sha256: str

	@property
	def commit(self) -> None:
		"""Frozen artifacts are not assigned a checkout commit by the driver."""
		return None

	def to_dict(self) -> dict[str, object]:
		return {
			'source_executable': str(self.source_executable),
			'executable': str(self.executable),
			'version': self.version,
			'sha256': self.sha256,
			'commit': self.commit,
		}


def _is_reparse_point(path: Path) -> bool:
	try:
		attributes = path.lstat().st_file_attributes
	except AttributeError:
		return path.is_symlink()
	return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _reject_linked(path: Path, message: str) -> None:
	if path.is_symlink() or _is_reparse_point(path):
		raise ValueError(message)


def _validate_bundle(executable: Path) -> tuple[Path, Path]:
	if executable.name.lower() != FROZEN_EXECUTABLE_NAME:
		raise ValueError('--frozen-exe must name fman.exe.')
	if not executable.exists() and not executable.is_symlink():
		raise ValueError('--frozen-exe must be an existing regular file.')
	_reject_linked(
		executable, 'The fman.exe path must not be linked or reparse content.')
	if not executable.is_file():
		raise ValueError('--frozen-exe must be an existing regular file.')
	bundle_root = executable.parent
	_reject_linked(bundle_root, LINKED_BUNDLE_MESSAGE)
	if not bundle_root.is_dir():
		raise ValueError(
			'The fman.exe parent must be an unpacked app bundle directory.')
	for current, directories, files in os.walk(bundle_root, followlinks=False):
		for name in (*directories, *files):
			_reject_linked(Path(current) / name, LINKED_BUNDLE_MESSAGE)
	return executable.resolve(), bundle_root.resolve()


def _sha256(path: Path) -> str:
	digest = hashlib.sha256()
	with path.open('rb') as stream:
		while chunk := stream.read(HASH_CHUNK_SIZE):
			digest.update(chunk)
	return digest.hexdigest()


def prepare_frozen_launch(
	executable: str | Path, session_root: str | Path,
) -> FrozenLaunchTarget:
	"""Copy a validated build beneath the session, excluding portable Data."""
	platform = frozen_platform()
	if platform is None:
		raise ValueError(UNSUPPORTED_PLATFORM_MESSAGE)
	given = Path(executable).expanduser()
	session_root = Path(session_root).resolve()
	destination = session_root / SESSION_APP_DIRECTORY
	if platform == 'mac':
		return _prepare_mac_app(given, destination)
	source_executable, bundle_root = _validate_bundle(given)
	if destination.exists():
		raise ValueError('The session app directory already exists.')
	try:
		def ignore_portable_data(source: str, names: list[str]) -> set[str]:
			if Path(source).resolve() == bundle_root:
				return {name for name in names
					if name.casefold() == PORTABLE_DATA_DIRECTORY.casefold()}
			return set()

		shutil.copytree(bundle_root, destination, ignore=ignore_portable_data)
		copied_executable = destination / FROZEN_EXECUTABLE_NAME
		target = FrozenLaunchTarget(
			source_executable=source_executable,
			executable=copied_executable.resolve(),
			version=read_file_version(copied_executable),
			sha256=_sha256(copied_executable),
		)
	except Exception:
		shutil.rmtree(destination, ignore_errors=True)
		raise
	return target


def _prepare_mac_app(given: Path, destination: Path) -> FrozenLaunchTarget:
	app = app_root_of(given)
	reject_links_leaving(app)
	if destination.exists():
		raise ValueError('The session app directory already exists.')
	copied_app = destination / app.name
	try:
		# symlinks=True keeps the frameworks' internal links as links, so the
		# copy stays a valid, signable bundle.
		shutil.copytree(app, copied_app, symlinks=True)
		copied_executable = copied_app / EXECUTABLE_IN_APP
		return FrozenLaunchTarget(
			source_executable=(app / EXECUTABLE_IN_APP).resolve(),
			executable=copied_executable.resolve(),
			version=read_app_version(copied_app),
			sha256=_sha256(copied_executable),
		)
	except Exception:
		shutil.rmtree(destination, ignore_errors=True)
		raise


def launch_kind_fields(
	frozen_exe: str | Path | None, session_root: Path,
	repository_root: Path, driver_python: str,
) -> dict[str, object]:
	"""Return the session fields for a checkout launch or a copied frozen build."""
	if frozen_exe is None:
		return {'launch_kind': 'checkout'}
	target = prepare_frozen_launch(frozen_exe, session_root)
	artifact = FrozenArtifactInfo(
		source_executable=str(target.source_executable),
		executable=str(target.executable),
		version=target.version,
		sha256=target.sha256,
	)
	return {
		'launch_kind': 'frozen',
		'frozen_executable': str(target.executable),
		'frozen_artifact': target.to_dict(),
		'build': describe_build(
			repository_root, driver_python, frozen_artifact=artifact).to_dict(),
	}


def launch_command(
	session: dict, environment: dict[str, str],
	repository_root: Path, driver_python: str,
) -> tuple[list[str], Path]:
	"""Return the fman command and working directory for the session's launch kind."""
	if session.get('launch_kind') == 'frozen':
		executable = Path(session['frozen_executable'])
		return [str(executable)], executable.parent
	main = Path(environment['PYTHONPATH']) / 'fman' / 'main.py'
	return [driver_python, str(main)], repository_root
