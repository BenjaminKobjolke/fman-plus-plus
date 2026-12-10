from unittest import TestCase
from unittest.mock import Mock, patch

from core.palette_switch import (
	COMMAND_PALETTE, CONTENT_SEARCH, FILE_MENTION, GO_TO, content_query_exit,
	goto_query_exit, mention_query_exit, palette_exit_keys,
	palette_query_exit, run_palette_switch, strip_command_prefix,
	strip_content_prefix, strip_mention_prefix, switch_exit_keys,
)
from fman import QuicksearchExit


class PaletteExitKeysTest(TestCase):
	def test_strips_only_a_leading_command_prefix(self):
		self.assertEqual('copy', strip_command_prefix('>copy'))
		self.assertEqual('copy>', strip_command_prefix('copy>'))
	def test_goto_switches_when_prefix_is_typed(self):
		self.assertEqual(COMMAND_PALETTE, goto_query_exit('>'))
		self.assertIsNone(goto_query_exit('copy'))
	def test_goto_switches_to_file_mention_when_at_is_typed(self):
		self.assertEqual(FILE_MENTION, goto_query_exit('@'))
		self.assertEqual(FILE_MENTION, goto_query_exit('@md'))
	def test_file_mention_switches_back_when_at_is_removed(self):
		self.assertEqual(GO_TO, mention_query_exit(''))
		self.assertEqual(GO_TO, mention_query_exit('md'))
		self.assertIsNone(mention_query_exit('@md'))
	def test_goto_switches_to_content_search_when_hash_is_typed(self):
		self.assertEqual(CONTENT_SEARCH, goto_query_exit('#'))
		self.assertEqual(CONTENT_SEARCH, goto_query_exit('#todo'))
	def test_file_mention_switches_to_content_search_on_hash(self):
		self.assertEqual(CONTENT_SEARCH, mention_query_exit('#todo'))
	def test_content_search_switches_on_at_or_when_hash_is_removed(self):
		self.assertIsNone(content_query_exit('#todo'))
		self.assertIsNone(content_query_exit('#'))
		self.assertEqual(FILE_MENTION, content_query_exit('@md'))
		self.assertEqual(GO_TO, content_query_exit('todo'))
		self.assertEqual(GO_TO, content_query_exit(''))
	def test_strips_only_a_leading_content_prefix(self):
		self.assertEqual('todo', strip_content_prefix('#todo'))
		self.assertEqual('a#b', strip_content_prefix('a#b'))
	def test_switch_exit_keys_keep_only_the_other_popups_shortcuts(self):
		bindings = [
			{'keys': ['Ctrl+P'], 'command': GO_TO},
			{'keys': ['#'], 'command': CONTENT_SEARCH},
		]
		with patch('core.palette_switch.load_json', return_value=bindings):
			result = switch_exit_keys(CONTENT_SEARCH, GO_TO)
		self.assertEqual({'Ctrl+P': GO_TO}, result)
	def test_strips_only_a_leading_mention_prefix(self):
		self.assertEqual('md', strip_mention_prefix('@md'))
		self.assertEqual('a@b', strip_mention_prefix('a@b'))
	def test_palette_switches_back_when_prefix_is_removed(self):
		self.assertEqual(GO_TO, palette_query_exit(''))
		self.assertEqual(GO_TO, palette_query_exit('copy'))
		self.assertIsNone(palette_query_exit('>copy'))
	def test_maps_other_palette_shortcuts_and_own_shortcuts_to_close(self):
		bindings = [
			{'keys': ['Ctrl+P'], 'command': GO_TO},
			{'keys': ['Ctrl+Shift+P'], 'command': COMMAND_PALETTE},
		]
		with patch('core.palette_switch.load_json', return_value=bindings):
			result = palette_exit_keys(COMMAND_PALETTE, GO_TO)

		self.assertEqual({
			'Ctrl+P': GO_TO,
			'Ctrl+Shift+P': None,
		}, result)

	def test_follows_user_shortcut_override(self):
		bindings = [
			{'keys': ['Ctrl+G'], 'command': GO_TO},
			{'keys': ['Ctrl+Shift+P'], 'command': COMMAND_PALETTE},
		]
		with patch('core.palette_switch.load_json', return_value=bindings):
			result = palette_exit_keys(COMMAND_PALETTE, GO_TO)

		self.assertEqual(GO_TO, result['Ctrl+G'])
		self.assertNotIn('Ctrl+P', result)


class RunPaletteSwitchTest(TestCase):
	@patch('core.palette_switch.end_quicksearch_handoff')
	def test_runs_other_palette_with_current_query_and_typing_state(
		self, end_quicksearch_handoff
	):
		pane = Mock(spec=['run_command'])
		for from_text in (False, True):
			with self.subTest(from_text=from_text):
				pane.reset_mock()
				run_palette_switch(
					pane, QuicksearchExit('abc', GO_TO, from_text=from_text)
				)
				pane.run_command.assert_called_once_with(GO_TO, {
					'query': 'abc', 'continue_typing': from_text
				})
		self.assertEqual(2, end_quicksearch_handoff.call_count)
	@patch('core.palette_switch.end_quicksearch_handoff')
	def test_ends_handoff_when_target_command_raises(self, end_handoff):
		pane = Mock(spec=['run_command'])
		pane.run_command.side_effect = RuntimeError('failed')

		with self.assertRaisesRegex(RuntimeError, 'failed'):
			run_palette_switch(pane, QuicksearchExit('', GO_TO))

		end_handoff.assert_called_once_with()
