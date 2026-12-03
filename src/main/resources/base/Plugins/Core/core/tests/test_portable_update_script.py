import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import TestCase, mock, skipUnless


def _communicate_with_process_tree_timeout(process, timeout):
	try:
		return process.communicate(timeout=timeout)
	except subprocess.TimeoutExpired as error:
		taskkill = Path(os.environ.get('SystemRoot', r'C:\Windows'))
		taskkill /= Path('System32') / 'taskkill.exe'
		subprocess.run(
			[str(taskkill), '/PID', str(process.pid), '/T', '/F'],
			capture_output=True,
			text=True,
			timeout=10,
		)
		stdout, stderr = process.communicate()
		raise subprocess.TimeoutExpired(
			error.cmd, error.timeout, output=stdout, stderr=stderr
		) from error


class ProcessTreeTimeoutTest(TestCase):
	def test_terminates_process_tree_before_collecting_output(self):
		process = mock.Mock(spec=subprocess.Popen)
		process.pid = 123
		events = []

		def communicate(timeout=None):
			if timeout is not None:
				raise subprocess.TimeoutExpired(['powershell'], timeout)
			events.append('collect output')
			return 'stdout', 'stderr'

		process.communicate.side_effect = communicate

		def terminate_process_tree(*args, **kwargs):
			events.append('terminate process tree')

		with mock.patch('subprocess.run', side_effect=terminate_process_tree) as run:
			with self.assertRaises(subprocess.TimeoutExpired) as raised:
				_communicate_with_process_tree_timeout(process, 90)

		self.assertEqual(['terminate process tree', 'collect output'], events)
		self.assertEqual('stdout', raised.exception.output)
		self.assertEqual('stderr', raised.exception.stderr)
		self.assertEqual(
			['/PID', '123', '/T', '/F'], run.call_args.args[0][1:]
		)


@skipUnless(os.name == 'nt', 'The portable swap helper uses Windows tools')
class PortableUpdateScriptTest(TestCase):
	def test_replaces_version_files_and_preserves_user_data(self):
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			source = root / 'update' / 'fman++'
			target = root / 'portable'
			(source / 'Plugins' / 'Core').mkdir(parents=True)
			(target / 'Plugins' / 'Core').mkdir(parents=True)
			(target / 'Data').mkdir()
			(source / 'Plugins' / 'Core' / 'new.txt').write_text(
					'new', encoding='utf-8'
			)
			(target / 'Plugins' / 'Core' / 'stale.txt').write_text(
					'stale', encoding='utf-8'
			)
			(source / 'fman.exe').write_text('new exe', encoding='utf-8')
			(source / 'portable.txt').write_text('new marker', encoding='utf-8')
			(target / 'portable.txt').write_text('user marker', encoding='utf-8')
			(target / 'notes.txt').write_text('user file', encoding='utf-8')
			(target / 'Data' / 'settings.json').write_text('settings', encoding='utf-8')
			helper = Path(__file__).parents[2] / 'bin' / 'windows'
			helper /= 'portable_update.ps1'
			powershell = shutil.which('powershell.exe') or shutil.which('powershell')
			if powershell is None:
				windows_powershell = (
					Path(os.environ.get('SystemRoot', r'C:\Windows')) /
					'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
				)
				if windows_powershell.is_file():
					powershell = str(windows_powershell)
				else:
					powershell = shutil.which('pwsh.exe') or shutil.which('pwsh')
			if powershell is None:
				self.skipTest('PowerShell is not installed')
			command = [
				powershell, '-NoProfile', '-ExecutionPolicy', 'Bypass',
				'-File', str(helper),
				'-ProcessId', str(2**31 - 1),
				'-NoErrorDialog',
				'-Source', str(source),
				'-Target', str(target),
			]
			env = os.environ.copy()
			system32 = str(Path(env.get('SystemRoot', r'C:\Windows')) / 'System32')
			env['PATH'] = os.pathsep.join(
				path for path in env.get('PATH', '').split(os.pathsep)
				if Path(path).resolve() != Path(system32).resolve()
			)
			process = subprocess.Popen(
				command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
				env=env,
			)
			stdout, stderr = _communicate_with_process_tree_timeout(process, 90)
			result = subprocess.CompletedProcess(
				command, process.returncode, stdout, stderr
			)

			self.assertEqual(0, result.returncode, result.stdout + result.stderr)
			self.assertEqual(
					'new', (target / 'Plugins' / 'Core' / 'new.txt').read_text()
			)
			self.assertFalse((target / 'Plugins' / 'Core' / 'stale.txt').exists())
			self.assertEqual('new exe', (target / 'fman.exe').read_text())
			self.assertEqual('user marker', (target / 'portable.txt').read_text())
			self.assertEqual('user file', (target / 'notes.txt').read_text())
			self.assertEqual(
					'settings', (target / 'Data' / 'settings.json').read_text()
			)
			self.assertFalse(source.exists())
