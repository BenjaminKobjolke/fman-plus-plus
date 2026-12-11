"""Qt event tests for the scripting API's desktop automation actions."""

from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace

from PyQt5.QtCore import QEvent, QPoint, Qt, QTimer
from PyQt5.QtGui import QColor, QImage, QStandardItem, QStandardItemModel
from PyQt5.QtWidgets import (
	QApplication, QDialog, QDialogButtonBox, QHeaderView, QLabel, QLineEdit,
	QMenu, QMessageBox, QProgressDialog,
	QTableView, QWidget,
)

from fman.impl.overlay import Overlay
from fman.impl.quicksearch import Quicksearch
from fman.impl.prompt_popup import Prompt
from fman.impl.text_input_popup import TextInputPrompt
from fman.impl.in_window_dialog import exec_in_window
from fman.impl.scripting.automation import (
	AutomationActions, FileListHidden, UnknownFile, UnknownScreen, UnsafeDrag,
)
from fman.impl.scripting.clipboard_check import check_clipboard
from fman.impl.scripting.actions import InvalidPane
from fman.impl.util.qt.key_events import (
	parse_chord, post_chord, post_text,
)
from fman.impl.widgets import MessageBox
from fman.localization import translate
from fman.localization_keys import PROMPT_CANCEL, PROMPT_OK


class ScriptingAutomationTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def test_chords_and_text_are_posted_to_the_target(self):
		widget = _KeyCapture()
		widget.show()
		self.addCleanup(widget.close)
		post_chord(widget, 'Ctrl+P')
		post_text(widget, 'x')
		self.app.processEvents()
		self.assertEqual(
			[(QEvent.KeyPress, Qt.Key_P, '', int(Qt.ControlModifier)),
			 (QEvent.KeyRelease, Qt.Key_P, '', int(Qt.ControlModifier)),
			 (QEvent.KeyPress, Qt.Key_X, 'x', int(Qt.NoModifier)),
			 (QEvent.KeyRelease, Qt.Key_X, 'x', int(Qt.NoModifier))],
			widget.events)

	def test_clipboard_check_compares_actual_qt_text_without_mutating_it(self):
		clipboard = self.app.clipboard()
		saved = clipboard.mimeData()
		self.addCleanup(clipboard.setMimeData, saved)
		clipboard.setText(r'C:\fixture\folder')
		pane = _ClipboardPane('file://C:/fixture/folder', [])
		with patch('fman.impl.scripting.automation.get_pane', return_value=pane):
			result = AutomationActions(None, None).check_clipboard(1)
		self.assertEqual((1, 'file://C:/fixture/folder',
			'C:\\fixture\\folder', True, True, True), (
			result.pane, result.path, result.expected_text, result.matches,
			result.no_chosen_files, result.ok))
		self.assertEqual(r'C:\fixture\folder', clipboard.text())

	def test_clipboard_check_never_returns_mismatched_clipboard_text(self):
		clipboard = self.app.clipboard()
		self.addCleanup(clipboard.setMimeData, clipboard.mimeData())
		clipboard.setText('unrelated clipboard sentinel')
		result = check_clipboard(_ClipboardPane('file:///fixture', []), 0)
		self.assertFalse(result.matches)
		self.assertNotIn('unrelated clipboard sentinel', repr(result))
		clipboard.setText('')
		self.assertFalse(check_clipboard(
			_ClipboardPane('file:///fixture', []), 0).matches)

	def test_clipboard_check_uses_effective_chosen_files_and_slash_option(self):
		clipboard = self.app.clipboard()
		self.addCleanup(clipboard.setMimeData, clipboard.mimeData())
		pane = _ClipboardPane('file:///fixture/雪 folder', ['file:///fixture/item'])
		clipboard.setText('')
		result = check_clipboard(pane, 0, forward_slashes=True)
		self.assertEqual('/fixture/雪 folder', result.expected_text)
		self.assertFalse(result.no_chosen_files)
		self.assertFalse(result.ok)

	def test_clipboard_check_compares_non_file_urls_with_unicode_exactly(self):
		path = 'mtp://Virtual%20Phone/folder 雪'
		clipboard = self.app.clipboard()
		self.addCleanup(clipboard.setMimeData, clipboard.mimeData())
		clipboard.setText(path)
		result = check_clipboard(_ClipboardPane(path, []), 0)
		self.assertEqual(path, result.expected_text)
		self.assertTrue(result.ok)

	def test_clipboard_check_rejects_missing_pane_path(self):
		with self.assertRaisesRegex(ValueError, 'pane path'):
			check_clipboard(_ClipboardPane(None, []), 0)

	def test_modifier_is_held_across_chords_until_released(self):
		widget = _KeyCapture()
		widget.show()
		self.addCleanup(widget.close)
		actions = AutomationActions(widget, None)
		actions.key_down('Shift')
		actions.send_keys(['Down', 'Down'])
		actions.key_up('Shift')
		self.app.processEvents()
		self.assertEqual([
			(QEvent.KeyPress, Qt.Key_Shift, '', int(Qt.NoModifier)),
			(QEvent.KeyPress, Qt.Key_Down, '', int(Qt.ShiftModifier)),
			(QEvent.KeyRelease, Qt.Key_Down, '', int(Qt.ShiftModifier)),
			(QEvent.KeyPress, Qt.Key_Down, '', int(Qt.ShiftModifier)),
			(QEvent.KeyRelease, Qt.Key_Down, '', int(Qt.ShiftModifier)),
			(QEvent.KeyRelease, Qt.Key_Shift, '', int(Qt.NoModifier)),
		], widget.events)

	def test_releasing_modifier_preserves_other_held_modifiers(self):
		widget = _KeyCapture()
		widget.show()
		self.addCleanup(widget.close)
		actions = AutomationActions(widget, None)
		actions.key_down('Ctrl')
		actions.key_down('Shift')
		actions.key_up('Shift')
		self.app.processEvents()
		self.assertEqual(
			int(Qt.ControlModifier), widget.events[-1][3])

	def test_ordinary_chords_keep_their_own_modifiers(self):
		widget = _KeyCapture()
		widget.show()
		self.addCleanup(widget.close)
		post_chord(widget, 'Ctrl+P')
		self.app.processEvents()
		self.assertEqual([
			(QEvent.KeyPress, Qt.Key_P, '', int(Qt.ControlModifier)),
			(QEvent.KeyRelease, Qt.Key_P, '', int(Qt.ControlModifier)),
		], widget.events)

	def test_chord_parser_rejects_multiple_chords(self):
		with self.assertRaises(ValueError):
			parse_chord('Ctrl+A, Ctrl+B')

	def test_screenshot_returns_a_decodable_png_of_the_window(self):
		window = QWidget()
		window.setFixedSize(40, 30)
		window.show()
		self.addCleanup(window.close)
		data = AutomationActions(window, None).screenshot_png()
		self.assertTrue(data.startswith(b'\x89PNG\r\n\x1a\n'))
		image = QImage.fromData(data, 'PNG')
		self.assertFalse(image.isNull())
		self.assertEqual(window.grab().size(), image.size())

	def test_screenshot_paints_visible_progress_dialog_over_window(self):
		window, dialog = self._shown_progress_dialog_window()

		image = QImage.fromData(
			AutomationActions(window, None).screenshot_png(), 'PNG')

		self.assertEqual(window.grab().size(), image.size())
		dialog_point = window.mapFromGlobal(
			dialog.mapToGlobal(QPoint(10, 10)))
		self.assertNotEqual(
			QColor('red'), image.pixelColor(dialog_point))
		self.assertEqual(QColor('red'), image.pixelColor(295, 195))

	def test_screenshot_paints_progress_dialog_frame_on_windows(self):
		window, dialog = self._shown_progress_dialog_window()
		frame = QImage(dialog.frameGeometry().size(), QImage.Format_ARGB32)
		frame.fill(QColor('green'))

		with patch(
			'fman.impl.scripting.window_capture.QGuiApplication.platformName',
			return_value='windows',
		), patch(
			'fman.impl.scripting.window_capture.print_window_image',
			return_value=frame,
		):
			image = QImage.fromData(
				AutomationActions(window, None).screenshot_png(), 'PNG')

		frame_point = window.mapFromGlobal(
			dialog.frameGeometry().topLeft() + QPoint(1, 1))
		self.assertEqual(QColor('green'), image.pixelColor(frame_point))
		self.assertEqual(QColor('red'), image.pixelColor(295, 195))

	def test_screenshot_falls_back_to_client_grab_when_print_window_fails(self):
		window, dialog = self._shown_progress_dialog_window()

		with patch(
			'fman.impl.scripting.window_capture.QGuiApplication.platformName',
			return_value='windows',
		), patch(
			'fman.impl.scripting.window_capture.print_window_image',
			return_value=None,
		):
			image = QImage.fromData(
				AutomationActions(window, None).screenshot_png(), 'PNG')

		client_point = window.mapFromGlobal(
			dialog.mapToGlobal(QPoint(10, 10)))
		self.assertNotEqual(QColor('red'), image.pixelColor(client_point))

	def test_screenshot_does_not_paint_hidden_progress_dialog(self):
		window, dialog = self._shown_progress_dialog_window()
		dialog.hide()
		self.app.processEvents()

		image = QImage.fromData(
			AutomationActions(window, None).screenshot_png(), 'PNG')

		self.assertEqual(QColor('red'), image.pixelColor(30, 30))

	def _progress_dialog_window(self):
		window = QWidget()
		window.setFixedSize(300, 200)
		window.setAutoFillBackground(True)
		palette = window.palette()
		palette.setColor(window.backgroundRole(), QColor('red'))
		window.setPalette(palette)
		window.show()
		self.addCleanup(window.close)

		dialog = QProgressDialog(window)
		dialog.setAutoFillBackground(True)
		palette = dialog.palette()
		palette.setColor(dialog.backgroundRole(), QColor('blue'))
		dialog.setPalette(palette)
		dialog.setMinimumDuration(0)
		self.addCleanup(dialog.close)
		return window, dialog

	def _shown_progress_dialog_window(self):
		window, dialog = self._progress_dialog_window()
		dialog.show()
		dialog.move(20, 20)
		self.app.processEvents()
		return window, dialog

	def test_resize_window_resizes_and_reports_available_area(self):
		window = _ResizableWindow()
		window.resize(320, 240)
		window.show()
		self.addCleanup(window.close)
		result = AutomationActions(window, None).resize_window(640, 480)
		self.assertEqual((640, 480), (window.width(), window.height()))
		self.assertEqual((640, 480), (result.width, result.height))
		self.assertGreater(result.available_width, 0)
		self.assertGreater(result.available_height, 0)

	def test_resize_window_resizes_to_requested_size(self):
		window = _ResizableWindow()
		window.show()
		self.addCleanup(window.close)
		AutomationActions(window, None).resize_window(300, 200)
		self.assertEqual((300, 200), (window.width(), window.height()))

	def test_resize_window_moves_to_global_position(self):
		window = _ResizableWindow()
		window.show()
		self.addCleanup(window.close)
		AutomationActions(window, None).resize_window(300, 200, x=25, y=35)
		self.assertEqual(
			(25, 35), (window.frameGeometry().x(), window.frameGeometry().y()),
		)

	def test_resize_window_rejects_unknown_screen_with_screen_count(self):
		window = _ResizableWindow()
		window.resize(320, 240)
		with self.assertRaises(UnknownScreen) as caught:
			AutomationActions(window, None).resize_window(
				300, 200, screen=len(QApplication.screens()))
		self.assertEqual(
			len(QApplication.screens()), caught.exception.screen_count,
		)
		self.assertEqual((320, 240), (window.width(), window.height()))

	def test_resize_window_centers_on_selected_screen(self):
		window = _ResizableWindow()
		window.show()
		self.addCleanup(window.close)
		result = AutomationActions(window, None).resize_window(300, 200, screen=0)
		available = QApplication.screens()[0].availableGeometry()
		self.assertEqual(0, result.screen_index)
		self.assertEqual(
			(available.x() + (available.width() - 300) // 2,
			 available.y() + (available.height() - 200) // 2),
			(window.frameGeometry().x(), window.frameGeometry().y()),
		)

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
			parent, _StubApp(), {}, lambda _query: [], query='search text',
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
		self.assertEqual(
			{'title': 18.0, 'value': 16.0, 'footer': 14.0},
			result['font_sizes'])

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

	def test_visible_files_follow_the_model_display_order(self):
		model = _Rows(['file:///second', 'file:///first'])
		pane = _Pane(model)
		plugin_support = _PluginSupport(pane)
		actions = AutomationActions(_Window(), plugin_support)
		self.assertEqual(
			['file:///second', 'file:///first'], actions.get_visible_files(0))

	def test_get_viewer_returns_none_when_no_widget_is_mounted(self):
		pane = _Pane(_Rows([]))
		pane.get_mounted_widget = lambda: None
		actions = AutomationActions(_Window(), _PluginSupport(pane))
		self.assertIsNone(actions.get_viewer(0))

	def test_get_viewer_includes_optional_playback_state(self):
		pane = _Pane(_Rows([]))
		pane.get_mounted_widget = lambda: _MountedWidget(
			SimpleNamespace(
				loaded=True, paused=False, position=12.5, duration=30.0,
			))
		actions = AutomationActions(_Window(), _PluginSupport(pane))
		self.assertEqual({
			'type': '_MountedWidget',
			'playback': {
				'loaded': True, 'paused': False,
				'position': 12.5, 'duration': 30.0,
			},
		}, actions.get_viewer(0))

	def test_get_viewer_omits_playback_state_when_widget_has_no_method(self):
		pane = _Pane(_Rows([]))
		pane.get_mounted_widget = lambda: QWidget()
		actions = AutomationActions(_Window(), _PluginSupport(pane))
		self.assertEqual({'type': 'QWidget'}, actions.get_viewer(0))

	def test_click_at_posts_press_release_and_double_click_events(self):
		window = _MouseCapture()
		window.resize(40, 30)
		window.show()
		self.addCleanup(window.close)
		actions = AutomationActions(window, None)
		actions.click_at(5, 6, 'left', True)
		self.app.processEvents()
		self.assertEqual([
			QEvent.MouseButtonPress, QEvent.MouseButtonRelease,
			QEvent.MouseButtonDblClick, QEvent.MouseButtonRelease,
		], window.events)

	def test_hover_at_reports_tooltip_and_sends_mouse_move(self):
		window = _MouseCapture()
		window.resize(40, 30)
		window.setMouseTracking(True)
		window.setToolTip('full path')
		window.show()
		self.addCleanup(window.close)

		result = AutomationActions(window, None).hover_at(5, 6)

		self.assertEqual('full path', result['tooltip'])
		self.assertEqual('_MouseCapture', result['widget'])
		self.assertIn(QEvent.MouseMove, window.events)

	def test_hover_at_returns_none_when_widget_has_no_tooltip(self):
		window = _MouseCapture()
		window.resize(40, 30)
		window.show()
		self.addCleanup(window.close)

		self.assertIsNone(
			AutomationActions(window, None).hover_at(5, 6)['tooltip'])

	def test_hover_at_highlights_a_menu_action(self):
		menu = QMenu()
		self.addCleanup(menu.close)
		action = menu.addAction('parent folder')
		menu.popup(QPoint(100, 100))
		self.app.processEvents()
		point = menu.actionGeometry(action).center()

		AutomationActions(menu, None).hover_at(point.x(), point.y())

		self.assertIs(action, menu.activeAction())

	def test_drag_at_posts_press_moves_and_release(self):
		window = _MouseCapture()
		window.resize(40, 30)
		window.show()
		self.addCleanup(window.close)
		AutomationActions(window, None).drag_at(QPoint(5, 6), QPoint(25, 16))
		self.app.processEvents()
		self.assertEqual(QEvent.MouseButtonPress, window.events[0])
		self.assertGreaterEqual(window.events.count(QEvent.MouseMove), 1)
		self.assertTrue(all(
			event == QEvent.MouseMove for event in window.events[1:-1]))
		self.assertEqual(QEvent.MouseButtonRelease, window.events[-1])

	def test_drag_at_rejects_file_list_viewport(self):
		view = _table_view()
		view.show()
		self.addCleanup(view.close)
		point = view.viewport().rect().center()
		with self.assertRaises(UnsafeDrag):
			AutomationActions(view, None).drag_at(point, point + QPoint(10, 0))

	def test_drag_at_allows_column_header(self):
		view = _table_view()
		view.show()
		self.addCleanup(view.close)
		header = view.horizontalHeader()
		self.assertIsInstance(header, QHeaderView)
		header.resizeSection(0, 120)
		header_point = QPoint(
			header.sectionViewportPosition(0) + header.sectionSize(0) - 1,
			header.height() // 2,
		)
		start = header.mapTo(view, header_point)
		end = start + QPoint(-20, 0)
		initial_width = header.sectionSize(0)
		AutomationActions(view, None).drag_at(
			start, end)
		self.app.processEvents()
		self.assertLess(header.sectionSize(0), initial_width)

	def test_right_click_posts_context_menu_event(self):
		window = _MouseCapture()
		window.resize(40, 30)
		window.show()
		self.addCleanup(window.close)
		AutomationActions(window, None).click_at(5, 6, 'right')
		self.app.processEvents()
		self.assertEqual([QEvent.ContextMenu], window.events)

	def test_middle_click_posts_middle_button_press_and_release(self):
		window = self._click_capture('middle')
		self.assertEqual([
			(QEvent.MouseButtonPress, Qt.MiddleButton),
			(QEvent.MouseButtonRelease, Qt.MiddleButton),
		], window.buttons)

	def test_left_click_still_posts_left_button(self):
		window = self._click_capture('left')
		self.assertEqual([
			(QEvent.MouseButtonPress, Qt.LeftButton),
			(QEvent.MouseButtonRelease, Qt.LeftButton),
		], window.buttons)

	def _click_capture(self, button):
		window = _MouseCapture()
		window.resize(40, 30)
		window.show()
		self.addCleanup(window.close)
		AutomationActions(window, None).click_at(5, 6, button)
		self.app.processEvents()
		return window

	def test_invalid_pane_index_uses_shared_validation(self):
		pane = _Pane(_Rows([]))
		actions = AutomationActions(_Window(), _PluginSupport(pane))
		with self.assertRaises(InvalidPane):
			actions.get_visible_files(2)

	def test_click_file_rejects_invalid_model_index(self):
		model = _FindModel(_InvalidIndex())
		pane = _Pane(model)
		actions = AutomationActions(_Window(), _PluginSupport(pane))
		with self.assertRaises(UnknownFile):
			actions.click_file(0, 'file:///hidden')
		self.assertFalse(pane._widget.get_file_view().scrolled)

	def test_click_file_refuses_while_a_view_hides_the_file_list(self):
		pane = _Pane(_FindModel(_InvalidIndex()))
		pane.mounted = object()
		actions = AutomationActions(_Window(), _PluginSupport(pane))

		with self.assertRaises(FileListHidden):
			actions.click_file(0, 'file:///hidden')

		self.assertFalse(pane._widget.get_file_view().scrolled)


class _ResizableWindow(QWidget):
	def center_on_screen(self):
		pass


class _KeyCapture(QWidget):
	def __init__(self):
		super().__init__()
		self.events = []

	def event(self, event):
		if event.type() in (QEvent.KeyPress, QEvent.KeyRelease):
			self.events.append((
				event.type(), event.key(), event.text(), int(event.modifiers())))
			return True
		return super().event(event)


class _Rows:
	def __init__(self, urls):
		self.urls = urls

	def rowCount(self):
		return len(self.urls)

	def index(self, row, _column):
		return row

	def url(self, index):
		return self.urls[index]


class _View:
	def __init__(self, model):
		self._model = model
		self.scrolled = False

	def model(self):
		return self._model

	def scrollTo(self, _index):
		self.scrolled = True


class _FindModel:
	def __init__(self, index):
		self.index = index

	def find(self, _url):
		return self.index


class _InvalidIndex:
	@staticmethod
	def isValid():
		return False


class _ClipboardPane:
	def __init__(self, path, chosen_files):
		self._path = path
		self._chosen_files = chosen_files

	def get_path(self):
		return self._path

	def get_chosen_files(self):
		return self._chosen_files


class _Widget:
	def __init__(self, model):
		self._view = _View(model)

	def get_file_view(self):
		return self._view


class _MountedWidget:
	def __init__(self, state):
		self._state = state

	def playback_state(self):
		return self._state


class _Pane:
	def __init__(self, model):
		self._widget = _Widget(model)
		self.mounted = None

	def get_mounted_widget(self):
		return self.mounted


class _PluginSupport:
	def __init__(self, pane):
		self.pane = pane

	def get_panes(self):
		return [self.pane]

	def get_active_pane(self):
		return self.pane


class _Window:
	@staticmethod
	def focusWidget():
		return None
	@staticmethod
	def get_open_dialog():
		return None
	@staticmethod
	def findChildren(_widget_type):
		return []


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


class _MouseCapture(QWidget):
	def __init__(self):
		super().__init__()
		self.events = []
		self.buttons = []

	def event(self, event):
		if event.type() in (
			QEvent.MouseButtonPress, QEvent.MouseButtonRelease,
			QEvent.MouseButtonDblClick, QEvent.MouseMove, QEvent.ContextMenu,
		):
			self.events.append(event.type())
			if event.type() in (
				QEvent.MouseButtonPress, QEvent.MouseButtonRelease,
			):
				self.buttons.append((event.type(), event.button()))
			return True
		return super().event(event)


def _table_view():
	view = QTableView()
	model = QStandardItemModel(2, 2, view)
	view.setModel(model)
	return view
