"""Harmless command used by the UI driver's shortcut conflict checks."""

from fman import ApplicationCommand, show_status_message


class UiBindingConflictAction(ApplicationCommand):
	def __call__(self):
		show_status_message('UI binding conflict fixture action ran.')
