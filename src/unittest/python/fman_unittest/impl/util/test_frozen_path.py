from fbs_runtime.platform import is_windows
from unittest import TestCase, skipUnless

from fman.impl.util.frozen_path import remove_dirs_below


# Windows PATH semantics (';', backslashes, case-insensitive); fman only cleans
# PATH of the frozen bundle on Windows (application_context).
@skipUnless(is_windows(), 'Windows PATH entries')
class RemoveDirsBelowTest(TestCase):
	def test_removes_root_and_subdirectories(self):
		self.assertEqual(
			'C:\\Windows;C:\\app',
			remove_dirs_below(
				'C:\\app\\_internal;C:\\Windows;C:\\app\\_internal\\PyQt5\\Qt5\\bin;C:\\app',
				'C:\\app\\_internal'
			)
		)

	def test_matches_case_insensitively_and_ignores_trailing_backslash(self):
		self.assertEqual(
			'C:\\Windows',
			remove_dirs_below('c:\\APP\\_internal\\;C:\\Windows', 'C:\\app\\_internal')
		)

	def test_keeps_siblings_and_parent(self):
		self.assertEqual(
			'C:\\app\\_internal2;C:\\app',
			remove_dirs_below('C:\\app\\_internal2;C:\\app', 'C:\\app\\_internal')
		)

	def test_empty_path(self):
		self.assertEqual('', remove_dirs_below('', 'C:\\app\\_internal'))

	def test_removes_quoted_bundle_and_preserves_quoted_sibling(self):
		self.assertEqual(
			'"C:\\app\\_internal2";C:\\Windows',
			remove_dirs_below(
				'"C:\\app\\_internal";"C:\\app\\_internal2";C:\\Windows',
				'C:\\app\\_internal'
			)
		)
