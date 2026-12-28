from core import text_history
from core.settings import SETTINGS_FILE
from unittest import TestCase
from unittest.mock import patch


_HISTORY_KEY = 'test_text_history'


class TextHistoryTest(TestCase):
	def test_reads_entries_in_stored_order(self):
		history = ['newest', 'older']
		with patch.object(
			text_history, 'get_setting', autospec=True, return_value=history
		) as get_setting:
			self.assertEqual(history, text_history.get_history(_HISTORY_KEY))
		get_setting.assert_called_once_with(SETTINGS_FILE, _HISTORY_KEY, [])

	def test_ignores_invalid_stored_history(self):
		for value in (None, 'old', {'text': 'old'}, ['old', 1]):
			with self.subTest(value=value), patch.object(
				text_history, 'get_setting', autospec=True, return_value=value
			):
				self.assertEqual([], text_history.get_history(_HISTORY_KEY))

	def test_remember_trims_and_moves_an_existing_entry_to_the_front(self):
		history = ['other', 'middle', 'other', 'last', 'middle']
		with patch.object(
			text_history, 'get_setting', autospec=True, return_value=history
		), patch.object(text_history, 'save_setting', autospec=True) as save:
			text_history.remember_text(_HISTORY_KEY, '  middle\n')
		save.assert_called_once_with(
			SETTINGS_FILE, _HISTORY_KEY, ['middle', 'other', 'last']
		)

	def test_remember_keeps_the_latest_twenty_distinct_entries(self):
		history = [f'entry {index}' for index in range(20)]
		with patch.object(
			text_history, 'get_setting', autospec=True, return_value=history
		), patch.object(text_history, 'save_setting', autospec=True) as save:
			text_history.remember_text(_HISTORY_KEY, 'newest')
		save.assert_called_once_with(
			SETTINGS_FILE, _HISTORY_KEY, ['newest', *history[:19]]
		)

	def test_remember_skips_blank_input(self):
		with patch.object(text_history, 'save_setting', autospec=True) as save:
			text_history.remember_text(_HISTORY_KEY, ' \t\n')
		save.assert_not_called()

	def test_matching_requires_every_term_in_any_order_and_preserves_history_order(
		self
	):
		history = ['Archive photos', 'Photos to archive', 'Archive reports']
		self.assertEqual(
			history[:2], text_history.matching_history(history, ' PHOT\tarc ')
		)
		self.assertEqual([], text_history.matching_history(history, 'arc pdf'))

	def test_empty_or_whitespace_query_returns_all_entries(self):
		history = ['Rename files', 'Sort photos']
		for query in ('', ' \t\n'):
			with self.subTest(query=query):
				self.assertEqual(history, text_history.matching_history(history, query))
