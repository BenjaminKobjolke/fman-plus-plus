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
from fman_unittest.impl.frozen_environment_stand_ins import (
	DEMO_ID, DEMO_THEMES, Startup, StartupContext, demo_modules,
)

FROZEN_ENVIRONMENT = 'fman.impl.util.frozen_environment'
PREPARE_ENVIRONMENT = FROZEN_ENVIRONMENT + '.prepare_frozen_environment'
SET_DLL_DIRECTORY = FROZEN_ENVIRONMENT + '.ctypes.windll.kernel32.SetDllDirectoryW'

windows_only = skipUnless(sys.platform == 'win32', 'Requires the Windows API')


def _forward_events(events):
	return [event for event in events
		if isinstance(event, tuple) and event[0] == 'forward']


class FrozenEnvironmentStartupTest(TestCase):
	def _run_context(self, argv, *, forward=False, enabled=True, platform='Linux'):
		startup = Startup(forward, enabled)
		events = startup.events
		context = object.__new__(StartupContext)
		context._main_window = None
		context.startup = startup
		def prepare(bundle):
			events.append('prepare')
			prepare_frozen_environment(bundle)
		def run():
			# Innermost, so that no module imported by the other patches is dropped.
			with patch.dict(sys.modules, demo_modules(events)):
				return context.run()
		with patch('fman.impl.application_context.sys.argv', argv), \
			patch('fman.impl.application_context.PLATFORM', platform), \
			patch('fman.impl.application_context.list_themes',
				return_value=DEMO_THEMES), \
			patch('fman.impl.application_context.AutomationActions'), \
			patch('fman._write_theme_guide'):
			if platform == 'Windows':
				with patch('fman.impl.autostart.apply'), \
					patch('fman.impl.explorer_replacement.apply', return_value=None), \
					patch('fman.impl.explorer_replacement.fix_shell_arg',
						side_effect=lambda arg: arg), \
					patch('fman.impl.taskbar_grouping.apply'), \
					patch.dict(os.environ), \
					patch(SET_DLL_DIRECTORY), \
					patch(PREPARE_ENVIRONMENT, side_effect=prepare):
					result = run()
			else:
				result = run()
		return result, events, startup.observations

	def test_new_instance_runs_startup_without_forwarding(self):
		result, events, _ = self._run_context(['fman', '--new-instance'])
		self.assertEqual(0, result)
		self.assertEqual([], _forward_events(events))
		self.assertLess(events.index('plugins'), events.index('scripting'))
		self.assertIn(('show', False, False), events)

	@windows_only
	def test_normal_frozen_windows_startup_prepares_before_child_launches(self):
		with patch('fman.impl.application_context.sys.frozen', True, create=True), \
			patch('fman.impl.application_context.sys._MEIPASS', 'bundle', create=True):
			_, events, _ = self._run_context(['fman'], platform='Windows')
		self.assertLess(events.index('app'), events.index('prepare'))
		self.assertLess(events.index('prepare'), events.index('plugins'))
		self.assertLess(events.index('prepare'), events.index('scripting'))
		self.assertIn(('show', False, False), events)

	@windows_only
	def test_hidden_frozen_windows_startup_prepares_and_passes_hidden_flag(self):
		with patch('fman.impl.application_context.sys.frozen', True, create=True), \
			patch('fman.impl.application_context.sys._MEIPASS', 'bundle', create=True):
			_, events, _ = self._run_context(['fman', '--tray'], platform='Windows')
		self.assertLess(events.index('prepare'), events.index('plugins'))
		self.assertIn(('show', True, False), events)

	def _run_frozen_windows(self, argv):
		"""Run startup from a contaminated environment and check it was cleaned."""
		with TemporaryDirectory() as bundle:
			kept = os.pathsep.join((bundle + '2', 'unrelated-folder'))
			seed = os.pathsep.join((bundle, os.path.join(bundle, '_internal'), kept))
			with patch.dict(os.environ, {
					'PATH': seed, 'QT_FIXTURE': 'remove', 'KEEP_FIXTURE': 'keep'}), \
				patch('fman.impl.application_context.sys.frozen', True,
					create=True), \
				patch('fman.impl.application_context.sys._MEIPASS', bundle,
					create=True):
				result, events, observations = self._run_context(
					argv, platform='Windows')
		self.assertEqual(0, result)
		self.assertEqual(
			[(point, kept, {}, 'keep') for point in ('plugins', 'scripting', 'pane')],
			observations)
		return events

	@windows_only
	def test_startup_cleans_environment_at_each_launch_point(self):
		for arguments in (['fman'], ['fman', '--tray'], ['fman', '--new-instance']):
			bypass = '--new-instance' in arguments
			with self.subTest(arguments=list(arguments)):
				events = self._run_frozen_windows(arguments)
				self.assertLess(events.index('app'), events.index('prepare'))
				self.assertLess(events.index('prepare'), events.index('plugins'))
				self.assertEqual(bypass, not _forward_events(events))

	@windows_only
	def test_unfrozen_windows_startup_does_not_prepare(self):
		if hasattr(sys, 'frozen'):
			self.addCleanup(setattr, sys, 'frozen', sys.frozen)
			del sys.frozen
		_, events, _ = self._run_context(['fman'], platform='Windows')
		self.assertIn('plugins', events)
		self.assertNotIn('prepare', events)

	@windows_only
	def test_demo_startup_cleans_environment_before_plugins_and_player(self):
		argv = ['fman', '--automation-demo', str(DEMO_ID), 'folder']
		events = self._run_frozen_windows(argv)
		milestones = [
			'app', 'prepare', 'plugins', 'scripting', 'pane', ('player', 'script')]
		positions = [events.index(milestone) for milestone in milestones]
		self.assertEqual(sorted(positions), positions)
		self.assertEqual(['fman', 'folder'], argv)
		self.assertNotIn('listen', events)
		self.assertEqual([], _forward_events(events))

	def test_disabled_single_instance_skips_forwarding(self):
		_, events, _ = self._run_context(['fman', 'folder'], enabled=False)
		self.assertEqual([], _forward_events(events))

	def test_successful_forwarding_returns_before_child_launch_points(self):
		result, events, _ = self._run_context(['fman', 'folder'], forward=True)
		self.assertEqual(0, result)
		self.assertTrue(_forward_events(events))
		self.assertNotIn('plugins', events)
		self.assertNotIn('scripting', events)

	@windows_only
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
			patch('fman.impl.application_context.sys._MEIPASS', 'bundle',
				create=True), \
			patch.dict(os.environ), \
			patch(SET_DLL_DIRECTORY):
			context._prepare_child_environment()
			events.append('startup')

		self.assertEqual(['app', 'startup'], events)

	def test_development_and_non_windows_startup_skip_windows_helper(self):
		for platform, frozen in (('Linux', True), ('Windows', False)):
			context = object.__new__(DevelopmentApplicationContext)
			with self.subTest(platform=platform, frozen=frozen), \
				patch('fman.impl.application_context.PLATFORM', platform), \
				patch('fman.impl.application_context.sys.frozen', frozen,
					create=True), \
				patch(PREPARE_ENVIRONMENT) as prepare:
				context._prepare_child_environment()
			prepare.assert_not_called()


