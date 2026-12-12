"""Qt tests for the scripting API's read-only dialog readouts."""

import json
from unittest import TestCase
from unittest.mock import patch

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QStandardItem, QStandardItemModel
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import (
	QApplication, QDialog, QDialogButtonBox, QLabel, QLineEdit, QListView,
	QMessageBox, QProgressDialog, QTableView, QWidget,
)

from fman import QuicksearchItem
from fman.impl.overlay import Overlay
from fman.impl.quicksearch import Quicksearch
from fman.impl.prompt_popup import Prompt
from fman.impl.text_input_popup import TextInputPrompt
from fman.impl.in_window_dialog import exec_in_window
from fman.impl.scripting.automation import AutomationActions
from fman.impl.widgets import MessageBox
from fman.localization import translate
from fman.localization_keys import PROMPT_CANCEL, PROMPT_OK
from fman_unittest.impl.scripting_automation_test import _Window


_QUICKSEARCH_CSS = {
	'border-top-width_px': 0,
	'border-bottom-width_px': 0,
	'padding-top_px': 0,
	'padding-left_px': 0,
	'padding-right_px': 0,
	'title': {
		'font-size_pts': 11,
		'color': QColor('#fff'),
		'highlight': {'color': QColor('#f00'), 'bold': True},
	},
	'hint': {'font-size_pts': 9, 'color': QColor('#aaa')},
	'description': {'font-size_pts': 9, 'color': QColor('#aaa')},
}


class ScriptingDialogTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def test_get_dialog_returns_none_without_an_active_modal_widget(self):
		actions = AutomationActions(_Window(), None)
		with patch('fman.impl.scripting.automation.QApplication.activeModalWidget',
				return_value=None):
			self.assertIsNone(actions.get_dialog())

	def test_get_dialog_returns_open_embedded_dialog(self):
		dialog = QDialog()
		dialog.setWindowTitle('Quicksearch')
		actions = AutomationActions(_WindowWithDialog(dialog), None)
		with patch('fman.impl.scripting.automation.QApplication.activeModalWidget',
				return_value=None):
			self.assertEqual({
				'type': 'QDialog',
				'title': 'Quicksearch',
				'text': '',
				'buttons': [],
			}, actions.get_dialog())

	def test_get_dialog_reports_quicksearch_text_and_font_sizes(self):
		parent = QWidget()
		parent.resize(900, 700)
		self.addCleanup(parent.close)
		previous_style_sheet = self.app.styleSheet()
		self.addCleanup(self.app.setStyleSheet, previous_style_sheet)
		self.app.setStyleSheet(
			'* { font-size: 20pt; } Quicksearch QLineEdit { font-size: 16pt; }')
		dialog = Quicksearch(
			parent, _StubApp(), _QUICKSEARCH_CSS,
			lambda _query: [QuicksearchItem(
				object(), title='Blue 雪', hint='B', description='Café folder')],
			query='search text',
			title='Command Palette', alt_accept=True)
		self.addCleanup(dialog.close)
		dialog.show()
		self.app.processEvents()
		footer = dialog.findChild(QLabel, 'footer')
		actions = AutomationActions(_WindowWithDialog(dialog), None)
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		):
			result = actions.get_dialog()
		self.assertEqual('Quicksearch', result['type'])
		self.assertEqual('Command Palette', result['title'])
		self.assertEqual('search text', result['value'])
		self.assertEqual(footer.text(), result['text'])
		self.assertEqual([{
			'title': 'Blue 雪', 'hint': 'B', 'description': 'Café folder',
		}], result['items'])
		self.assertEqual(0, result['current_index'])
		self.assertEqual(
			{'title': 18.0, 'value': 16.0, 'footer': 14.0},
			result['font_sizes'])

	def test_get_dialog_reports_quicksearch_rows_and_highlight_without_accepting(self):
		parent = QWidget()
		parent.resize(900, 700)
		parent.show()
		self.addCleanup(parent.close)
		items = [
			QuicksearchItem(object(), title='Blue 雪', hint='B',
				description='Café folder'),
			QuicksearchItem(object(), title='Green', hint='G',
				description='Other folder'),
		]
		dialog = Quicksearch(
			parent, _StubApp(), _QUICKSEARCH_CSS, lambda _query: items)
		self.addCleanup(dialog.close)
		dialog.show()
		self.app.processEvents()
		actions = AutomationActions(_WindowWithDialog(dialog), None)
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		):
			result = actions.get_dialog()
		self.assertEqual('', result['title'])
		self.assertEqual('', result['text'])
		self.assertEqual('', result['value'])
		self.assertEqual([
			{'title': 'Blue 雪', 'hint': 'B', 'description': 'Café folder'},
			{'title': 'Green', 'hint': 'G', 'description': 'Other folder'},
		], result['items'])
		self.assertEqual(0, result['current_index'])
		self.assertTrue(dialog.isVisible())
		self.assertIsNone(dialog.get_result())
		self.assertEqual(0, dialog.result())
		self.assertNotIn('object at', json.dumps(result, ensure_ascii=False))

		QTest.keyClick(dialog._query, Qt.Key_Down)
		self.app.processEvents()
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		):
			self.assertEqual(1, actions.get_dialog()['current_index'])

	def test_get_dialog_reports_filtered_quicksearch_rows_and_no_matches(self):
		parent = QWidget()
		parent.resize(900, 700)
		parent.show()
		self.addCleanup(parent.close)
		items = [
			QuicksearchItem('blue', title='Blue folder'),
			QuicksearchItem('red', title='Red folder'),
		]
		dialog = Quicksearch(parent, _StubApp(), _QUICKSEARCH_CSS,
			lambda query: [
				item for item in items if query.lower() in item.title.lower()])
		self.addCleanup(dialog.close)
		dialog.show()
		self.app.processEvents()
		dialog._query.setText('blue')
		self.app.processEvents()
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		):
			result = AutomationActions(_WindowWithDialog(dialog), None).get_dialog()
		self.assertEqual('blue', result['value'])
		self.assertEqual([{
			'title': 'Blue folder', 'hint': '', 'description': '',
		}], result['items'])
		self.assertEqual(0, result['current_index'])

		dialog._query.setText('missing')
		self.app.processEvents()
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		):
			result = AutomationActions(_WindowWithDialog(dialog), None).get_dialog()
		self.assertEqual([], result['items'])
		self.assertIsNone(result['current_index'])

	def test_get_dialog_reports_rows_with_an_invalid_or_absent_highlight(self):
		parent = QWidget()
		parent.resize(900, 700)
		parent.show()
		self.addCleanup(parent.close)
		items = [QuicksearchItem(str(index), title=str(index))
			for index in range(10)]
		dialog = Quicksearch(
			parent, _StubApp(), _QUICKSEARCH_CSS, lambda _query: items)
		self.addCleanup(dialog.close)
		dialog.show()
		self.app.processEvents()
		view = dialog.findChild(QListView)
		view.setMaximumHeight(1)
		view.setCurrentIndex(view.model().index(100, 0))
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		):
			result = AutomationActions(_WindowWithDialog(dialog), None).get_dialog()
		self.assertEqual(10, len(result['items']))
		self.assertIsNone(result['current_index'])
		view.setCurrentIndex(view.model().index(-1, 0))
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		):
			result = AutomationActions(_WindowWithDialog(dialog), None).get_dialog()
		self.assertEqual(10, len(result['items']))
		self.assertIsNone(result['current_index'])

	def test_embedded_text_input_accepts_automation_text_and_reports_value(self):
		results = self._run_embedded_text_input('', 'validation comment 2987')
		self.assertEqual('', results['before']['value'])
		self.assertEqual('validation comment 2987', results['after']['value'])
		self.assertEqual('validation comment 2987', results['value'])
		self.assertEqual(QDialog.Accepted, results['result'])

	def test_embedded_text_input_replaces_selection_with_unicode_and_newline(self):
		results = self._run_embedded_text_input(
			'old comment', '雪 café', second_line='second line')
		self.assertEqual('old comment', results['before']['value'])
		self.assertEqual('雪 café', results['after']['value'])
		self.assertEqual('雪 café\nsecond line', results['final']['value'])
		self.assertEqual('雪 café\nsecond line', results['value'])
		self.assertEqual(QDialog.Accepted, results['result'])

	def test_embedded_text_input_readout_includes_title_text_and_buttons(self):
		window = _DialogWindow()
		window.resize(900, 700)
		window.show()
		self.addCleanup(window.close)
		dialog = TextInputPrompt(window, 'Comment\nFor visible.txt', '')
		window.dialog = dialog
		self.addCleanup(dialog.close)
		results = {}
		detail = dialog.findChild(QLabel, 'detail')
		footer = dialog.findChild(QLabel, 'footer')
		actions = AutomationActions(window, None)
		def inspect_and_cancel():
			results.update(actions.get_dialog())
			actions.send_keys(['Escape'])
		QTimer.singleShot(0, inspect_and_cancel)
		exec_in_window(dialog, window)
		self.assertEqual('TextInputPrompt', results['type'])
		self.assertEqual('Comment\nFor visible.txt', results['title'])
		self.assertEqual(detail.text() + '\n' + footer.text(), results['text'])
		self.assertEqual('', results['value'])
		self.assertEqual([
			translate(PROMPT_OK), translate(PROMPT_CANCEL),
		], results['buttons'])
		self.assertEqual(
			{'title', 'value', 'detail', 'footer'}, results['font_sizes'].keys())
		self.assertEqual(QDialog.Rejected, dialog.result())

	def _run_embedded_text_input(self, default, entered, second_line=None):
		window = _DialogWindow()
		window.resize(900, 700)
		window.show()
		self.addCleanup(window.close)
		dialog = TextInputPrompt(window, 'Comment for visible.txt', default)
		window.dialog = dialog
		self.addCleanup(dialog.close)
		actions = AutomationActions(window, None)
		results = {}

		def inspect_final():
			self.app.processEvents()
			results['final'] = actions.get_dialog()
			results['value'] = dialog.textValue()
			actions.send_keys(['Return'])

		def type_second_line():
			self.app.processEvents()
			actions.send_keys(['Shift+Return'])
			actions.type_text(second_line)
			QTimer.singleShot(0, inspect_final)

		def inspect_entered():
			self.app.processEvents()
			results['after'] = actions.get_dialog()
			if second_line is not None:
				QTimer.singleShot(0, type_second_line)
			else:
				results['final'] = results['after']
				results['value'] = dialog.textValue()
				actions.send_keys(['Return'])

		def type_first_line():
			results['before'] = actions.get_dialog()
			actions.type_text(entered)
			QTimer.singleShot(0, inspect_entered)

		QTimer.singleShot(0, type_first_line)
		exec_in_window(dialog, window)
		results['result'] = dialog.result()
		return results

	def test_get_dialog_reports_no_font_size_for_hidden_quicksearch_header(self):
		parent = QWidget()
		self.addCleanup(parent.close)
		dialog = Quicksearch(
			parent, _StubApp(), {}, lambda _query: [], query='search text',
			title='')
		self.addCleanup(dialog.close)
		dialog.show()
		self.app.processEvents()
		actions = AutomationActions(_WindowWithDialog(dialog), None)
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		):
			result = actions.get_dialog()
		self.assertIsNone(result['font_sizes']['title'])

	def test_get_dialog_returns_prompt_message_value_and_buttons(self):
		parent = QWidget()
		self.addCleanup(parent.close)
		prompt = _make_prompt(parent, 'Copy "folder" to\nC:/target', 'folder')
		self.addCleanup(prompt.close)
		buttons = prompt.findChild(QDialogButtonBox, 'buttons')
		header = prompt.findChild(QLabel, 'header')
		value = prompt.focusProxy()
		detail = prompt.findChild(QLabel, 'detail')
		for widget in (header, value, detail):
			widget.ensurePolished()
		actions = AutomationActions(_WindowWithDialog(prompt), None)
		with patch('fman.impl.scripting.automation.QApplication.activeModalWidget',
				return_value=None):
			self.assertEqual({
				'type': 'Prompt',
			'title': 'Quicksearch',
				'text': 'Copy "folder" to\nC:/target',
				'value': 'folder',
				'buttons': [button.text() for button in buttons.buttons()],
				'font_sizes': {
					'title': header.font().pointSizeF(),
					'value': value.font().pointSizeF(),
					'detail': detail.font().pointSizeF(),
				},
			}, actions.get_dialog())

	def test_get_dialog_reports_inline_rename_editor(self):
		window = QWidget()
		view = QTableView(window)
		model = QStandardItemModel(1, 1, view)
		model.setItem(0, 0, QStandardItem('original.txt'))
		view.setModel(model)
		window.show()
		view.show()
		self.addCleanup(window.close)
		index = model.index(0, 0)
		view.setCurrentIndex(index)
		view.edit(index)
		self.app.processEvents()
		editors = [editor for editor in view.viewport().findChildren(QLineEdit)
			if editor.isVisible()]
		self.assertTrue(editors)
		editors[0].setText('renamed')
		actions = AutomationActions(window, None)
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		), patch.object(
			window, 'get_open_dialog', return_value=None, create=True,
		):
			result = actions.get_dialog()
		self.assertEqual({
			'type': 'RenameEditor', 'title': '', 'text': 'original.txt',
			'value': 'renamed', 'buttons': [],
			'font_sizes': {'value': editors[0].font().pointSizeF()},
		}, result)

	def test_get_dialog_returns_none_without_inline_rename_editor(self):
		window = QWidget()
		view = QTableView(window)
		view.setModel(QStandardItemModel(1, 1, view))
		window.show()
		self.addCleanup(window.close)
		actions = AutomationActions(window, None)
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		), patch.object(
			window, 'get_open_dialog', return_value=None, create=True,
		):
			self.assertIsNone(actions.get_dialog())

	def test_get_dialog_does_not_expose_password_prompt_value(self):
		parent = QWidget()
		self.addCleanup(parent.close)
		prompt = _make_prompt(parent, 'Password', 'secret', password=True)
		self.addCleanup(prompt.close)
		actions = AutomationActions(_WindowWithDialog(prompt), None)
		with patch('fman.impl.scripting.automation.QApplication.activeModalWidget',
				return_value=None):
			result = actions.get_dialog()
		self.assertIsNone(result['value'])
		self.assertIsNone(result['font_sizes']['detail'])
		self.assertNotIn('secret', str(result))

	def test_get_dialog_returns_message_box_details(self):
		parent = QWidget()
		dialog = MessageBox(parent)
		dialog.setWindowTitle('Confirm deletion')
		dialog.setText('Move this file to the Recycle Bin?')
		dialog.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
		actions = AutomationActions(_Window(), None)
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=dialog,
		):
			self.assertEqual({
				'type': 'MessageBox',
				'title': 'Confirm deletion',
				'text': 'Move this file to the Recycle Bin?',
				'buttons': ['&Yes', '&No'],
			}, actions.get_dialog())

	def test_get_dialog_returns_visible_progress_dialog_details(self):
		dialog = QProgressDialog('Downloading component...', '', 0, 100)
		dialog.setWindowTitle('Downloading video player component (one-time)...')
		dialog.setValue(40)
		dialog.show()
		self.addCleanup(dialog.close)
		actions = AutomationActions(_Window(), None)
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		), patch.object(_Window, 'get_open_dialog', return_value=None):
			self.assertEqual({
				'type': 'QProgressDialog',
				'title': 'Downloading video player component (one-time)...',
				'text': 'Downloading component...',
				'buttons': [],
				'progress': {'value': 40, 'maximum': 100},
			}, actions.get_dialog())

	def test_get_dialog_ignores_hidden_progress_dialog(self):
		dialog = QProgressDialog('Downloading component...', '', 0, 100)
		dialog.hide()
		self.addCleanup(dialog.close)
		actions = AutomationActions(_Window(), None)
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		), patch.object(_Window, 'get_open_dialog', return_value=None):
			self.assertIsNone(actions.get_dialog())

	def test_get_dialog_reports_visible_tutorial_overlay(self):
		window = QWidget()
		window.resize(400, 300)
		window.show()
		self.addCleanup(window.close)
		overlay = Overlay(window, '<b>Welcome</b><br>Take a tour', [
			('&No thanks', lambda: None), ('&Yes', lambda: None),
		])
		overlay.show()
		self.addCleanup(overlay.close)
		self.app.processEvents()
		actions = AutomationActions(window, None)
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		), patch.object(window, 'get_open_dialog', return_value=None, create=True):
			self.assertEqual({
				'type': 'Overlay', 'title': '', 'text': 'Welcome\nTake a tour',
				'buttons': ['No thanks', 'Yes'],
			}, actions.get_dialog())

	def test_get_dialog_ignores_hidden_tutorial_overlay(self):
		window = QWidget()
		self.addCleanup(window.close)
		overlay = Overlay(window, '<b>Welcome</b>', [('&No', lambda: None)])
		self.addCleanup(overlay.close)
		actions = AutomationActions(window, None)
		with patch(
			'fman.impl.scripting.automation.QApplication.activeModalWidget',
			return_value=None,
		), patch.object(window, 'get_open_dialog', return_value=None, create=True):
			self.assertIsNone(actions.get_dialog())


class _WindowWithDialog(_Window):
	def __init__(self, dialog):
		self._dialog = dialog
	def get_open_dialog(self):
		return self._dialog


class _DialogWindow(QWidget):
	def get_open_dialog(self):
		return getattr(self, 'dialog', None)


def _make_prompt(parent, message, default='', password=False):
	css = {
		'border-top-width_px': 0, 'border-bottom-width_px': 1,
		'padding-top_px': 5, 'padding-left_px': 7, 'padding-right_px': 7,
		'title': {'font-size_pts': 11, 'color': QColor('#fff'),
			'highlight': {'color': QColor('#f00'), 'bold': False}},
		'hint': {'font-size_pts': 9, 'color': QColor('#aaa')},
		'description': {'font-size_pts': 9, 'color': QColor('#aaa')},
	}
	return Prompt(parent, _StubApp(), css, message, default, password=password)


class _StubApp:
	def exit(self, _code):
		pass
