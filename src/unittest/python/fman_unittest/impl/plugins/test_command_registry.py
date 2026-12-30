from fman import ApplicationCommand, DirectoryPaneCommand
from fman.impl.plugins.command_registry import ApplicationCommandRegistry, \
	PaneCommandRegistry
from fman.impl.running_command import get_running_command_title
from unittest import TestCase
from unittest.mock import Mock, patch


class ApplicationCommandRegistryPlatformTest(TestCase):
	def setUp(self):
		self.window = Mock(spec=['show_status_message'])
		self.callback = Mock(spec=['before_command', 'after_command'])
		self.registry = ApplicationCommandRegistry(
			self.window, Mock(spec=['report']), self.callback
		)
		self.registry._main_thread = -1

	def test_unsupported_command_shows_message_and_skips_command_and_callbacks(self):
		calls = []

		class Command(ApplicationCommand):
			supported_platforms = ['Linux']

			def __call__(self, **kwargs):
				calls.append(kwargs)

		self.registry.register_command('command', Command)
		with patch(
			'fman.impl.plugins.command_registry.PLATFORM', 'Windows', create=True
		), patch(
			'fman.impl.plugins.command_registry.show_status_message',
			create=True,
		) as show_status_message:
			self.registry.execute_command('command', {'value': 1})

		show_status_message.assert_called_once()
		self.assertIn('Command', show_status_message.call_args.args[0])
		self.assertEqual([], calls)
		self.callback.before_command.assert_not_called()
		self.callback.after_command.assert_not_called()

	def test_supported_command_runs(self):
		calls = []

		class Command(ApplicationCommand):
			supported_platforms = ['Windows']

			def __call__(self, **kwargs):
				calls.append(kwargs)

		self.registry.register_command('command', Command)
		with patch(
			'fman.impl.plugins.command_registry.PLATFORM', 'Windows', create=True
		):
			self.registry.execute_command('command', {'value': 1})

		self.assertEqual([{'value': 1}], calls)
		self.window.show_status_message.assert_not_called()
		self.callback.before_command.assert_called_once_with('Command')
		self.callback.after_command.assert_called_once_with('Command')

	def test_missing_platform_declaration_runs_on_every_platform(self):
		calls = []

		class Command(ApplicationCommand):
			def __call__(self, **kwargs):
				calls.append(kwargs)

		self.registry.register_command('command', Command)
		with patch(
			'fman.impl.plugins.command_registry.PLATFORM', 'Linux', create=True
		):
			self.registry.execute_command('command', {})

		self.assertEqual([{}], calls)
		self.window.show_status_message.assert_not_called()

	def test_visible_commands_excludes_hidden_application_commands(self):
		class HiddenCommand(ApplicationCommand):
			def is_visible(self):
				return False
		self.registry.register_command('hidden', HiddenCommand)
		self.registry.register_command('visible', ApplicationCommand)
		self.assertEqual({'hidden', 'visible'}, self.registry.get_commands())
		self.assertEqual({'visible'}, self.registry.get_commands(visible_only=True))


class PaneCommandRegistryPlatformTest(TestCase):
	def setUp(self):
		self.pane = Mock(spec=['show_status_message'])
		self.callback = Mock(spec=['before_command', 'after_command'])
		self.registry = PaneCommandRegistry(
			Mock(spec=['report']), self.callback
		)
		self.registry._main_thread = -1

	def test_unsupported_command_shows_message_and_skips_command_and_callbacks(self):
		calls = []

		class Command(DirectoryPaneCommand):
			supported_platforms = ['Mac']

			def __call__(self, **kwargs):
				calls.append(kwargs)

		self.registry.register_command('command', Command)
		with patch(
			'fman.impl.plugins.command_registry.PLATFORM', 'Windows', create=True
		):
			self.registry.execute_command('command', {'value': 1}, self.pane)

		self.pane.show_status_message.assert_called_once()
		self.assertIn('Command', self.pane.show_status_message.call_args.args[0])
		self.assertEqual([], calls)
		self.callback.before_command.assert_not_called()
		self.callback.after_command.assert_not_called()

	def test_supported_command_runs(self):
		calls = []

		class Command(DirectoryPaneCommand):
			supported_platforms = ['Windows']

			def __call__(self, **kwargs):
				calls.append(kwargs)

		self.registry.register_command('command', Command)
		with patch(
			'fman.impl.plugins.command_registry.PLATFORM', 'Windows', create=True
		):
			self.registry.execute_command('command', {'value': 1}, self.pane)

		self.assertEqual([{'value': 1}], calls)
		self.pane.show_status_message.assert_not_called()
		self.callback.before_command.assert_called_once_with('Command')
		self.callback.after_command.assert_called_once_with('Command')

	def test_missing_platform_declaration_runs_on_every_platform(self):
		calls = []

		class Command(DirectoryPaneCommand):
			def __call__(self, **kwargs):
				calls.append(kwargs)

		self.registry.register_command('command', Command)
		with patch(
			'fman.impl.plugins.command_registry.PLATFORM', 'Linux', create=True
		):
			self.registry.execute_command('command', {}, self.pane)

		self.assertEqual([{}], calls)
		self.pane.show_status_message.assert_not_called()


class RunningCommandTitleTest(TestCase):
	def setUp(self):
		self.titles = []
		callback = Mock(spec=['before_command', 'after_command'])
		self.error_handler = Mock(spec=['report'])
		self.pane = Mock(spec=['show_status_message'])
		self.app_commands = ApplicationCommandRegistry(
			Mock(spec=['show_status_message']), self.error_handler, callback
		)
		self.pane_commands = PaneCommandRegistry(self.error_handler, callback)
		self.app_commands._main_thread = self.pane_commands._main_thread = -1

	def test_no_title_outside_commands(self):
		self.assertEqual('', get_running_command_title())

	def test_title_is_the_first_alias(self):
		for base, run in (
			(ApplicationCommand, self._run_app_command),
			(DirectoryPaneCommand, self._run_pane_command)
		):
			with self.subTest(base=base.__name__):
				self.titles.clear()
				run(self._command(base, ('Delete', 'Remove')))
				self.assertEqual(['Delete'], self.titles)

	def test_title_falls_back_to_the_class_name(self):
		class MoveToTrash(ApplicationCommand):
			def __call__(command):
				self._record()
		self._run_app_command(MoveToTrash)
		MoveToTrash.aliases = ()
		self._run_app_command(MoveToTrash)
		self.assertEqual(['Move to trash'] * 2, self.titles)

	def test_nested_command_has_its_own_title(self):
		inner = self._command(DirectoryPaneCommand, ('Delete',))
		class Palette(ApplicationCommand):
			aliases = ('Command palette',)
			def __call__(command):
				self._run_pane_command(inner)
				self._record()
		self._run_app_command(Palette)
		self.assertEqual(['Delete', 'Command palette'], self.titles)

	def test_title_is_reset_after_an_error(self):
		class Failing(ApplicationCommand):
			def __call__(self):
				raise ValueError()
		self._run_app_command(Failing)
		self.error_handler.report.assert_called_once()
		self.assertEqual('', get_running_command_title())

	def _command(self, base, aliases_):
		class Command(base):
			aliases = aliases_
			def __call__(command):
				self._record()
		return Command

	def _record(self):
		self.titles.append(get_running_command_title())

	def _run_app_command(self, cls):
		self.app_commands.register_command('app', cls)
		self.app_commands.execute_command('app')

	def _run_pane_command(self, cls):
		self.pane_commands.register_command('pane', cls)
		self.pane_commands.execute_command('pane', {}, self.pane)