@windows_only
class FrozenEnvironmentChildProcessTest(TestCase):
	def test_cleanup_removes_bundle_dll_from_child_search(self):
		system_root = os.environ.get('SystemRoot', r'C:\Windows')
		source_dll = os.path.join(system_root, 'System32', 'version.dll')
		self.assertTrue(
			os.path.isfile(source_dll), 'version.dll fixture source missing')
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
os.environ['PATH'] = os.pathsep.join((
 bundle, os.path.join(bundle, '_internal'), os.environ.get('PATH', '')))
os.environ['QT_FIXTURE_VALUE'] = 'remove-me'
os.environ['KEEP_FIXTURE_VALUE'] = 'preserve-me'
ctypes.windll.kernel32.SetDllDirectoryW(bundle)
if clean == '1':
 from fman.impl.util.frozen_environment import prepare_frozen_environment
 prepare_frozen_environment(bundle)
child = r"""
import ctypes, json, os, sys
result = {
 'path': os.environ.get('PATH', ''),
 'qt': os.environ.get('QT_FIXTURE_VALUE'),
 'keep': os.environ.get('KEEP_FIXTURE_VALUE'),
}
try:
 module = ctypes.WinDLL(sys.argv[1], winmode=0)
 path = ctypes.create_unicode_buffer(32768)
 ctypes.windll.kernel32.GetModuleFileNameW(
  ctypes.c_void_p(module._handle), path, len(path))
 result['loaded'] = path.value
except OSError:
 result['loaded'] = None
print(json.dumps(result))
"""
child_env = dict(os.environ)
child_env['PYTHONPATH'] = os.pathsep.join(sys.path)
proc = subprocess.Popen(
 [sys._base_executable, '-c', child, dll_name], cwd=work, env=child_env,
 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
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
			# The base interpreter lacks the venv's packages, but a venv's python.exe
			# is a launcher, so killing it on a timeout would orphan the real child.
			env['PYTHONPATH'] = os.pathsep.join(map(os.path.abspath, sys.path))
			for clean in ('0', '1'):
				completed = subprocess.run(
					[
						sys._base_executable, '-c', launcher,
						bundle, work, dll_name, clean,
					],
					cwd=work, env=env, capture_output=True, text=True, timeout=30,
					check=False,
				)
				self.assertEqual(
					0, completed.returncode, completed.stdout + completed.stderr)
				observation = json.loads(completed.stdout.strip().splitlines()[-1])
				results.append(json.loads(observation['out'].strip()))
			self.assertEqual(os.path.join(bundle, dll_name), results[0]['loaded'])
			self.assertIsNone(results[1]['loaded'])
			self.assertIsNone(results[1]['qt'])
			self.assertEqual('preserve-me', results[1]['keep'])
			self.assertNotIn(bundle.lower(), results[1]['path'].lower())
