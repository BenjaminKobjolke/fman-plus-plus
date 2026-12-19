"""Regression coverage for frozen Windows child environment preparation."""

import json
import os
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fman.impl.application_context import DevelopmentApplicationContext
from fman.impl.util.frozen_environment import prepare_frozen_environment


class FrozenEnvironmentStartupTest(TestCase):
	def _run_context(self, argv, *, forward=False, enabled=True, platform='Linux'):
		events = []
		class App:
			def exec_(self):
				events.append('exec')
				return 0
		class Instance:
			def try_forward(self, paths, single_pane):
				events.append(('forward', paths, single_pane))
				return forward
			def start_listening(self):
				events.append('listen')
		class Sessions:
			def show_main_window(self, window, hidden=False, single_pane=False):
				events.append(('show', hidden, single_pane))
		class Window:
			def show_status_message(self, *args, **kwargs):
				events.append('status')
		class Context(DevelopmentApplicationContext):
			@property
			def app(self):
				events.append('app')
				return App()
			@property
			def local_settings(self):
				return object()
			@property
			def single_instance_enabled(self):
				return enabled
			@property
			def single_instance(self):
				return Instance()
			@property
			def session_manager(self):
				return Sessions()
			@property
			def window(self):
				return Window()
			@property
			def global_hotkey(self):
				return None
			@property
			def hang_log(self):
				class Log:
					def start(self):
						events.append('hang-log')
				return Log()
			def init_logging(self):
				events.append('logging')
			def _start_metrics(self):
				events.append('metrics')
			def _load_plugins(self):
				events.append('plugins')
			def _start_scripting_api(self):
				events.append('scripting')
		context = object.__new__(Context)
		context._main_window = None
		with patch('fman.impl.application_context.sys.argv', argv), \
			patch('fman.impl.application_context.PLATFORM', platform), \
			patch('fman._write_theme_guide'):
			if platform == 'Windows':
				with patch('fman.impl.autostart.apply'), \
					patch('fman.impl.explorer_replacement.apply', return_value=None), \
					patch('fman.impl.explorer_replacement.fix_shell_arg', side_effect=lambda arg: arg), \
					patch('fman.impl.taskbar_grouping.apply'), \
					patch('fman.impl.util.frozen_environment.prepare_frozen_environment',
						side_effect=lambda bundle: events.append('prepare')):
					result = context.run()
			else:
				result = context.run()
		return result, events

	def test_new_instance_runs_startup_without_forwarding(self):
		result, events = self._run_context(['fman', '--new-instance'])
		self.assertEqual(0, result)
		self.assertNotIn('forward', [event[0] for event in events if isinstance(event, tuple)])
		self.assertLess(events.index('plugins'), events.index('scripting'))
		self.assertIn(('show', False, False), events)

	def test_normal_frozen_windows_startup_prepares_before_child_launches(self):
		with patch('fman.impl.application_context.sys.frozen', True, create=True), \
			patch('fman.impl.application_context.sys._MEIPASS', 'bundle', create=True):
			_, events = self._run_context(['fman'], platform='Windows')
		self.assertLess(events.index('app'), events.index('prepare'))
		self.assertLess(events.index('prepare'), events.index('plugins'))
		self.assertLess(events.index('prepare'), events.index('scripting'))
		self.assertIn(('show', False, False), events)

	def test_hidden_frozen_windows_startup_prepares_and_passes_hidden_flag(self):
		with patch('fman.impl.application_context.sys.frozen', True, create=True), \
			patch('fman.impl.application_context.sys._MEIPASS', 'bundle', create=True):
			_, events = self._run_context(['fman', '--tray'], platform='Windows')
		self.assertLess(events.index('prepare'), events.index('plugins'))
		self.assertIn(('show', True, False), events)

	def test_disabled_single_instance_skips_forwarding(self):
		_, events = self._run_context(['fman', 'folder'], enabled=False)
		self.assertFalse(any(isinstance(event, tuple) and event[0] == 'forward' for event in events))

	def test_successful_forwarding_returns_before_child_launch_points(self):
		result, events = self._run_context(['fman', 'folder'], forward=True)
		self.assertEqual(0, result)
		self.assertIn('forward', [event[0] for event in events if isinstance(event, tuple)])
		self.assertNotIn('plugins', events)
		self.assertNotIn('scripting', events)

	def test_preparation_follows_qt_initialization_before_startup(self):
		events = []

		class Context(DevelopmentApplicationContext):
			@property
			def app(self):
				events.append('app')
				return object()

		context = object.__new__(Context)
		with patch('fman.impl.application_context.PLATFORM', 'Windows'), \
			patch('fman.impl.application_context.sys.frozen', True, create=True), \
			patch('fman.impl.application_context.sys._MEIPASS', 'bundle', create=True), \
			patch('fman.impl.util.frozen_environment.ctypes.windll.kernel32.SetDllDirectoryW'):
			context._prepare_child_environment()
			events.append('startup')

		self.assertEqual(['app', 'startup'], events)

	def test_development_and_non_windows_startup_skip_windows_helper(self):
		for platform, frozen in (('Linux', True), ('Windows', False)):
			context = object.__new__(DevelopmentApplicationContext)
			with self.subTest(platform=platform, frozen=frozen), \
				patch('fman.impl.application_context.PLATFORM', platform), \
				patch('fman.impl.application_context.sys.frozen', frozen, create=True), \
				patch('fman.impl.util.frozen_environment.prepare_frozen_environment') as prepare:
				context._prepare_child_environment()
			prepare.assert_not_called()

