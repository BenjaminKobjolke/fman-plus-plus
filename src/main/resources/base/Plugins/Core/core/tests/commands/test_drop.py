from core.commands.drop import drop_command
from unittest import TestCase

class DropCommandTest(TestCase):
	def test_uses_copy_move_flag_for_matching_schemes(self):
		files = ['file:///source.txt']
		dest_dir = 'file:///destination'
		self.assertEqual('move', drop_command(files, dest_dir, False))
		self.assertEqual('copy', drop_command(files, dest_dir, True))
	def test_different_schemes_always_copy(self):
		self.assertEqual(
			'copy', drop_command(['zip:///archive/source.txt'], 'file:///dest', False)
		)
	def test_mixed_source_schemes_always_copy(self):
		files = ['file:///source.txt', 'zip:///archive/other.txt']
		self.assertEqual('copy', drop_command(files, 'file:///dest', False))
