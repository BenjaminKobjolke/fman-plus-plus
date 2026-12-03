"""Demo 42 only: exposes one command that is unavailable on Windows."""

from fman import ApplicationCommand


class UnavailableDemoCommand(ApplicationCommand):
	aliases = ('Unavailable demo command',)
	supported_platforms = ('Mac',)

	def __call__(self):
		pass
