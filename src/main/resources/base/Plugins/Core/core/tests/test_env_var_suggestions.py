from core.env_var_suggestions import EnvVarSuggestions
from os.path import join
from unittest import TestCase

import os

ROOT = 'C:\\' if os.name == 'nt' else '/'
TEMP = join(ROOT, 'Temp')
APPDATA = join(ROOT, 'Roaming')
LOCALAPPDATA = join(ROOT, 'Local')
DATADIR = join(ROOT, 'Data')
MISSING = join(ROOT, 'Missing')


class EnvVarSuggestionsTest(TestCase):
	def setUp(self):
		environ = {
			'TEMP': TEMP,
			'APPDATA': APPDATA,
			'LOCALAPPDATA': LOCALAPPDATA,
			'DATADIR': DATADIR,
			'TMP': TEMP,
			'MISSING': MISSING,
			'SYSTEMDRIVE': 'C:',
			'PATH': TEMP + os.pathsep + APPDATA,
			'USERNAME': 'michael',
		}
		existing = {TEMP, APPDATA, LOCALAPPDATA, DATADIR}
		self.instance = EnvVarSuggestions(environ, existing.__contains__)

	def _titles(self, query):
		return [item.title for item in self.instance(query)]

	def test_percent_lists_only_absolute_existing_folders_sorted(self):
		self.assertEqual(
			['%APPDATA%', '%DATADIR%', '%LOCALAPPDATA%', '%TEMP%', '%TMP%'],
			self._titles('%')
		)

	def test_typed_name_filters(self):
		self.assertEqual(['%TEMP%'], self._titles('%te'))

	def test_case_insensitive(self):
		self.assertEqual(['%TEMP%'], self._titles('%TE'))

	def test_prefix_match_ranks_before_substring_match(self):
		self.assertEqual(
			['%DATADIR%', '%APPDATA%', '%LOCALAPPDATA%'], self._titles('%data')
		)

	def test_trailing_percent_still_matches(self):
		self.assertEqual(['%TEMP%'], self._titles('%temp%'))

	def test_no_match_is_empty_list(self):
		self.assertEqual([], self.instance('%xyz'))

	def test_item_opens_and_shows_the_folder(self):
		item, = self.instance('%te')
		self.assertEqual(TEMP, item.value)
		self.assertEqual('%TEMP%', item.title)
		self.assertEqual(TEMP, item.hint)
		self.assertEqual([1, 2], item.highlight)

	def test_other_queries_fall_through(self):
		for query in ('', 'te', 'C:\\', '%TEMP%\\x', '%TEMP%/x'):
			with self.subTest(query=query):
				self.assertIsNone(self.instance(query))

	def test_unreadable_folder_is_left_out(self):
		def isdir(path):
			raise OSError(path)
		self.assertEqual([], EnvVarSuggestions({'TEMP': TEMP}, isdir)('%'))
