"""Driver subcommands that only read state from the running fman."""

from pathlib import Path
import sys
from unittest import TestCase
from unittest import main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui


class FmanUiReadoutTest(TestCase):
	def test_dialog_subcommand_reads_the_active_dialog(self):
		args = fman_ui._parser().parse_args(['dialog'])
		with patch.object(fman_ui, '_read_current', return_value={}), \
			patch.object(fman_ui, '_api', return_value={'dialog': None}) as api:
			self.assertEqual({'dialog': None}, fman_ui._run(args))
		api.assert_called_once_with({}, 'GET', '/v1/dialog')

	def test_dialog_subcommand_preserves_quicksearch_readout_fields(self):
		dialog = {
			'type': 'Quicksearch', 'title': '', 'text': '', 'value': '',
			'buttons': [], 'items': [
				{'title': 'Blue 雪', 'hint': 'B', 'description': 'Café folder'},
			], 'current_index': 0,
		}
		args = fman_ui._parser().parse_args(['dialog'])
		with patch.object(fman_ui, '_read_current', return_value={}), \
			patch.object(fman_ui, '_api', return_value={'dialog': dialog}) as api:
			self.assertEqual({'dialog': dialog}, fman_ui._run(args))
		api.assert_called_once_with({}, 'GET', '/v1/dialog')

	def test_state_keeps_parent_path_cursor_and_selection_distinct(self):
		state = {'panes': [{
			'path': 'file:///fixture',
			'cursor': 'file:///fixture/folder',
			'selection': [],
		}]}
		args = fman_ui._parser().parse_args(['state'])
		with patch.object(fman_ui, '_read_current', return_value={}), \
			patch.object(fman_ui, '_api', return_value=state) as api:
			self.assertEqual(state, fman_ui._run(args))
		api.assert_called_once_with({}, 'GET', '/v1/state')

	def test_viewer_subcommand_reads_the_selected_pane(self):
		args = fman_ui._parser().parse_args(['viewer', '--pane', '1'])
		with patch.object(fman_ui, '_read_current', return_value={}), \
			patch.object(fman_ui, '_api', return_value={'viewer': None}) as api:
			self.assertEqual({'viewer': None}, fman_ui._run(args))
		api.assert_called_once_with({}, 'GET', '/v1/viewer?pane=1')

	def test_links_subcommand_reads_captured_urls_without_a_pane_fence(self):
		args = fman_ui._parser().parse_args(['links'])
		result = {'opened_urls': [], 'status_messages': []}
		with patch.object(fman_ui, '_read_current', return_value={}), \
			patch.object(fman_ui, '_api', return_value=result) as api:
			self.assertEqual(result, fman_ui._run(args))
		api.assert_called_once_with({}, 'GET', '/v1/links')


if __name__ == '__main__':
	main()
