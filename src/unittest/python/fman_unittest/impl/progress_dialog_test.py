"""
The worker rows a ProgressDialog shows while a copy runs on several workers,
and the buttons that add or remove workers.

Deliberately named `*_test.py` rather than `test_*.py`, so `python build.py
test` does not discover it: it needs a QApplication of its own, and stray Qt
state is what makes that suite hang (see CLAUDE.md). Run it via
tools\\run_progress_dialog_tests.bat.
"""

from dataclasses import dataclass
from fman.impl.dialog_title import DialogTitle
from fman.impl.widgets import MainWindow
from fman.impl.progress_dialog import ProgressDialog
from fman.impl.tool_windows import ToolWindowOptions, ToolWindows
from fman.impl.transfer_rate import TransferRate
from fman.impl.workers_label import elide_lines, WorkersLabel
from PyQt5 import sip
from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtGui import QPalette
from PyQt5.QtTest import QTest
from fman.impl.view import ProxyStyle
from PyQt5.QtWidgets import QApplication, QLabel, QStatusBar, QStyle, \
	QStyleFactory, QPushButton, QToolButton, QWidget
from time import monotonic
from unittest import TestCase

class WorkersLabelTest(TestCase):
	def test_visible_non_modal_dialog_is_hidden_while_question_is_open(self):
		parent = _OverwriteParent()
		dialog = self._dialog(parent)
		parent.callback = lambda: dialog.isVisible()
		dialog.show()
		self.assertTrue(dialog.isVisible())
		dialog.show_overwrite_dialog()
		self.assertFalse(parent.result)
		self.assertTrue(dialog.isVisible())

	def test_minimized_dialog_stays_hidden_while_question_is_open(self):
		status_bar = QStatusBar()
		tool_windows = ToolWindows(status_bar)
		parent = _OverwriteParent()
		dialog = self._dialog(
			parent, ToolWindowOptions(False, True, None), tool_windows
		)
		parent.callback = lambda: dialog.isVisible()
		dialog.show()
		dialog.minimize()
		self.assertFalse(dialog.isVisible())
		dialog.show_overwrite_dialog()
		self.assertFalse(parent.result)
		self.assertFalse(dialog.isVisible())
		self.assertEqual(1, len(status_bar.findChildren(QToolButton)))

	def test_dialog_that_has_not_appeared_stays_hidden(self):
		parent = _OverwriteParent()
		dialog = self._dialog(parent)
		parent.callback = lambda: dialog.isVisible()
		self.assertFalse(dialog.isVisible())
		dialog.show_overwrite_dialog()
		self.assertFalse(parent.result)
		self.assertFalse(dialog.isVisible())

	def test_modal_dialog_stays_visible_while_question_is_open(self):
		parent = _OverwriteParent()
		dialog = self._dialog(
			parent, ToolWindowOptions(True, False, None)
		)
		parent.callback = lambda: dialog.isVisible()
		dialog.show()
		self.assertTrue(dialog.isVisible())
		dialog.show_overwrite_dialog()
		self.assertTrue(parent.result)
		self.assertTrue(dialog.isVisible())

	def test_default_options_keep_the_non_modal_dialog_without_minimize(self):
		dialog = self._dialog()
		self.assertEqual(Qt.NonModal, dialog.windowModality())
		self.assertIsNone(dialog.findChild(QPushButton, 'tool-window-minimize'))
		self.assertFalse(dialog._event_filter_installed)
	def test_default_dialog_does_not_open_palette_without_workers(self):
		parent = _PaletteParent(None)
		dialog = self._dialog(parent)
		self._open_palette(dialog)
		self.assertIsNone(parent.palette._get_items)
	def test_tab_leaves_the_dialog(self):
		parent = _PaneFocusParent()
		dialog = self._dialog(parent)
		QTest.keyClick(dialog._cancel_button, Qt.Key_Tab)
		self.assertEqual([dialog], parent.left)
	def test_tab_stays_in_a_modal_dialog(self):
		parent = _PaneFocusParent()
		dialog = self._dialog(
			parent, ToolWindowOptions(True, False, None)
		)
		QTest.keyClick(dialog._cancel_button, Qt.Key_Tab)
		self.assertEqual([], parent.left)

	def test_keeps_focus_is_modal_and_wins_over_minimizable(self):
		dialog = self._dialog(options=ToolWindowOptions(True, True, None))
		self.assertEqual(Qt.WindowModal, dialog.windowModality())
		self.assertIsNone(dialog.findChild(QPushButton, 'tool-window-minimize'))

	def test_minimize_button_hides_dialog_and_cancel_removes_status_button(self):
		status_bar = QStatusBar()
		tool_windows = ToolWindows(status_bar)
		dialog = self._dialog(
			options=ToolWindowOptions(False, True, None),
			tool_windows=tool_windows
		)
		button = dialog.findChild(QPushButton, 'tool-window-minimize')
		self.assertIsNotNone(button)
		self.assertTrue(dialog._event_filter_installed)
		button.click()
		self.assertFalse(dialog.isVisible())
		self.assertEqual(1, len(status_bar.findChildren(QToolButton)))
		dialog.cancel()
		self.assertEqual([], tool_windows.minimized())
		self.assertEqual([], status_bar.findChildren(QToolButton))
	def test_finished_dialog_is_deleted_after_cancel(self):
		dialog = ProgressDialog(
			None, 'Copying', 100, QPalette(),
			ToolWindowOptions(False, False, None), ToolWindows(QStatusBar())
		)
		dialog.cancel()
		QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
		self.assertTrue(sip.isdeleted(dialog))

	def test_minimize_button_has_tab_focus(self):
		dialog = self._dialog(options=ToolWindowOptions(False, True, None))
		button = dialog.findChild(QPushButton, 'tool-window-minimize')
		self.assertEqual(Qt.TabFocus, button.focusPolicy())
	def test_minimize_button_keeps_the_palette_shortcut(self):
		parent = _PaletteParent('Cancel')
		dialog = self._dialog(
			parent, ToolWindowOptions(False, True, None)
		)
		button = dialog.findChild(QPushButton, 'tool-window-minimize')
		QTest.keyClick(
			button, Qt.Key_P, Qt.ControlModifier | Qt.ShiftModifier
		)
		self.assertTrue(dialog.was_canceled())
	def test_ctrl_m_minimizes_the_dialog(self):
		tool_windows = ToolWindows(QStatusBar())
		dialog = self._dialog(
			options=ToolWindowOptions(False, True, None),
			tool_windows=tool_windows
		)
		self._press_ctrl_m(dialog)
		self.assertEqual([(dialog, 'Copying')], tool_windows.minimized())
		self.assertFalse(dialog.was_canceled())
	def test_ctrl_m_does_nothing_in_a_dialog_that_keeps_focus(self):
		dialog = self._dialog(options=ToolWindowOptions(True, True, None))
		self._press_ctrl_m(dialog)
		self.assertTrue(dialog.isVisible())
	def _press_ctrl_m(self, dialog):
		dialog.show()
		dialog.activateWindow()
		QApplication.processEvents()
		QTest.keyClick(dialog._cancel_button, Qt.Key_M, Qt.ControlModifier)
	def test_dialog_matches_hidden_main_window_title_bar(self):
		dialog = QWidget()
		MainWindow._match_title_bar(_FakeMainWindow(False), dialog)
		self.assertTrue(dialog.windowFlags() & Qt.FramelessWindowHint)
		# styles.qss outlines it, or it blends into the window behind it.
		self.assertTrue(dialog.property('frameless'))
	def test_dialog_keeps_title_bar_when_main_window_title_bar_is_visible(self):
		dialog = QWidget()
		MainWindow._match_title_bar(_FakeMainWindow(True), dialog)
		self.assertFalse(dialog.windowFlags() & Qt.FramelessWindowHint)
		self.assertFalse(dialog.property('frameless'))
	def test_frameless_dialog_keeps_its_content_off_the_outline(self):
		dialog, plain = QWidget(), QWidget()
		MainWindow._match_title_bar(_FakeMainWindow(False), dialog)
		style = ProxyStyle(QStyleFactory.create('Fusion'))
		for metric in (QStyle.PM_LayoutLeftMargin, QStyle.PM_LayoutBottomMargin):
			self.assertGreater(
				style.pixelMetric(metric, None, dialog),
				style.pixelMetric(metric, None, plain)
			)
	def test_frameless_dialog_keeps_the_app_style(self):
		# A style of its own would cut its buttons off the theme's stylesheet.
		dialog = QWidget()
		MainWindow._match_title_bar(_FakeMainWindow(False), dialog)
		self.assertIs(QApplication.style(), dialog.style())
	def test_only_frameless_progress_dialog_draws_its_title(self):
		for title_bar_visible in (True, False):
			with self.subTest(title_bar_visible=title_bar_visible):
				window = _ProgressWindow(title_bar_visible)
				self.addCleanup(lambda window=window: window)
				dialog = MainWindow.create_progress_dialog(
					window, 'Deleting a', 10, ToolWindowOptions()
				)
				self.addCleanup(dialog.hide)
				titles = [t.text() for t in dialog.findChildren(DialogTitle)]
				self.assertEqual(
					[] if title_bar_visible else ['Deleting a'], titles
				)
	def test_title_is_above_the_text_and_clear_of_the_minimize_button(self):
		for workers in (None, _FakeWorkers(_Worker(1), _Worker(2))):
			with self.subTest(workers=workers is not None):
				dialog = self._titled_dialog(ToolWindowOptions(minimizable=True))
				if workers is not None:
					dialog.show_workers(workers)
				dialog.set_text('Deleting a.txt')
				dialog.show()
				QApplication.processEvents()
				title = dialog.findChild(DialogTitle).geometry()
				button = dialog.findChild(QPushButton, 'tool-window-minimize')
				self.assertGreater(title.width(), 0)
				self.assertLess(title.right(), button.x())
				label = dialog._workers_label
				top = dialog._label.contentsMargins().top() if label is None \
					else label.layout().contentsMargins().top()
				self.assertGreater(top, title.bottom())
				self.assertGreater(dialog._bar.y(), title.bottom())
	def test_title_uses_the_whole_row_without_a_minimize_button(self):
		dialog = self._titled_dialog(ToolWindowOptions(minimizable=False))
		dialog.show()
		QApplication.processEvents()
		title = dialog.findChild(DialogTitle)
		self.assertEqual(
			title.x(), dialog.width() - title.x() - title.width()
		)
	def test_text_that_repeats_the_shown_title_is_left_out(self):
		dialog = self._titled_dialog()
		dialog.set_text('Copying')
		dialog._update()
		self.assertEqual('', dialog.labelText())
		dialog.set_text('Copying a.txt')
		dialog._update()
		self.assertEqual('Copying a.txt', dialog.labelText())
		untitled = self._dialog()
		untitled.set_text('Copying')
		untitled._update()
		self.assertEqual('Copying', untitled.labelText())
	def test_time_left_has_no_empty_line_above_it(self):
		dialog = self._titled_dialog()
		self._reach_half_with_known_rate(dialog)
		self.assertTrue(dialog.labelText().startswith('About'))
	def test_alert_is_titled_after_the_task(self):
		parent = _AlertParent()
		dialog = self._dialog(parent)
		dialog.show_alert('Error')
		dialog.show_alert('Error', title='Mine')
		self.assertEqual(['Copying', 'Mine'], parent.titles)
	def _titled_dialog(self, options=None):
		dialog = self._dialog(options=options)
		dialog.show_title()
		return dialog
	def test_always_frameless_dialog_gets_no_outline(self):
		# Like Quicksearch, which draws its own look.
		dialog = QWidget(None, Qt.FramelessWindowHint)
		MainWindow._match_title_bar(_FakeMainWindow(False), dialog)
		self.assertFalse(dialog.property('frameless'))
	def test_rows_show_title_and_percentage(self):
		label = self._label(
			_Worker(1, 'Downloading a.jpg', progress=45, size=100), _Worker(2)
		)
		self.assertEqual('#1\n#2', label._ids.text())
		self.assertEqual('45%\n', label._percents.text())
		self.assertEqual('Downloading a.jpg\n(idle)', label._titles.text())
	def test_size_hint_grows_with_the_rows_right_away(self):
		workers = _FakeWorkers()
		label = WorkersLabel(workers)
		before = label.sizeHint().height()
		workers.workers[:] = [_Worker(1), _Worker(2), _Worker(3)]
		# No event loop in between, like ProgressDialog#_update(...).
		label.refresh('')
		self.assertGreater(label.sizeHint().height(), before)
	def test_percent_column_fits_100_percent_in_the_current_font(self):
		label = WorkersLabel(_FakeWorkers(_Worker(1, 'a', size=100)))
		# Like fman's stylesheet, which applies after the label is created.
		label.setStyleSheet('QLabel { font-size: 40px; }')
		label.refresh('')
		percents = label._percents
		width = percents.fontMetrics().horizontalAdvance('100%')
		self.assertEqual(width, percents.minimumWidth())
		self.assertEqual(width, percents.maximumWidth())
	def test_long_titles_are_elided_in_the_middle_per_line(self):
		label = QLabel()
		metrics = label.fontMetrics()
		long = 'Deleting a_very_long_file_name_indeed.jpg  (finishing)'
		width = metrics.horizontalAdvance(long) // 2
		lines = elide_lines('short\n' + long, metrics, width).split('\n')
		self.assertEqual('short', lines[0])
		self.assertTrue(lines[1].startswith('Del'))
		self.assertTrue(lines[1].endswith('(finishing)'))
		self.assertLessEqual(metrics.horizontalAdvance(lines[1]), width)
	def test_title_column_may_get_narrower_than_its_text(self):
		label = self._label(_Worker(1, 'Copying ' + 'x' * 200))
		titles = label._titles
		self.assertLess(
			titles.minimumSizeHint().width(), titles.sizeHint().width()
		)
	def test_unknown_size_shows_no_percentage(self):
		label = self._label(_Worker(1, 'Copying a', size=0))
		self.assertEqual('', label._percents.text())
		self.assertEqual('Copying a', label._titles.text())
	def test_retiring_worker_is_marked(self):
		label = self._label(
			_Worker(1, 'Copying a'), _Worker(3, 'Copying b', retiring=True)
		)
		self.assertEqual(
			'Copying a\nCopying b  (finishing)', label._titles.text()
		)
		self.assertEqual('Threads: 1', label._count.text())
	def test_count_shows_threads_only_without_connection_count(self):
		label = self._label(_Worker(1), _Worker(2))
		self.assertEqual('Threads: 2', label._count.text())
	def test_count_shows_connections_when_known(self):
		workers = _FakeWorkersWithConnectionCount(
			_Worker(1), _Worker(2), connections=5
		)
		label = WorkersLabel(workers)
		label.refresh('')
		self.assertEqual('Threads: 2 · Connections: 5', label._count.text())
		workers.connections = None
		label.refresh('')
		self.assertEqual('Threads: 2', label._count.text())
	def test_shows_file_count(self):
		workers = _FakeWorkers(_Worker(1))
		workers.file_counts = (3, 5)
		label = WorkersLabel(workers)
		self.assertEqual('3 / 5', label._files.text())
	def test_buttons_add_and_remove_workers(self):
		workers = _FakeWorkers(_Worker(1), _Worker(2))
		label = WorkersLabel(workers)
		label._add.click()
		label._remove.click()
		self.assertEqual(['add', 'remove'], workers.calls)
	def test_keys_add_and_remove_workers(self):
		dialog = self._dialog()
		workers = _FakeWorkers(_Worker(1), _Worker(2))
		dialog.show_workers(workers)
		# Sent to the Cancel button: it has the focus while the dialog shows.
		for key in (Qt.Key_Plus, Qt.Key_Up, Qt.Key_Minus, Qt.Key_Down):
			QTest.keyClick(dialog._cancel_button, key)
		QTest.keyClick(dialog._cancel_button, Qt.Key_Plus, Qt.KeypadModifier)
		self.assertEqual(
			['add', 'add', 'remove', 'remove', 'add'], workers.calls
		)
	def test_palette_lists_actions_with_their_shortcuts(self):
		workers = _FakeWorkers(_Worker(1), _Worker(2))
		actions = WorkersLabel(workers).palette_actions(lambda: None)
		self.assertEqual(
			[
				('Add thread', '+ / Up'), ('Remove thread', '- / Down'),
				('Cancel', 'Esc')
			],
			[(title, hint) for title, hint, _ in actions]
		)
		actions[0][2]()
		self.assertEqual(['add'], workers.calls)
	def test_palette_leaves_out_what_workers_do_not_allow(self):
		workers = _FakeWorkers(_Worker(1))
		workers.removable = False
		actions = WorkersLabel(workers).palette_actions(lambda: None)
		self.assertNotIn('Remove thread', [title for title, _, _ in actions])
		self.assertEqual([], workers.calls)
	def test_palette_key_opens_the_palette_in_the_dialog(self):
		parent = _PaletteParent('Cancel')
		dialog = self._dialog(parent)
		dialog.show_workers(_FakeWorkers(_Worker(1), _Worker(2)))
		QTest.keyClick(
			dialog._cancel_button, Qt.Key_P,
			Qt.ControlModifier | Qt.ShiftModifier
		)
		self.assertTrue(dialog.was_canceled())
		self.assertEqual('Copying', parent.palette.title)
	def test_minimizable_palette_has_minimize_and_no_thread_actions(self):
		parent = _PaletteParent(None)
		dialog = self._dialog(
			parent, ToolWindowOptions(False, True, None)
		)
		self._open_palette(dialog)
		self.assertEqual(
			['Minimize', 'Cancel'],
			[title for title, _ in parent.palette.rows('')]
		)
	def test_minimizable_palette_includes_thread_actions_when_workers_are_shown(self):
		parent = _PaletteParent(None)
		dialog = self._dialog(
			parent, ToolWindowOptions(False, True, None)
		)
		dialog.show_workers(_FakeWorkers(_Worker(1), _Worker(2)))
		self._open_palette(dialog)
		self.assertEqual(
			['Add thread', 'Remove thread', 'Minimize', 'Cancel'],
			[title for title, _ in parent.palette.rows('')]
		)
	def _open_palette(self, dialog):
		QTest.keyClick(
			dialog, Qt.Key_P, Qt.ControlModifier | Qt.ShiftModifier
		)
	def test_buttons_follow_what_workers_allow(self):
		workers = _FakeWorkers(_Worker(1))
		workers.removable = False
		label = WorkersLabel(workers)
		self.assertFalse(label._remove.isEnabled())
		self.assertTrue(label._add.isEnabled())
	def test_refresh_reports_a_changed_row_count(self):
		workers = _FakeWorkers(_Worker(1), _Worker(2))
		label = WorkersLabel(workers)
		self.assertFalse(label.refresh(''))
		workers.workers.pop()
		self.assertTrue(label.refresh(''))
	def test_progress_dialog_shows_its_text_in_the_workers_label(self):
		dialog = self._dialog()
		dialog.show_workers(_FakeWorkers(_Worker(1)))
		dialog.set_text('Copying 3 files')
		dialog._update()
		self.assertEqual('Copying 3 files', dialog._workers_label._text.text())
		self.assertNotIn('Calculating speed', dialog._workers_label._text.text())
	def test_tool_window_options_read_byte_progress_from_task(self):
		class ByteProgressTask:
			progress_in_bytes = True
		self.assertTrue(ToolWindowOptions.of(ByteProgressTask()).progress_in_bytes)
		self.assertFalse(ToolWindowOptions.of(object()).progress_in_bytes)
	def test_byte_progress_dialog_shows_rate_and_tracks_final_size(self):
		dialog = self._byte_progress_dialog()
		dialog.set_text('Copying 3 files')
		dialog._update()
		text = dialog.findChild(QLabel).text()
		self.assertIn('Copying 3 files\n', text)
		self.assertIn('Calculating speed...', text)
		dialog.show_workers(_FakeWorkers(_Worker(1)))
		dialog._update()
		self.assertIn('Copying 3 files\n', dialog._workers_label._text.text())
		self.assertIn('Calculating speed...', dialog._workers_label._text.text())
		dialog = self._byte_progress_dialog()
		dialog.set_task_size(100)
		dialog.set_progress(90)
		dialog._update()
		self.assertEqual(0, dialog.maximum())
		dialog.mark_size_final()
		dialog._update()
		self.assertEqual(100, dialog.maximum())
		self.assertEqual(90, dialog.value())
		self._reach_half_with_known_rate(dialog)
		self.assertIn('left', dialog.findChild(QLabel).text())
	def test_item_progress_dialog_shows_time_left_without_speed(self):
		dialog = self._dialog()
		dialog.set_text('Extracting a.7z')
		dialog._update()
		self.assertEqual('Extracting a.7z', dialog.findChild(QLabel).text())
		self._reach_half_with_known_rate(dialog)
		text = dialog.findChild(QLabel).text()
		self.assertIn('Extracting a.7z\nAbout', text)
		self.assertIn('left', text)
		self.assertNotIn('/s', text)
	def _reach_half_with_known_rate(self, dialog):
		# A fresh rate drops samples of earlier updates, so these span a second.
		dialog._rate = TransferRate()
		now = monotonic()
		dialog._rate.add(0, now - 2)
		dialog._rate.add(25, now - 1)
		dialog.set_progress(50)
		dialog._update()
	def _byte_progress_dialog(self):
		return self._dialog(options=ToolWindowOptions(
			False, False, None, progress_in_bytes=True))
	def test_long_file_name_does_not_widen_the_dialog(self):
		dialog = self._dialog()
		dialog.set_text('Deleting a.png')
		dialog._update()
		width = dialog.width()
		dialog.set_text('Deleting ' + 'x' * 300 + '.png')
		dialog._update()
		self.assertEqual(width, dialog.width())
	def test_cancel_disables_the_cancel_button_not_the_worker_buttons(self):
		dialog = self._dialog()
		dialog.show_workers(_FakeWorkers(_Worker(1), _Worker(2)))
		dialog.request_cancel()
		self.assertFalse(dialog._cancel_button.isEnabled())
		self.assertTrue(dialog._workers_label._add.isEnabled())
		self.assertTrue(dialog._workers_label._remove.isEnabled())
	def test_request_cancel_uses_the_cancel_text_when_set(self):
		dialog = self._dialog()
		dialog.set_cancel_text('Waiting for Windows')
		dialog.request_cancel()
		self.assertEqual('Waiting for Windows', dialog._text)
	def test_request_cancel_uses_the_default_text(self):
		dialog = self._dialog()
		dialog.request_cancel()
		self.assertEqual('Canceling...', dialog._text)
	def test_set_cancel_text_after_cancel_updates_the_text(self):
		dialog = self._dialog()
		dialog.request_cancel()
		dialog.set_cancel_text('Waiting for Windows')
		self.assertEqual('Waiting for Windows', dialog._text)
		dialog.set_cancel_text(None)
		self.assertEqual('Canceling...', dialog._text)
	def _dialog(self, parent=None, options=None, tool_windows=None):
		result = ProgressDialog(
			parent, 'Copying', 100, QPalette(),
			options or ToolWindowOptions(False, False, None),
			tool_windows or ToolWindows(QStatusBar())
		)
		# Keep the parent alive through hide; leaked dialogs can be collected mid-paint.
		if parent is not None:
			self.addCleanup(lambda: parent)
		self.addCleanup(result.hide)
		return result
	def _label(self, *workers):
		result = WorkersLabel(_FakeWorkers(*workers))
		result.refresh('')
		return result
	@classmethod
	def setUpClass(cls):
		# One QApplication per process; Qt refuses a second one.
		cls.app = QApplication.instance() or QApplication([])

