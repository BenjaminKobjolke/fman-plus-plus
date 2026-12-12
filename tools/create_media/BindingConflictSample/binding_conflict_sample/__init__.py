"""Local-only sample commands used by the shortcut conflict stills demo."""

from fman import ApplicationCommand


class BindingConflictSampleAction(ApplicationCommand):
	aliases = ('binding_conflict_sample_action',)

	def __call__(self) -> None:
		self.window.show_status_message('Sample Space command ran')


class BindingConflictSampleHelp(ApplicationCommand):
	aliases = ('binding_conflict_sample_help',)

	def __call__(self) -> None:
		self.window.show_status_message('Sample F1 command ran')
