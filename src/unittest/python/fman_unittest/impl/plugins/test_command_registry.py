from fman import ApplicationCommand, DirectoryPaneCommand
from fman.impl.plugins.command_registry import ApplicationCommandRegistry, \
	PaneCommandRegistry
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
