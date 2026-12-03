"""Platform-restricted command used only by the UI automation driver."""

from fman import ApplicationCommand, show_status_message


class TestPlatformRestrictedCommand(ApplicationCommand):
	supported_platforms = ('Linux',)

	def __call__(self) -> None:
		show_status_message('Platform test action ran.')
