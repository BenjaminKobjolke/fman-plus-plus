"""Shell selection and process lifecycle for an in-pane terminal."""
import os
import ntpath
import threading
from typing import Callable
from urllib.parse import unquote, urlsplit

import psutil
from fman import PLATFORM
from fman.url import as_url
from shutil import which

if PLATFORM == 'Windows':
	from core.pane_terminal.conpty import PseudoConsole
else:
	from core.pane_terminal.posix_pty import PseudoConsole
from core.settings import SETTINGS_FILE, get_setting
from core.terminals import AUTO, resolve


_PWSH_PROMPT_WRAPPER = (
	'$__fmanPrompt = $function:prompt; '
	'function global:prompt { '
	'$l = Get-Location -PSProvider FileSystem; '
	'if ($l) { [Environment]::CurrentDirectory = $l.ProviderPath }; '
	'& $__fmanPrompt '
	'}'
)


def pane_powershell(
	terminal: object, find: Callable[[str], str | None] = which,
) -> str | None:
	"""Return the PowerShell to run for the chosen terminal; None means cmd.exe."""
	args = terminal.get('args') if isinstance(terminal, dict) else None
	exe = ntpath.basename(args[0]).lower() if isinstance(args, list) and args else ''
	if exe == 'cmd.exe':
		return None
	return find('powershell.exe' if exe == 'powershell.exe' else 'pwsh.exe')


def shell_command(
	dir_path: str, powershell_path: str | None,
) -> tuple[list[str], str | None]:
	"""Return the preferred shell command and its initial working directory."""
	if powershell_path:
		return [powershell_path, '-NoExit', '-Command', _PWSH_PROMPT_WRAPPER], dir_path
	if dir_path.startswith(('\\\\', '//')):
		return ['cmd.exe', '/k', 'pushd', '"%s"' % dir_path], None
	return ['cmd.exe'], dir_path


def posix_shell_command(
	dir_path: str, environ: dict = os.environ,
) -> tuple[list[str], str]:
	"""
	The user's shell as a login shell, so its profile sets PATH even when
	fman was started from the Finder, which passes a minimal one.
	"""
	candidates = (environ.get('SHELL'), _account_shell())
	shell = next(
		(path for path in candidates if path and os.access(path, os.X_OK)),
		'/bin/sh'
	)
	return [shell, '-l'], dir_path


def _account_shell() -> str:
	import pwd  # Not available on Windows.
	try:
		return pwd.getpwuid(os.getuid()).pw_shell
	except KeyError:
		return ''


def follow_target(
	pane_path: str, cwd: str, exists: Callable[[str], bool] = os.path.exists,
) -> str | None:
	"""Return a pane URL when cwd is a different existing directory."""
	if not cwd or not exists(cwd):
		return None
	if PLATFORM == 'Windows':
		parsed = urlsplit(pane_path)
		if parsed.netloc and len(parsed.netloc) == 2 and parsed.netloc[1] == ':':
			pane_dir = parsed.netloc + unquote(parsed.path)
		elif parsed.netloc:
			pane_dir = '\\\\' + parsed.netloc + unquote(parsed.path).replace('/', '\\')
		else:
			pane_dir = unquote(parsed.path)
			if len(pane_dir) >= 3 and pane_dir[0] == '/' and pane_dir[2] == ':':
				pane_dir = pane_dir[1:]
		same = ntpath.normcase(ntpath.normpath(cwd)) == ntpath.normcase(
			ntpath.normpath(pane_dir))
	else:
		same = as_url(cwd) == pane_path
	return None if same else as_url(cwd)


class TerminalSession:
	"""Owns a pseudo-terminal shell, its output reader and process cleanup."""

	def __init__(
		self, dir_path: str, on_output: Callable[[bytes], None],
		on_exit: Callable[[], None],
	) -> None:
		if PLATFORM == 'Windows':
			terminal = resolve(get_setting(SETTINGS_FILE, 'terminal', AUTO))
			argv, cwd = shell_command(dir_path, pane_powershell(terminal))
		else:
			argv, cwd = posix_shell_command(dir_path)
		self._console = PseudoConsole(argv, cwd, 80, 24)
		self._on_output = on_output
		self._on_exit = on_exit
		self._last_cwd = ''
		self._terminating = False
		self._reader_finished = threading.Event()
		self._reader = threading.Thread(target=self._read_output, daemon=True)
		self._reader.start()
		self._process_monitor = threading.Thread(
			target=self._monitor_process, daemon=True
		)
		self._process_monitor.start()

	@property
	def pid(self) -> int:
		return self._console.pid

	@property
	def last_cwd(self) -> str:
		return self._last_cwd

	def cwd(self) -> str:
		try:
			return psutil.Process(self.pid).cwd()
		except psutil.Error:
			return ''

	def write(self, data: bytes) -> None:
		self._console.write(data)

	def resize(self, cols: int, rows: int) -> None:
		self._console.resize(cols, rows)

	def terminate(self) -> None:
		if self._terminating:
			return
		self._terminating = True
		threading.Thread(target=self._terminate, daemon=True).start()

	def _read_output(self) -> None:
		try:
			while True:
				chunk = self._console.read(4096)
				if not chunk:
					break
				self._on_output(chunk)
		finally:
			cwd = self.cwd()
			if cwd:
				self._last_cwd = cwd
			self._console.close()
			self._reader_finished.set()
			self._on_exit()

	def _monitor_process(self) -> None:
		while not self._reader_finished.wait(0.1):
			try:
				if self._console.wait(100):
					self._console.close()
					return
			except OSError:
				return

	def _terminate(self) -> None:
		try:
			try:
				process = psutil.Process(self.pid)
				for child in process.children(recursive=True):
					try:
						child.kill()
					except psutil.NoSuchProcess:
						pass
			except psutil.NoSuchProcess:
				pass
			try:
				self._console.terminate_process()
			except OSError:
				pass
		finally:
			self._console.close()
