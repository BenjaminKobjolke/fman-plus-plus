from core.commands import ClearFileIndexCache
from core.commands.file_index_cache import ClearFileIndexCache as ClearCommand
from unittest import TestCase
from unittest.mock import Mock, patch


class ClearFileIndexCacheTest(TestCase):
	def test_registered_command_clears_db_and_reports_status(self):
		db = Mock()
		with patch(
			'core.commands.file_index_cache.file_index_db', return_value=db
		) as file_index_db, patch(
			'core.commands.file_index_cache.show_status_message'
		) as show_status:
			command = ClearCommand(None)
			command()
		self.assertIs(ClearFileIndexCache, ClearCommand)
		self.assertEqual(('Clear file index cache',), ClearCommand.aliases)
		file_index_db.assert_called_once_with()
		db.clear.assert_called_once_with()
		show_status.assert_called_once_with('File index cleared', timeout_secs=3)
