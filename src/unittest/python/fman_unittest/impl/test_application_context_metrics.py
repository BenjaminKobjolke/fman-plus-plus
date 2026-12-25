import sys
from os.path import join
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, call, patch

from fman.impl.application_context import (
	DevelopmentApplicationContext, FrozenApplicationContext,
)
from fman.impl.metrics import ApiBackend, LoggingBackend, NullBackend
from fman.impl.plugins.config import Config
from fman.impl.scripting.control import ScriptingApiControl
from fman.impl.startup_status import StartupStatus
from fman.impl.util.settings import Settings
from fman.impl.widgets import Application


class ApplicationContextMetricsTest(TestCase):
	def _context(self, context_type=DevelopmentApplicationContext):
		return object.__new__(context_type)

	def test_usage_consent_demo_asks_for_consent(self):
		consent_mock = MagicMock(
			spec=DevelopmentApplicationContext,
		)._ask_error_report_consent
		context = SimpleNamespace(
			_demo_mode=True,
			_demo_asks_consent=True,
			_ask_error_report_consent=consent_mock,
			startup_status=StartupStatus(),
		)

		with patch(
			'fman.impl.application_context.is_windows', return_value=False
		):
			DevelopmentApplicationContext.on_main_window_shown(context)

		context._ask_error_report_consent.assert_called_once_with()

	def test_other_demo_skips_consent(self):
		consent_mock = MagicMock(
			spec=DevelopmentApplicationContext,
		)._ask_error_report_consent
		context = SimpleNamespace(
			_demo_mode=True,
			_demo_asks_consent=False,
			_ask_error_report_consent=consent_mock,
			startup_status=StartupStatus(),
		)

		with patch(
			'fman.impl.application_context.is_windows', return_value=False
		):
			DevelopmentApplicationContext.on_main_window_shown(context)

		context._ask_error_report_consent.assert_not_called()

	def _settings(self, usage_metrics=None):
		directory = TemporaryDirectory()
		self.addCleanup(directory.cleanup)
		settings = Settings(join(directory.name, 'Settings.json'))
		if usage_metrics is not None:
			settings['usage_metrics'] = usage_metrics
		return settings

	def test_start_metrics_requires_explicit_usage_consent(self):
		settings = self._settings(True)
		metrics = MagicMock()
		context = SimpleNamespace(
			local_settings=settings, metrics=metrics,
			_on_metrics_initialised=lambda: None)

		DevelopmentApplicationContext._start_metrics(context)

		metrics.enable.assert_called_once_with(
			callback=context._on_metrics_initialised)
		metrics.track.assert_called_once_with('StartedFman')

	def test_start_metrics_stays_off_without_true_consent(self):
		settings = self._settings()
		metrics = MagicMock()
		context = SimpleNamespace(
			local_settings=settings, metrics=metrics,
			_on_metrics_initialised=lambda: None)

		DevelopmentApplicationContext._start_metrics(context)

		metrics.enable.assert_not_called()
		metrics.track.assert_not_called()

	def test_start_metrics_stays_off_when_usage_consent_is_false(self):
		settings = self._settings(False)
		metrics = MagicMock()
		context = SimpleNamespace(
			local_settings=settings, metrics=metrics,
			_on_metrics_initialised=lambda: None)

		DevelopmentApplicationContext._start_metrics(context)

		metrics.enable.assert_not_called()
		metrics.track.assert_not_called()

	def test_development_uses_null_backend(self):
		context = self._context()
		context.__dict__['metrics_logging_enabled'] = False

		self.assertIsInstance(context.metrics_backend, NullBackend)

	def test_frozen_uses_api_backend_and_optional_logging_wrapper(self):
		context = self._context(FrozenApplicationContext)
		with patch.object(
			FrozenApplicationContext, 'metrics_logging_enabled', True
		):
			backend = context.metrics_backend

		self.assertIsInstance(backend, LoggingBackend)
		self.assertIsInstance(backend._backend, ApiBackend)
		self.assertTrue(backend._backend._events_url.endswith(
			'/api/v1/metrics/events'))


class ApplicationContextQuitTest(TestCase):
	def setUp(self):
		self.hotkey_class = MagicMock()
		self.hotkey_class.return_value = MagicMock(
			spec=['register', 'unregister'])
		# The real module needs windll, which only exists on Windows.
		self._start(patch.dict(sys.modules, {
			'fman.impl.global_hotkey': SimpleNamespace(
				GlobalHotkey=self.hotkey_class, SETTING='global_hotkey')
		}))
		self._start(patch('fman.impl.application_context.PLATFORM', 'Windows'))
		self.metrics_class = self._start(patch(
			'fman.impl.application_context.AsynchronousMetrics', autospec=True))
		backend = MagicMock(spec=LoggingBackend)
		self._start(patch.multiple(
			DevelopmentApplicationContext,
			app=MagicMock(spec=Application), local_settings={},
			scripting_control=MagicMock(spec=ScriptingApiControl),
			config=MagicMock(spec=Config), metrics_logging_enabled=True,
			metrics_backend=backend,
			_get_metrics_json_path=lambda _: 'C:/data/Metrics.json'))
		self.calls = MagicMock()
		self.calls.attach_mock(
			self.hotkey_class.return_value.unregister, 'unregister')
		self.calls.attach_mock(self.metrics_class.return_value.flush, 'flush')
		self.calls.attach_mock(backend.write_logs, 'write_logs')
		self.context = object.__new__(DevelopmentApplicationContext)

	def _start(self, patcher):
		self.addCleanup(patcher.stop)
		return patcher.start()

	def test_quit_cleans_up_hotkey_then_metrics_then_writes_logs(self):
		_ = self.context.metrics
		_ = self.context.global_hotkey

		self.context.on_quit()

		self.assertEqual([
			call.unregister(),
			call.flush(timeout=3),
			call.write_logs(join('C:/data', 'Metrics.log')),
		], self.calls.mock_calls)

	def test_quit_creates_neither_hotkey_nor_metrics(self):
		self.context.on_quit()

		self.hotkey_class.assert_not_called()
		self.metrics_class.assert_not_called()
