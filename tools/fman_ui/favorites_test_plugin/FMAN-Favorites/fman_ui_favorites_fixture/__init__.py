"""A harmless plugin test double for FMAN's isolated UI driver."""

from fman import DirectoryPaneCommand


class GoToFavorite(DirectoryPaneCommand):
	"""Test command used to inspect plugin command details in the UI."""

	def __call__(self):
		self.pane.show_status_message('Favorites test fixture command ran.')
