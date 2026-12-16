"""Command for clearing the persistent file index."""
from core.commands.file_mention import file_index_db
from fman import ApplicationCommand, show_status_message


__all__ = ['ClearFileIndexCache']


class ClearFileIndexCache(ApplicationCommand):
	aliases = ('Clear file index cache',)

	def __call__(self):
		file_index_db().clear()
		show_status_message('File index cleared', timeout_secs=3)
