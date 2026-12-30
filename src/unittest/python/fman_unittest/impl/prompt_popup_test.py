"""Tests for live completion loading and destination prompts."""

from fman.impl.prompt_suggestions import PromptSuggestions
from fman.impl.prompt_popup import Prompt
from fman.impl.frameless_dialog import text_width_cap, text_width_floor
from fman.localization import translate
from fman.localization_keys import PROMPT_CANCEL, PROMPT_OK
from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt5.QtGui import QColor, QMouseEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import (
	QApplication, QDialog, QDialogButtonBox, QWidget, QLineEdit, QStyle
)
from PyQt5.QtWidgets import QLabel, QStyleFactory, QStyleOptionFrame
from fman.impl.view import ProxyStyle
from threading import Event, get_ident
from unittest import TestCase


class PromptSuggestionsTest(TestCase):
	@classmethod
	def setUpClass(cls):
		from PyQt5.QtWidgets import QApplication
		cls.app = QApplication.instance() or QApplication([])

	def _wait_for(self, predicate):
		for _ in range(400):
			QTest.qWait(5)
			if predicate():
				return
		self.fail('Timed out waiting for prompt suggestions')

	def test_stale_results_are_discarded(self):
		started, release = Event(), Event()
		results = []
		def complete(text):
			if text == 'old':
				started.set()
				release.wait(2)
			return [text]
		loader = PromptSuggestions(
			complete, lambda text, items: results.append((text, items))
		)
		loader.request('old')
		self._wait_for(started.is_set)
		loader.request('new')
		release.set()
		self._wait_for(lambda: results == [('new', ['new'])])

	def test_callback_error_yields_no_matches(self):
		results = []
		loader = PromptSuggestions(
			lambda _text: (_ for _ in ()).throw(ValueError('bad')),
			lambda text, items: results.append((text, items))
		)
		with self.assertLogs('fman.impl.prompt_suggestions', level='ERROR'):
			loader.request('x')
			self._wait_for(lambda: bool(results))
		self.assertEqual(('x', []), results[0])

	def test_calls_do_not_overlap_and_only_latest_pending_text_runs(self):
		started, release = Event(), Event()
		active, max_active, calls = [0], [0], []
		def complete(text):
			active[0] += 1
			max_active[0] = max(max_active[0], active[0])
			calls.append(text)
			if text == 'first':
				started.set()
				release.wait(2)
			active[0] -= 1
			return [text]
		loader = PromptSuggestions(complete, lambda _text, _items: None)
		loader.request('first')
		self._wait_for(started.is_set)
		loader.request('second')
		loader.request('latest')
		release.set()
		self._wait_for(lambda: calls == ['first', 'latest'])
		self.assertEqual(1, max_active[0])

	def test_close_waits_for_running_completion_then_stops_worker(self):
		started, release = Event(), Event()
		results = []
		def complete(text):
			started.set()
			release.wait(2)
			return [text]
		loader = PromptSuggestions(
			complete, lambda text, items: results.append((text, items))
		)
		loader.request('x')
		self._wait_for(started.is_set)
		loader.close()
		release.set()
		self._wait_for(lambda: not loader._worker.is_alive())
		self.assertEqual([], results)
	def test_results_are_delivered_on_gui_thread(self):
		threads = []
		loader = PromptSuggestions(
			lambda _text: [], lambda _text, _items: threads.append(get_ident())
		)
		loader.request('x')
		self._wait_for(lambda: bool(threads))
		self.assertEqual(get_ident(), threads[0])


class PromptPopupTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])
		cls.css = {
			'border-top-width_px': 0, 'border-bottom-width_px': 1,
			'padding-top_px': 5, 'padding-left_px': 7, 'padding-right_px': 7,
			'title': {'font-size_pts': 11, 'color': QColor('#fff'),
				'highlight': {'color': QColor('#f00'), 'bold': False}},
			'hint': {'font-size_pts': 9, 'color': QColor('#aaa')},
			'description': {'font-size_pts': 9, 'color': QColor('#aaa')},
		}

	def setUp(self):
		self.parent = QWidget()
		self.parent.resize(1000, 700)
		self.parent.show()
		self.prompt = Prompt(
			self.parent, _StubApp(), self.css, 'Destination:', 'typed',
			get_completions=lambda text: ['alpha/', 'beta/']
		)
		self.addCleanup(self.prompt.close)
	def _apply_default_stylesheet(self):
		from pathlib import Path
		from fman.impl.themes import DEFAULT_TOKENS, substitute
		previous_style_sheet = self.app.styleSheet()
		self.addCleanup(self.app.setStyleSheet, previous_style_sheet)
		style_sheet = Path('src/main/resources/base/styles.qss').read_text()
		self.app.setStyleSheet(substitute(style_sheet, DEFAULT_TOKENS))

	def test_closing_prompt_stops_suggestion_worker(self):
		worker = self.prompt._suggestions._worker
		self.prompt.reject()
		for _ in range(400):
			QTest.qWait(5)
			if not worker.is_alive():
				break
		self.assertFalse(worker.is_alive())
	def test_message_is_header_and_enter_accepts_exact_field_text(self):
		self.prompt._query.setText('exact destination')
		self.prompt._on_return_pressed()
		self.assertEqual(('exact destination', None), self.prompt.get_result())
	def test_two_line_message_has_title_and_detail_and_keeps_full_label_text(self):
		prompt = Prompt(self.parent, _StubApp(), self.css, 'Copy file to\nC:/target')
		self.assertEqual('Copy file to', prompt._header.text())
		self.assertEqual('C:/target', prompt.findChild(QLabel, 'detail').text())
		self.assertEqual('Copy file to\nC:/target', prompt.labelText())
		prompt.close()
	def test_one_line_message_has_no_detail_label(self):
		prompt = Prompt(self.parent, _StubApp(), self.css, 'Destination:')
		self.assertIsNone(prompt.findChild(QLabel, 'detail'))
		self.assertEqual('Destination:', prompt.labelText())
		prompt.close()
	def test_has_ok_and_cancel_buttons(self):
		buttons = self.prompt.findChild(QDialogButtonBox, 'buttons')
		self.assertIsNotNone(buttons)
		self.assertEqual(
			{QDialogButtonBox.Ok, QDialogButtonBox.Cancel},
			{buttons.standardButton(button) for button in buttons.buttons()}
		)
		self.assertEqual(
			translate(PROMPT_OK), buttons.button(QDialogButtonBox.Ok).text()
		)
		self.assertEqual(
			translate(PROMPT_CANCEL),
			buttons.button(QDialogButtonBox.Cancel).text()
		)
	def test_ok_button_accepts_exact_field_text(self):
		self.prompt._query.setText('exact destination')
		self.prompt.findChild(
			QDialogButtonBox, 'buttons'
		).button(QDialogButtonBox.Ok).click()
		self.assertEqual(('exact destination', None), self.prompt.get_result())
		self.assertEqual(QDialog.Accepted, self.prompt.result())
	def test_cancel_button_rejects(self):
		self.prompt.findChild(
			QDialogButtonBox, 'buttons'
		).button(QDialogButtonBox.Cancel).click()
		self.assertIsNone(self.prompt.get_result())
		self.assertEqual(QDialog.Rejected, self.prompt.result())
	def test_buttons_take_no_focus_and_are_not_default(self):
		buttons = self.prompt.findChild(QDialogButtonBox, 'buttons')
		for button in buttons.buttons():
			self.assertEqual(Qt.NoFocus, button.focusPolicy())
			self.assertFalse(button.autoDefault())
			self.assertFalse(button.isDefault())
	def test_popup_height_includes_buttons(self):
		self.assertGreaterEqual(
			self.prompt.height(), self.prompt.layout().sizeHint().height()
		)
		self.prompt.show()
		QTest.qWait(10)
		buttons = self.prompt.findChild(QDialogButtonBox, 'buttons')
		self.assertTrue(self.prompt.rect().contains(buttons.geometry()))
	def test_describe_changes_prompt_fits_after_show_and_grip_resize(self):
		self._apply_default_stylesheet()
		self.parent.resize(1200, 700)
		prompt = Prompt(
			self.parent, _StubApp(), self.css,
			'Describe changes for 2 files. Your description, file names, '
			'sizes, dates and pane folder names go to the fman AI service.'
		)
		self.addCleanup(prompt.close)
		prompt.show()
		self.app.processEvents()
		compact_width, compact_height = prompt.width(), prompt.height()
		self.assertLess(compact_width, self.parent.width() * 3 // 4)
		margins = prompt.layout().contentsMargins()
		self.assertLessEqual(
			compact_width, text_width_cap(prompt) + margins.left() + margins.right()
		)
		self.assertLess(
			prompt._header.width(),
			prompt._header.fontMetrics().horizontalAdvance(prompt.labelText())
		)
		self._assert_wrapped_prompt_fits(prompt)

		grip = prompt._right_grip
		start = grip.rect().center()
		delta = QPoint(250, 0)
		end = grip.mapToGlobal(start) + delta
		QTest.mousePress(grip, Qt.LeftButton, pos=start)
		move = QMouseEvent(
			QEvent.MouseMove, QPointF(start + delta), QPointF(end), Qt.NoButton,
			Qt.LeftButton, Qt.NoModifier
		)
		self.app.sendEvent(grip, move)
		QTest.mouseRelease(grip, Qt.LeftButton, pos=grip.mapFromGlobal(end))
		self.app.processEvents()
		self.assertGreater(prompt.width(), compact_width)
		self.assertLess(prompt.height(), compact_height)
		self._assert_wrapped_prompt_fits(prompt)
	def _assert_wrapped_prompt_fits(self, prompt):
		header = prompt._header
		self.assertTrue(header.wordWrap())
		self.assertGreaterEqual(header.height(), header.heightForWidth(header.width()))
		for widget in (header, prompt._query, prompt._buttons):
			rect = widget.rect().translated(widget.mapTo(prompt, QPoint()))
			self.assertTrue(prompt.rect().contains(rect), widget.objectName())
	def test_short_title_keeps_the_prompt_width_floor(self):
		prompt = self.prompt
		prompt.show()
		self.app.processEvents()
		margins = prompt.layout().contentsMargins()
		self.assertEqual(
			text_width_floor(prompt) + margins.left() + margins.right(), prompt.width()
		)
	def test_title_is_larger_than_input_and_path_is_smaller(self):
		previous_style_sheet = self.app.styleSheet()
		self.addCleanup(self.app.setStyleSheet, previous_style_sheet)
		self.app.setStyleSheet('* { font-size: 20pt; }')
		prompt = Prompt(
			self.parent, _StubApp(), self.css, 'Move "x" to\nC:/target'
		)
		self.addCleanup(prompt.close)
		prompt._header.ensurePolished()
		prompt._query.ensurePolished()
		detail = prompt.findChild(QLabel, 'detail')
		detail.ensurePolished()
		input_size = prompt._query.font().pointSizeF()
		self.assertEqual(input_size + 2, prompt._header.font().pointSizeF())
		self.assertEqual(input_size - 2, detail.font().pointSizeF())
	def test_title_path_and_input_text_share_a_left_edge(self):
		self._apply_default_stylesheet()
		style = ProxyStyle(QStyleFactory.create('Fusion'))
		style.setParent(self.parent)
		self.parent.setStyle(style)
		prompt = Prompt(
			self.parent, _StubApp(), self.css,
			'Move "visible.txt" to\nC:/target', 'visible.txt'
		)
		self.addCleanup(prompt.close)
		prompt.show()
		query = prompt._query
		option = QStyleOptionFrame()
		query.initStyleOption(option)
		input_text_left = (
			query.mapTo(
				prompt,
				query.style().subElementRect(
					QStyle.SE_LineEditContents, option, query
				).topLeft()
			).x() + query.textMargins().left() + 2
		)
		for label in (prompt._header, prompt._detail):
			self.assertIn('padding: 0px;', label.styleSheet())
			label_text_left = label.mapTo(
				prompt, label.contentsRect().topLeft()
			).x()
			self.assertEqual(input_text_left, label_text_left)
	def test_title_has_space_before_path(self):
		self._apply_default_stylesheet()
		prompt = Prompt(
			self.parent, _StubApp(), self.css, 'Move "x" to\nC:/target'
		)
		self.addCleanup(prompt.close)
		prompt.show()
		header = prompt._header
		detail = prompt.findChild(QLabel, 'detail')
		space = (
			detail.mapTo(prompt, detail.contentsRect().topLeft()).y()
			- header.mapTo(prompt, header.contentsRect().bottomLeft()).y() - 1
		)
		self.assertGreaterEqual(space, 6)
	def test_prompt_uses_frameless_style_margins(self):
		self.assertTrue(self.prompt.property('frameless'))
		margins = self.prompt.layout().contentsMargins()
		style = self.prompt.style()
		expected = tuple(style.pixelMetric(metric, None, self.prompt) for metric in (
			QStyle.PM_LayoutLeftMargin, QStyle.PM_LayoutTopMargin,
			QStyle.PM_LayoutRightMargin, QStyle.PM_LayoutBottomMargin
		))
		self.assertEqual(
			expected,
			(
				margins.left(), margins.top(), margins.right(), margins.bottom()
			),
		)
		self.assertTrue(all(margin > 0 for margin in expected))
	def test_prompt_list_uses_message_box_width_floor(self):
		self.assertEqual(
			text_width_floor(self.prompt), self.prompt._items.minimumWidth()
		)
		palette_width = self.prompt.fontMetrics().height() * 40
		self.assertLess(self.prompt._items.minimumWidth(), palette_width)
	def test_buttons_are_inside_prompt_frame(self):
		self.prompt.adjustSize()
		buttons = self.prompt.findChild(QDialogButtonBox, 'buttons')
		self.assertGreater(self.prompt.layout().contentsMargins().bottom(), 0)
		self.assertLess(buttons.geometry().bottom(), self.prompt.height() - 1)

	def test_down_selects_a_suggestion_and_updates_text_and_click_does_not_accept(self):
		self.prompt._set_suggestions('typed', ['alpha/', 'beta/'])
		self.prompt._on_key_pressed(_KeyEvent(Qt.Key_Down))
		self.assertEqual('alpha/', self.prompt._query.text())
		self.prompt._set_suggestions('alpha/', ['alpha/', 'beta/'])
		self.prompt._on_item_clicked(self.prompt._items.model().index(1, 0))
		self.assertEqual('beta/', self.prompt._query.text())
		self.assertIsNone(self.prompt.get_result())

	def test_password_and_no_completion_prompt(self):
		password = Prompt(self.parent, _StubApp(), self.css, 'Password', password=True)
		self.assertEqual(QLineEdit.Password, password._query.echoMode())
		self.assertEqual([], password._curr_items)

	def test_base_name_selection_is_applied_after_show_paint(self):
		prompt = Prompt(
			self.parent, _StubApp(), self.css, 'Rename', 'archive.tar.gz',
			selection_start=0, selection_end=7
		)
		prompt.show()
		for _ in range(5):
			QTest.qWait(5)
		self.assertEqual(
			(0, 7), (prompt._query.selectionStart(), len(prompt._query.selectedText()))
		)

	def test_whole_default_is_selected_without_selection_end(self):
		prompt = Prompt(
			self.parent, _StubApp(), self.css, 'New folder', 'v1.2'
		)
		prompt.show()
		for _ in range(5):
			QTest.qWait(5)
		self.assertEqual('v1.2', prompt._query.selectedText())
		QTest.keyClick(prompt._query, Qt.Key_Right)
		QTest.keyClicks(prompt._query, '-a')
		self.assertEqual('v1.2-a', prompt._query.text())


class _StubApp:
	def exit(self, _code):
		pass


class _KeyEvent:
	def __init__(self, key):
		self._key = key
	def key(self):
		return self._key
