"""Stand-ins that let the frozen environment tests run the real startup."""

import os
from types import SimpleNamespace

from fman.impl.application_context import DevelopmentApplicationContext

DEMO_ID = 1
DEMO_THEMES = ['theme']


def demo_modules(events):
	"""Stand-ins for the modules `_run_demo()` imports when it is called."""
	class DemoPlayer:
		# The same parameters as the real player, so a changed call fails here.
		def __init__(self, window, client, script, hwnd, screenshots,
				plugin_support, tutorial_factory=None,
				system_context_menu_setting=None, command_callback=None):
			self._script = script
		def start(self):
			events.append(('player', self._script))
	def parse_demo_args(argv):
		options = SimpleNamespace(
			demo=int(argv[argv.index('--automation-demo') + 1]),
			demo_port=None, demo_width=None, demo_height=None, demo_texts={},
		)
		return options, argv[2:]
	def get_script(demo_id, themes):
		return 'script' if (demo_id, themes) == (DEMO_ID, DEMO_THEMES) else None
	return {
		'automated_screenshot_connector': SimpleNamespace(
			DemoClient=lambda port: object(),
			localize_script=lambda script, texts: script,
			parse_demo_args=parse_demo_args,
		),
		'fman.impl.demo': SimpleNamespace(DemoPlayer=DemoPlayer),
		'fman.impl.demo_scripts': SimpleNamespace(
			DEMO_OPACITY=1.0, demo_ids=lambda: [DEMO_ID], get_script=get_script,
		),
		'fman.impl.demo_scripts_launch': SimpleNamespace(
			CONSENT_DEMO_IDS=(), LISTENING_DEMO_IDS=(),
		),
	}


class Startup:
	"""What one simulated startup recorded and how its single instance behaves."""
	def __init__(self, forward, enabled):
		self.forward = forward
		self.enabled = enabled
		self.events = []
		self.observations = []
	def record(self, name):
		self.events.append(name)
		self.observations.append((name, os.environ.get('PATH', ''),
			{k: v for k, v in os.environ.items() if k.startswith('QT_')},
			os.environ.get('KEEP_FIXTURE')))


class _StandIn:
	def __init__(self, startup):
		self._startup = startup
		self._events = startup.events


class _App(_StandIn):
	def exit(self, return_code=0):
		self._events.append(('exit', return_code))
	def exec_(self):
		self._events.append('exec')
		return 0


class _Instance(_StandIn):
	def try_forward(self, paths, single_pane):
		self._events.append(('forward', paths, single_pane))
		return self._startup.forward
	def start_listening(self):
		self._events.append('listen')


class _Sessions(_StandIn):
	def show_main_window(self, window, hidden=False, single_pane=False):
		self._startup.record('pane')
		self._events.append(('show', hidden, single_pane))


class _Window(_StandIn):
	def show_status_message(self, *args, **kwargs):
		self._events.append('status')
	def set_opacity(self, opacity):
		self._events.append('opacity')
	def winId(self):
		return 1


class _HangLog(_StandIn):
	def start(self):
		self._events.append('hang-log')


class StartupContext(DevelopmentApplicationContext):
	"""The real `run()` around stand-ins; `startup` is set by the test."""
	@property
	def app(self):
		self.startup.events.append('app')
		return _App(self.startup)
	@property
	def local_settings(self):
		return object()
	@property
	def single_instance_enabled(self):
		return self.startup.enabled
	@property
	def single_instance(self):
		return _Instance(self.startup)
	@property
	def session_manager(self):
		return _Sessions(self.startup)
	@property
	def window(self):
		return _Window(self.startup)
	@property
	def main_window(self):
		return _Window(self.startup)
	@property
	def plugin_support(self):
		return object()
	@property
	def system_context_menu(self):
		return SimpleNamespace(setting=None)
	@property
	def tutorial_factory(self):
		return object()
	@property
	def bundled_theme_dirs(self):
		return []
	@property
	def global_hotkey(self):
		return None
	@property
	def hang_log(self):
		return _HangLog(self.startup)
	def init_logging(self):
		self.startup.events.append('logging')
	def _start_metrics(self):
		self.startup.events.append('metrics')
	def _load_plugins(self):
		self.startup.record('plugins')
	def _start_scripting_api(self):
		self.startup.record('scripting')
