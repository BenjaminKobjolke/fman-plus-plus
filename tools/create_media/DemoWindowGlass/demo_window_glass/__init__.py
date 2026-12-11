"""Demo 55 only: show the production glass warning without registry changes."""

from unittest.mock import patch

from fman import ApplicationCommand
from fman.impl.demo_scripts_window_glass import ALERT_COMMAND
from fman.impl.window_glass import REASON_NO_TRANSPARENCY


class DemoGlassTransparencyAlert(ApplicationCommand):
	"""Supply the warning condition only while the real command runs."""

	aliases = (ALERT_COMMAND,)

	def __call__(self) -> None:
		from core.commands import theme

		with patch.object(
			theme,
			'get_window_glass_unsupported_reason',
			return_value=REASON_NO_TRANSPARENCY,
		):
			theme.SetWindowGlass(self.window)()
