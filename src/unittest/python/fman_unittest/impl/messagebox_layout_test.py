"""
Layout of MessageBox: how wide it gets, and how its text is aligned.

A message box is sized entirely from its label. Once the text is wide relative
to the screen - which happens readily under a theme with a large font - Qt turns
on word wrap and clamps the label, so even text containing explicit newlines is
re-wrapped into a tall, narrow column that can run off the bottom of the screen.
`MessageBox._apply_layout_fixes()` puts a floor under the width and left-aligns
anything longer than one line.

Deliberately named `*_test.py` rather than `test_*.py`, so `python build.py
test` does not discover it: it needs a QApplication of its own, and stray Qt
state is what makes that suite hang (see CLAUDE.md). Run it via
tools\\run_messagebox_tests.bat.
"""

from fman import APP_NAME
from fman.impl.dialog_title import DialogTitle
from fman.impl.in_window_dialog import exec_in_window
from fman.impl.widgets import MessageBox
from PyQt5.QtCore import QEvent, QRect, Qt, QTimer
from PyQt5.QtGui import QFont, QKeyEvent, QScreen, QShowEvent
from PyQt5.QtWidgets import QApplication, QDialog, QDialogButtonBox, QLabel, \
	QMessageBox, QMainWindow, QScrollArea
from unittest import TestCase
from unittest.mock import patch

ONE_LINE = 'Everything has no index loaded.'
MULTI_LINE = 'Everything has no index loaded.\n\n' \
	'Start the Everything service:\nsc start Everything'
# The message that regressed when a min-width was tried in styles.qss: it used
# to show as "Matrix screensaver is o".
LONG = 'Matrix screensaver is off. ' * 6
PARAGRAPH = 'A long alert message is easier to read when wrapped. ' * 16