@skipUnless(sys.platform == 'win32', 'Requires Windows DLL search semantics')
class FrozenEnvironmentChildProcessTest(TestCase):
	def test_cleanup_removes_bundle_dll_from_child_search(self):
		system_root = os.environ.get('SystemRoot', r'C:\Windows')
		source_dll = os.path.join(system_root, 'System32', 'version.dll')
		self.assertTrue(os.path.isfile(source_dll), 'version.dll fixture source missing')
		with TemporaryDirectory() as temporary:
			bundle = os.path.join(temporary, 'bundle')
			work = os.path.join(temporary, 'work')
			os.makedirs(bundle)
			os.makedirs(work)
			dll_name = 'fman_fixture_' + str(os.getpid()) + '.dll'
			shutil.copy2(source_dll, os.path.join(bundle, dll_name))
			launcher = r'''
import ctypes, json, os, subprocess, sys
bundle, work, dll_name, clean = sys.argv[1:]
os.environ['PATH'] = bundle + os.pathsep + os.path.join(bundle, '_internal') + os.pathsep + os.environ.get('PATH', '')
os.environ['QT_FIXTURE_VALUE'] = 'remove-me'
os.environ['KEEP_FIXTURE_VALUE'] = 'preserve-me'
ctypes.windll.kernel32.SetDllDirectoryW(bundle)
if clean == '1':
 from fman.impl.util.frozen_environment import prepare_frozen_environment
 prepare_frozen_environment(bundle)
child = r"""
import ctypes, json, os, sys
result = {'path': os.environ.get('PATH', ''), 'qt': os.environ.get('QT_FIXTURE_VALUE'), 'keep': os.environ.get('KEEP_FIXTURE_VALUE')}
try:
 module = ctypes.WinDLL(sys.argv[1], winmode=0)
 path = ctypes.create_unicode_buffer(32768)
 ctypes.windll.kernel32.GetModuleFileNameW(ctypes.c_void_p(module._handle), path, len(path))
 result['loaded'] = path.value
except OSError:
 result['loaded'] = None
print(json.dumps(result))
"""
child_env = dict(os.environ)
child_env['PYTHONPATH'] = os.pathsep.join(sys.path)
proc = subprocess.Popen([sys.executable, '-c', child, dll_name], cwd=work, env=child_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
try:
 out, err = proc.communicate(timeout=20)
except subprocess.TimeoutExpired:
 proc.kill()
 out, err = proc.communicate()
 raise RuntimeError('DLL fixture child timed out: ' + err)
print(json.dumps({'code': proc.returncode, 'out': out, 'err': err}))
sys.exit(proc.returncode)
'''
			results = []
			env = os.environ.copy()
			env['PYTHONPATH'] = os.pathsep.join((
				os.path.abspath('src/main/python'),
				os.path.abspath('src/unittest/python'),
			))
			for clean in ('0', '1'):
				completed = subprocess.run(
					[sys.executable, '-c', launcher, bundle, work, dll_name, clean],
					cwd=work, env=env, capture_output=True, text=True, timeout=30,
					check=False,
				)
				self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
				observation = json.loads(completed.stdout.strip().splitlines()[-1])
				results.append(json.loads(observation['out'].strip()))
			self.assertEqual(os.path.join(bundle, dll_name), results[0]['loaded'])
			self.assertIsNone(results[1]['loaded'])
			self.assertIsNone(results[1]['qt'])
			self.assertEqual('preserve-me', results[1]['keep'])
			self.assertNotIn(bundle.lower(), results[1]['path'].lower())
