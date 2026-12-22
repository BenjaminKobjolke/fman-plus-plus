"""Disposable files and owned helper processes for locked-delete recordings."""

import os
from pathlib import Path
import subprocess
import tempfile
import time


READY_TIMEOUT_S = 10
HELPER_LIFETIME_S = 180


def _powershell_executable():
	if os.name == 'nt':
		return str(Path(os.environ['SystemRoot']) / 'System32' / 'WindowsPowerShell'
			/ 'v1.0' / 'powershell.exe')
	return 'powershell.exe'


class LockedDeleteFixture:
	"""Own a unique scratch directory and the processes locking its files."""

	def __init__(self, helper_path, process_factory=subprocess.Popen):
		self._helper_path = Path(helper_path).resolve()
		self._process_factory = process_factory
		self.directory = Path(tempfile.mkdtemp(prefix='fman-locked-delete-')).resolve()
		self.files = []
		self._children = []

	def start(self, count):
		self.begin(count)
		try:
			self._wait_until_ready()
		except Exception:
			self.close()
			raise
		return tuple(self.files)

	def begin(self, count):
		if count not in (1, 2):
			raise ValueError('A locked-delete demo owns one or two files.')
		try:
			for index in range(count):
				path = self.directory / ('locked file %d.txt' % (index + 1))
				ready = self.directory / ('ready-%d.txt' % (index + 1))
				path.write_text(
					'Disposable locked-delete demo file.\n', encoding='utf-8')
				child = self._process_factory([
					_powershell_executable(), '-NoProfile', '-File',
					str(self._helper_path),
					'-Path', str(path), '-ReadyFile', str(ready),
					'-LifetimeSeconds', str(HELPER_LIFETIME_S),
				], shell=False,
					creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
				self.files.append(path)
				self._children.append((child, ready))
			return tuple(self.files)
		except Exception:
			self.close()
			raise

	def is_ready(self):
		if any(child.poll() is not None for child, _ in self._children):
			raise RuntimeError('A locked-delete helper exited before readiness.')
		return all(
			ready.is_file()
			and ready.read_text(encoding='utf-8').strip() == str(child.pid)
			for child, ready in self._children
		)

	def _wait_until_ready(self):
		deadline = time.monotonic() + READY_TIMEOUT_S
		while time.monotonic() < deadline:
			if self.is_ready():
				return
			time.sleep(0.05)
		raise TimeoutError('Locked-delete helpers did not become ready in time.')

	def owned_pids(self):
		return frozenset(
			child.pid for child, _ in self._children if child.poll() is None)

	def require_owned_lockers(self, observed_pids):
		observed = frozenset(observed_pids)
		if observed != self.owned_pids():
			raise RuntimeError(
				'Unexpected lock owners: expected %r, found %r.' %
				(sorted(self.owned_pids()), sorted(observed))
			)

	def close(self):
		"""Release everything still owned; call again to retry what failed."""
		failures = []
		running = []
		for child, ready in self._children:
			try:
				self._end_child(child)
			except subprocess.TimeoutExpired:
				failures.append('helper %s did not exit' % child.pid)
				running.append((child, ready))
			except OSError as error:
				failures.append('helper %s: %s' % (child.pid, error))
				running.append((child, ready))
		self._children = running
		try:
			resolved = self.directory.resolve(strict=True)
			if resolved.parent != Path(tempfile.gettempdir()).resolve():
				raise RuntimeError(
					'Refusing to remove an unexpected fixture directory.')
			for path in resolved.iterdir():
				if path.is_file() or path.is_symlink():
					path.unlink(missing_ok=True)
				else:
					raise RuntimeError(
						'Refusing to remove unexpected fixture contents.')
			resolved.rmdir()
		except FileNotFoundError:
			pass
		except Exception as error:
			failures.append(str(error))
		if failures:
			raise RuntimeError('; '.join(failures))

	@staticmethod
	def _end_child(child):
		if child.poll() is not None:
			return
		child.terminate()
		try:
			child.wait(timeout=3)
		except subprocess.TimeoutExpired:
			child.kill()
			child.wait(timeout=3)
