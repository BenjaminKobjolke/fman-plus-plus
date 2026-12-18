"""Commands for Windows-only features stay out of the palette elsewhere."""
from unittest import TestCase
from unittest.mock import patch

from core.commands.columns import ToggleVersionColumn
from core.commands.locked_files import ToggleLockedFileCheck
from core.commands.read_only_overwrite import ToggleReadOnlyReplaceQuestion
from core.commands.window import ToggleExecutableIcons, ToggleNetworkIcons, \
	ToggleOverlayIcons


WINDOWS_ONLY = (
	ToggleVersionColumn, ToggleLockedFileCheck, ToggleReadOnlyReplaceQuestion,
	ToggleExecutableIcons, ToggleNetworkIcons, ToggleOverlayIcons,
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
