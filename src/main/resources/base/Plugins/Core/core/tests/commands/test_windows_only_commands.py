"""Commands for Windows-only features stay out of the palette elsewhere."""
from unittest import TestCase
from unittest.mock import patch

from core.commands.columns import ToggleVersionColumn
from core.commands.folder_refresh import ToggleLocalFolderChangeDetection
from core.commands.locked_files import ToggleLockedFileCheck
from core.commands.read_only_overwrite import ToggleReadOnlyReplaceQuestion
from core.commands.window import ToggleExecutableIcons, ToggleNetworkIcons, \
	ToggleOverlayIcons


WINDOWS_ONLY = (
	ToggleVersionColumn, ToggleLockedFileCheck, ToggleReadOnlyReplaceQuestion,
	ToggleExecutableIcons, ToggleNetworkIcons, ToggleOverlayIcons,
	ToggleLocalFolderChangeDetection,
)


class WindowsOnlyCommandsTest(TestCase):
	def test_visible_on_windows(self):
		with patch('core.commands.util.PLATFORM', 'Windows'):
			for command in WINDOWS_ONLY:
				with self.subTest(command=command.__name__):
					self.assertTrue(command.__new__(command).is_visible())

	def test_hidden_on_mac_and_linux(self):
		for platform in ('Mac', 'Linux'):
			with patch('core.commands.util.PLATFORM', platform):
				for command in WINDOWS_ONLY:
					with self.subTest(command=command.__name__, platform=platform):
						self.assertFalse(command.__new__(command).is_visible())


class WindowsOnlyCallTest(TestCase):
	# A key binding (synced from a Windows machine, say) runs a command
	# whether or not the palette shows it.
	COMMANDS = (
		('core.commands.taskbar', 'PinFolderToTaskbar'),
		('core.commands.taskbar', 'UnpinFolderFromTaskbar'),
		('core.commands.locking_processes', 'FindLockingProcesses'),
		('core.commands.run_as_admin', 'RunAsAdministrator'),
		('core.commands.drag_to_app', 'DragToLastUsedApp'),
	)

	def test_explains_instead_of_failing_off_windows(self):
		from importlib import import_module
		for module_name, class_name in self.COMMANDS:
			command_class = getattr(import_module(module_name), class_name)
			with self.subTest(command=class_name), \
					patch('core.commands.util.PLATFORM', 'Mac'), \
					patch('core.commands.util.show_status_message') as status:
				command = command_class.__new__(command_class)
				command.pane = None
				command()
			status.assert_called_once_with(
				'%s is available only on Windows.' % command_class.aliases[0],
				timeout_secs=5
			)