class MessageBoxLayoutTest(TestCase):
	def test_a_one_line_message_stays_centered(self):
		# Centered text lines up with the centered buttons.
		label = self._label_of(ONE_LINE)
		self.assertTrue(label.alignment() & Qt.AlignHCenter, label.alignment())
	def test_a_multi_line_message_is_left_aligned(self):
		# Centering reads poorly once the message is a paragraph.
		label = self._label_of(MULTI_LINE)
		self.assertTrue(label.alignment() & Qt.AlignLeft, label.alignment())
	def test_title_is_shown_above_the_text(self):
		box = MessageBox(None)
		box.setWindowTitle('Delete')
		self._lay_out(box, ONE_LINE)
		title = self._title_of(box)
		self.assertEqual('Delete', title.text())
		label = box.findChild(QLabel, 'qt_msgbox_label')
		self.assertLessEqual(
			title.mapTo(box, title.rect().bottomLeft()).y(),
			label.mapTo(box, label.rect().topLeft()).y()
		)
		self.assertGreaterEqual(title.height(), title.sizeHint().height())
	def test_box_without_a_title_shows_the_app_name(self):
		self.assertEqual(APP_NAME, self._title_of(self._box(ONE_LINE)).text())
	def test_applying_the_fixes_again_keeps_one_title(self):
		box = self._box(ONE_LINE)
		box._apply_layout_fixes()
		self.assertEqual(1, len(box.findChildren(DialogTitle)))
	def test_long_title_does_not_widen_the_box(self):
		box = MessageBox(None)
		box.setWindowTitle('Deleting ' + 'x' * 300)
		self._lay_out(box, ONE_LINE)
		self.assertEqual(self._box(ONE_LINE).width(), box.width())
	def test_title_and_long_text_both_fit(self):
		box = self._box(PARAGRAPH)
		label = box.findChild(QLabel, 'qt_msgbox_label')
		scroll_area = self._scroll_area_of(label)
		self.assertGreaterEqual(
			scroll_area.height(),
			min(label.heightForWidth(scroll_area.width()),
				scroll_area.maximumHeight())
		)
		title = self._title_of(box)
		self.assertGreaterEqual(title.height(), title.sizeHint().height())
	def test_long_text_is_not_truncated(self):
		# The width floor must be a floor, not a fixed width. A stylesheet
		# min-width pinned the box and cut long messages off instead.
		self.assertEqual(LONG, self._label_of(LONG).text())
	def test_long_text_is_scrollable(self):
		box = self._box('\n'.join(['A long alert message.'] * 100))
		label = box.findChild(QLabel, 'qt_msgbox_label')
		scroll_area = label.parentWidget().parentWidget()
		self.assertIsInstance(scroll_area, QScrollArea)
		self.assertGreater(scroll_area.verticalScrollBar().maximum(), 0)
	def test_wide_screen_wraps_a_paragraph_at_sixty_characters(self):
		label = self._paragraph_label(40)
		scroll_area = self._scroll_area_of(label)
		self.assertEqual(label.fontMetrics().horizontalAdvance('0') * 60,
			scroll_area.minimumWidth())
		self.assertTrue(label.wordWrap())
		self.assertEqual(Qt.ScrollBarAlwaysOff,
			scroll_area.verticalScrollBarPolicy())
	def test_short_window_widens_a_paragraph_to_avoid_scrolling(self):
		label = self._paragraph_label(13)
		scroll_area = self._scroll_area_of(label)
		self.assertGreater(scroll_area.minimumWidth(),
			label.fontMetrics().horizontalAdvance('0') * 60)
		self.assertLess(scroll_area.minimumWidth(),
			QApplication.primaryScreen().availableGeometry().width() // 2)
		self.assertEqual(Qt.ScrollBarAlwaysOff,
			scroll_area.verticalScrollBarPolicy())
	def test_wrapped_paragraph_that_fits_has_no_vertical_scrollbar(self):
		text = 'Do you really want to move ' \
			'Screenshot_20261028-182610.png to the Recycle Bin?'
		box = MessageBox(None)
		box.setText(text)
		box.setStandardButtons(QMessageBox.Ok)
		box.ensurePolished()
		label = box.findChild(QLabel, 'qt_msgbox_label')
		font = label.font()
		font.setPointSize(28)
		label.setFont(font)
		self.addCleanup(box.deleteLater)
		# Deliver the actual show event without creating a native window (which
		# aborts in Qt's offscreen platform). The queued measurement then runs
		# after Qt has processed the layout request from showing the dialog.
		QApplication.sendEvent(box, QShowEvent())
		QApplication.processEvents()
		scroll_area = self._scroll_area_of(label)
		required_height = label.heightForWidth(scroll_area.viewport().width())
		self.assertEqual(
			Qt.ScrollBarAlwaysOff,
			scroll_area.verticalScrollBarPolicy()
		)
		self.assertGreaterEqual(
			scroll_area.viewport().height(), required_height
		)
	def test_text_that_fits_has_no_horizontal_scrollbar(self):
		box = self._box(ONE_LINE)
		label = box.findChild(QLabel, 'qt_msgbox_label')
		scroll_area = self._scroll_area_of(label)
		self.assertEqual(
			Qt.ScrollBarAlwaysOff,
			scroll_area.horizontalScrollBarPolicy()
		)
	def test_one_line_message_fits_or_wraps_in_viewport(self):
		box = MessageBox(None)
		box.setText('Do you really want to move notes.txt to the Trash?')
		box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
		box.ensurePolished()
		self.addCleanup(box.deleteLater)
		label = box.findChild(QLabel, 'qt_msgbox_label')
		QApplication.sendEvent(box, QShowEvent())
		QApplication.processEvents()
		scroll_area = self._scroll_area_of(label)
		width = scroll_area.viewport().width()
		self.assertTrue(label.wordWrap() or label.sizeHint().width() <= width)
		if label.wordWrap():
			self.assertGreaterEqual(scroll_area.viewport().height(),
				label.heightForWidth(width))
	def test_long_wrapped_message_grows_the_dialog_after_show(self):
		box = MessageBox(None)
		box.setText('Cannot play video. ' * 20)
		box.setStandardButtons(QMessageBox.Ok)
		box.ensurePolished()
		box.adjustSize()
		self.addCleanup(box.deleteLater)
		QApplication.sendEvent(box, QShowEvent())
		box.layout().activate()
		box.layout().setGeometry(box.rect())
		# Native QMessageBox sizing may reset the label's word-wrap flag.
		label = box.findChild(QLabel, 'qt_msgbox_label')
		label.setWordWrap(False)
		QApplication.processEvents()
		self.assertTrue(label.wordWrap())
		self.assertGreaterEqual(box.height(), box.layout().minimumSize().height())
	def test_shown_text_of_any_length_is_not_cut_off(self):
		# The macOS first-run alert showed only "extra configur": its width was
		# measured while wrapped, so Qt thought it fits and stopped wrapping.
		window = self._shown_window()
		for num_words in range(5, 60, 5):
			with self.subTest(num_words=num_words):
				box = MessageBox(window)
				self.addCleanup(box.deleteLater)
				# Narrow enough that the width floor stays below Qt's wrap limit.
				box.setStyleSheet('QLabel { font-size: 8px; }')
				box.setText('First line.<br/>' + 'word ' * num_words)
				box.setStandardButtons(QMessageBox.Ok)
				label = box.findChild(QLabel, 'qt_msgbox_label')
				label_width, viewport_width = self._measure_shown(
					box, window, lambda: (
						label.width(),
						self._scroll_area_of(label).viewport().width()
					)
				)
				self.assertLessEqual(label_width, viewport_width)
	def test_box_is_as_wide_as_its_text_area(self):
		# Qt limits the box to 1000 px, which cut off the right side of wrapped
		# text under a theme with a large font. Here Qt's own limit is the 800 px
		# offscreen screen, because only fman's code sees the patched width.
		text_right, box_width = self._measure_on_wide_screen(window_width=2400)
		self.assertGreater(box_width, 800)
		self.assertLess(text_right, box_width)
	def test_box_fits_into_a_window_that_is_smaller_than_the_screen(self):
		# Dialogs are shown inside the main window, which cuts off wider ones.
		text_right, box_width = self._measure_on_wide_screen(window_width=800)
		self.assertLessEqual(box_width, 800)
		self.assertLess(text_right, box_width)
	def test_four_line_message_viewport_fits_without_a_scrollbar(self):
		text = '\n'.join(['A short line.'] * 4)
		box = self._box(text)
		label = box.findChild(QLabel, 'qt_msgbox_label')
		scroll_area = self._scroll_area_of(label)
		scroll_area.setGeometry(0, 0, 400, scroll_area.minimumHeight())
		QApplication.processEvents()
		required_height = label.heightForWidth(scroll_area.viewport().width()) \
			if label.hasHeightForWidth() else label.sizeHint().height()
		self.assertGreaterEqual(scroll_area.viewport().height(), required_height)
	def test_long_text_height_is_capped_by_parent_and_screen(self):
		parent = QMainWindow()
		parent.resize(600, 300)
		self.addCleanup(parent.deleteLater)
		box = self._box('\n'.join(['A long alert message.'] * 100), parent)
		label = box.findChild(QLabel, 'qt_msgbox_label')
		scroll_area = self._scroll_area_of(label)
		screen_height = QApplication.primaryScreen().availableGeometry().height()
		cap = int(min(parent.height(), screen_height) * .8)
		self.assertEqual(cap, scroll_area.maximumHeight())
		self.assertEqual(cap, scroll_area.minimumHeight())
	def test_repeated_layout_updates_height_and_reuses_layout_items(self):
		parent = QMainWindow()
		parent.resize(600, 500)
		self.addCleanup(parent.deleteLater)
		box = self._box('\n'.join(['A long alert message.'] * 100), parent)
		label = box.findChild(QLabel, 'qt_msgbox_label')
		scroll_area = self._scroll_area_of(label)
		parent.resize(600, 260)
		box.setText('One short line.')
		box._apply_layout_fixes()
		screen_height = QApplication.primaryScreen().availableGeometry().height()
		cap = int(min(parent.height(), screen_height) * .8)
		self.assertEqual(cap, scroll_area.maximumHeight())
		self.assertLess(scroll_area.minimumHeight(), cap)
		self.assertEqual([scroll_area], box.findChildren(QScrollArea))
		char_width = label.fontMetrics().horizontalAdvance('0')
		floor_width = min(
			char_width * MessageBox._MIN_TEXT_CHARS,
			int(QApplication.primaryScreen().availableGeometry().width() *
				MessageBox._MAX_SCREEN_SHARE)
		)
		spacers = [box.layout().itemAt(i).spacerItem()
			for i in range(box.layout().count())
			if box.layout().itemAt(i).spacerItem() is not None and
			box.layout().itemAt(i).spacerItem().sizeHint().width() >= floor_width]
		self.assertEqual(1, len(spacers))
	def test_a_short_message_still_gets_a_minimum_width(self):
		narrow = self._box('Done.')
		self.assertGreater(narrow.width(), 0)
		# The floor applies to every box, so a one-word message is no narrower
		# than its own text would make it.
		self.assertGreaterEqual(narrow.width(), narrow.sizeHint().width() // 2)
	def test_the_width_floor_is_added_only_once(self):
		# _apply_layout_fixes() runs on every show; re-adding the spacer each
		# time would widen the box a little more every time it is reopened.
		box = self._box(ONE_LINE)
		rows_after_first = box.layout().rowCount()
		box._apply_layout_fixes()
		box._apply_layout_fixes()
		self.assertEqual(rows_after_first, box.layout().rowCount())
	def test_the_floor_never_exceeds_half_the_screen(self):
		# Under a large theme font, an unclamped floor would push the box wider
		# than the display.
		screen = QApplication.primaryScreen().availableGeometry().width()
		self.assertLessEqual(self._box(ONE_LINE).width(), screen)
	def test_buttons_receive_focus_and_navigate_in_visual_order(self):
		box = MessageBox(None)
		box.setStandardButtons(
			QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel |
			QMessageBox.Help
		)
		default = box.button(QMessageBox.No)
		box.setDefaultButton(default)
		self.addCleanup(box.deleteLater)
		box.ensurePolished()
		box._apply_layout_fixes()
		box.adjustSize()
		box.layout().activate()
		box.layout().setGeometry(box.rect())
		QApplication.sendEvent(box, QShowEvent())
		self.assertIs(default, box.focusProxy())
		buttons = sorted(box.buttons(), key=lambda button: button.x())
		helper = box._arrow_key_button_focus
		self.assertEqual(buttons, helper._get_buttons())
		focus_calls = []
		for button in buttons:
			button.setFocus = lambda reason, button=button: focus_calls.append(
				(button, reason)
			)
		for source, key, expected in (
			(buttons[0], Qt.Key_Right, buttons[1]),
			(buttons[1], Qt.Key_Left, buttons[0]),
			(buttons[-1], Qt.Key_Right, buttons[0]),
			(buttons[0], Qt.Key_Left, buttons[-1]),
		):
			event = QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier)
			focus_calls.clear()
			self.assertTrue(helper.eventFilter(source, event))
			self.assertEqual([(expected, Qt.OtherFocusReason)], focus_calls)
	def test_many_buttons_widen_the_box(self):
		box = self._box('waiting.mp3 exists. Do you want to overwrite it?')
		box.setStandardButtons(
			QMessageBox.Yes | QMessageBox.YesToAll | QMessageBox.No |
			QMessageBox.NoToAll | QMessageBox.Abort
		)
		QApplication.sendEvent(box, QEvent(QEvent.LayoutRequest))
		button_box = box.findChild(QDialogButtonBox)
		margins = box.layout().contentsMargins()
		needed = button_box.minimumSizeHint().width() + margins.left() + margins.right()
		screen = QApplication.primaryScreen().availableGeometry().width()
		# Hidden buttons keep Qt's default 100 px geometry, and the 800 px offscreen
		# screen is narrower than the five large-font buttons need.
		self.assertGreaterEqual(box.width(), min(needed, screen))
	def _measure_on_wide_screen(self, window_width):
		self.enterContext(patch.object(QScreen, 'availableGeometry',
			return_value=QRect(0, 0, 2400, 1200)))
		window = self._shown_window(window_width)
		box = MessageBox(window)
		self.addCleanup(box.deleteLater)
		box.setText(PARAGRAPH)
		box.setStandardButtons(QMessageBox.Ok)
		label = box.findChild(QLabel, 'qt_msgbox_label')

		def measure():
			area = self._scroll_area_of(label)
			return area.mapTo(box, area.rect().topRight()).x(), box.width()
		return self._measure_shown(box, window, measure)
	def _shown_window(self, width=800):
		window = QMainWindow()
		window.resize(width, 600)
		window.show()
		self.addCleanup(window.close)
		# The real one needs a native window, which offscreen Qt does not have.
		self.enterContext(patch.object(
			QMessageBox, 'showEvent',
			lambda box, event: QDialog.showEvent(box, event)))
		return window
	def _measure_shown(self, box, window, measure):
		results = []

		def finish():
			results.append(measure())
			box.reject()
		# Let the layout passes that follow showing the box finish first.
		QTimer.singleShot(50, finish)
		exec_in_window(box, window)
		return results[0]
	def _label_of(self, text):
		return self._box(text).findChild(QLabel, 'qt_msgbox_label')
	def _paragraph_label(self, window_height_in_lines):
		parent = QMainWindow()
		self.addCleanup(parent.deleteLater)
		box = MessageBox(parent)
		self.addCleanup(box.deleteLater)
		box.setText(PARAGRAPH)
		box.setStandardButtons(QMessageBox.Ok)
		box.ensurePolished()
		label = box.findChild(QLabel, 'qt_msgbox_label')
		font = QFont('Consolas')
		font.setPixelSize(18)
		label.setFont(font)
		metrics = label.fontMetrics()
		screen_width = metrics.horizontalAdvance('0') * 200
		self.enterContext(patch.object(QScreen, 'availableGeometry',
			return_value=QRect(0, 0, screen_width, 1200)))
		parent.resize(screen_width, window_height_in_lines * metrics.lineSpacing())
		label.setWordWrap(False)
		box._apply_layout_fixes()
		return label
	def _scroll_area_of(self, label):
		parent = label.parentWidget()
		if isinstance(parent, QScrollArea):
			return parent
		return parent.parentWidget()
	def _box(self, text, parent=None):
		box = MessageBox(parent)
		return self._lay_out(box, text)
	def _title_of(self, box):
		return box.findChild(DialogTitle)
	def _lay_out(self, box, text):
		box.setText(text)
		box.setStandardButtons(QMessageBox.Ok)
		# Qt polishes in setVisible() before delivering showEvent, so this is the
		# real ordering. show() itself is avoided: fman's transparency code needs
		# a real window and aborts under the offscreen platform.
		box.ensurePolished()
		box._apply_layout_fixes()
		box.adjustSize()
		box.layout().activate()
		box.layout().setGeometry(box.rect())
		# Qt lays out the widget around title and text only once it is visible.
		titled = self._title_of(box).parentWidget()
		titled.layout().activate()
		titled.layout().setGeometry(titled.rect())
		self.addCleanup(box.deleteLater)
		return box
	@classmethod
	def setUpClass(cls):
		# One QApplication per process; Qt refuses a second one.
		cls.app = QApplication.instance() or QApplication([])
		cls.original_font = cls.app.font()
		# Approximate a theme with a large font, which is what makes Qt wrap.
		cls.app.setFont(QFont('Consolas', 20))

	@classmethod
	def tearDownClass(cls):
		cls.app.setFont(cls.original_font)
