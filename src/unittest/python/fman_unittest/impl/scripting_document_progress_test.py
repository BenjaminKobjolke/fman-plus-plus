"""Qt coverage for the search progress shown in the dialog readout."""

from unittest import TestCase
from unittest.mock import Mock, patch

from PyQt5.QtWidgets import QApplication, QProgressBar, QWidget

from fman import QuicksearchItem
from fman.impl.quicksearch import Quicksearch
from fman.impl.scripting.automation import AutomationActions
from fman_unittest.impl.scripting_dialog_test import (
	_QUICKSEARCH_CSS, _StubApp, _WindowWithDialog,
)


class ScriptingDocumentProgressTest(TestCase):
	"""Read the rendered popup through the normal automation entry point."""

	@classmethod
	def setUpClass(cls) -> None:
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self) -> None:
		self.get_items = Mock(spec=lambda query: None, return_value=None)
		self.get_progress = Mock(spec=lambda: None, return_value=None)

	def test_busy_count_preserves_rendered_text_without_refreshing(self) -> None:
		text = 'Searching 1,234 / 2,000 files…'
		self.get_progress.return_value = (True, text)
		dialog = self._show_quicksearch()
		self.get_progress.return_value = (False, 'Searched 2,000 files')

		result = self._read_dialog(dialog)
		self.assertEqual({'busy': True, 'text': text}, result['progress'])
		self.assertEqual([], result['items'])
		self.assertIsNone(result['current_index'])

	def test_completed_count_preserves_the_document_row_and_cursor(self) -> None:
		text = 'Searched 6 files'
		self.get_progress.return_value = (False, text)
		self.get_items.return_value = [QuicksearchItem(
			'word.docx', title='word.docx', description='A document snippet')]

		result = self._read_dialog(self._show_quicksearch())
		self.assertEqual({'busy': False, 'text': text}, result['progress'])
		self.assertEqual([{
			'title': 'word.docx', 'hint': '', 'description': 'A document snippet',
		}], result['items'])
		self.assertEqual(0, result['current_index'])

	def test_completed_count_can_have_no_results(self) -> None:
		self.get_progress.return_value = (False, 'Searched 0 files')
		self.get_items.return_value = []

		result = self._read_dialog(self._show_quicksearch())
		self.assertEqual(
			{'busy': False, 'text': 'Searched 0 files'}, result['progress'])
		self.assertEqual([], result['items'])
		self.assertIsNone(result['current_index'])

	def test_bar_only_progress_disappears_when_done(self) -> None:
		self.get_progress.return_value = (True, '')
		dialog = self._show_quicksearch()
		self.assertEqual(
			{'busy': True, 'text': ''}, self._read_dialog(dialog)['progress'])

		self.get_progress.return_value = (False, '')
		self.get_items.return_value = []
		dialog.request_refresh()
		self.assertIsNone(self._read_dialog(dialog)['progress'])

	def test_off_mode_hides_previously_rendered_progress(self) -> None:
		self.get_progress.return_value = (True, 'Searching 1 / 6 files')
		dialog = self._show_quicksearch()
		self.get_progress.return_value = None
		dialog.request_refresh()
		self.assertIsNone(self._read_dialog(dialog)['progress'])

	def test_progress_is_null_without_a_provider(self) -> None:
		dialog = self._show_quicksearch(with_progress=False)
		self.assertIsNone(self._read_dialog(dialog)['progress'])

	def test_missing_bar_does_not_count_as_completed_progress(self) -> None:
		self.get_progress.return_value = (True, 'Searching 1 / 6 files')
		dialog = self._show_quicksearch()
		dialog.findChild(QProgressBar, 'progress').setParent(None)
		self.assertIsNone(self._read_dialog(dialog)['progress'])

	def test_new_query_goes_from_completed_to_busy_and_back(self) -> None:
		self.get_progress.return_value = (False, 'Searched 6 files')
		self.get_items.return_value = [QuicksearchItem('word.docx', title='word.docx')]
		dialog = self._show_quicksearch()

		self.get_items.return_value = None
		self.get_progress.return_value = (True, 'Searching 0 / 6 files')
		dialog.focusProxy().setText('missing')
		self.get_items.assert_called_with('missing')
		result = self._read_dialog(dialog)
		self.assertEqual('missing', result['value'])
		self.assertEqual(
			{'busy': True, 'text': 'Searching 0 / 6 files'}, result['progress'])

		self.get_items.return_value = []
		self.get_progress.return_value = (False, 'Searched 6 files')
		dialog.request_refresh()
		result = self._read_dialog(dialog)
		self.assertEqual('missing', result['value'])
		self.assertEqual(
			{'busy': False, 'text': 'Searched 6 files'}, result['progress'])
		self.assertEqual([], result['items'])
		self.assertIsNone(result['current_index'])

	def _show_quicksearch(self, *, with_progress: bool = True) -> Quicksearch:
		parent = QWidget()
		parent.resize(900, 700)
		parent.show()
		self.addCleanup(parent.close)
		dialog = Quicksearch(
			parent, _StubApp(), _QUICKSEARCH_CSS, self.get_items, query='document',
			get_progress=self.get_progress if with_progress else None,
		)
		self.addCleanup(dialog.close)
		dialog.show()
		self.app.processEvents()
		return dialog

	def _read_dialog(self, dialog: Quicksearch) -> dict[str, object]:
		self.get_items.reset_mock()
		self.get_progress.reset_mock()
		with patch.object(QApplication, 'activeModalWidget', return_value=None):
			result = AutomationActions(_WindowWithDialog(dialog), None).get_dialog()
		self.get_items.assert_not_called()
		self.get_progress.assert_not_called()
		return result