@dataclass
class _Worker:
	id: int
	title: str = ''
	progress: int = 0
	size: int = 0
	retiring: bool = False

class _FakeWorkers:
	def __init__(self, *workers):
		self.workers = list(workers)
		self.calls = []
		self.removable = True
		self.file_counts = (0, 0)
	def snapshot(self):
		return list(self.workers)
	def add(self):
		self.calls.append('add')
	def remove(self):
		self.calls.append('remove')
	def can_add(self):
		return True
	def can_remove(self):
		return self.removable
	def counts(self):
		return self.file_counts

class _FakeWorkersWithConnectionCount(_FakeWorkers):
	def __init__(self, *workers, connections=None):
		super().__init__(*workers)
		self.connections = connections
	def connection_count(self):
		return self.connections

class _FakePalette:
	"""
	Stands in for MainWindow#show_quicksearch: picks the row titled `choice`.
	"""
	def __init__(self, choice):
		self._choice = choice
		self._get_items = None
	def show(self, get_items, title=''):
		self.title = title
		self._get_items = get_items
		for item in get_items(''):
			if item.title == self._choice:
				return '', item.value
		return None
	def rows(self, query):
		return [(item.title, item.hint) for item in self._get_items(query)]

class _PaletteParent(QWidget):
	# ProgressDialog asks its parent - the main window - for the palette.
	def __init__(self, choice):
		super().__init__()
		self.palette = _FakePalette(choice)
		self.show_quicksearch = self.palette.show

class _PaneFocusParent(QWidget):
	def __init__(self):
		super().__init__()
		self.left = []
	def focus_after_tool_window(self, dialog):
		self.left.append(dialog)

class _OverwriteParent(QWidget):
	def __init__(self):
		super().__init__()
		self.callback = None
		self.result = None
	def show_overwrite_dialog(self, *args, **kwargs):
		self.result = self.callback(*args, **kwargs)
		return self.result

class _AlertParent(QWidget):
	def __init__(self):
		super().__init__()
		self.titles = []
	def show_alert(self, text, title=''):
		self.titles.append(title)

class _ProgressWindow(QWidget):
	_match_title_bar = MainWindow._match_title_bar
	def __init__(self, title_bar_visible):
		super().__init__()
		self._title_bar_visible = title_bar_visible
		self._progress_bar_palette = QPalette()
		self._status_bar = QStatusBar()
		self._tool_windows = ToolWindows(self._status_bar)
	def is_title_bar_visible(self):
		return self._title_bar_visible

class _FakeMainWindow:
	def __init__(self, title_bar_visible):
		self._title_bar_visible = title_bar_visible
	def is_title_bar_visible(self):
		return self._title_bar_visible
