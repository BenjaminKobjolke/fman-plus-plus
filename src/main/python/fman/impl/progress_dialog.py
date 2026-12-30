"""Progress dialog for long-running file operations."""

from fbs_runtime.platform import is_windows
from fman import QuicksearchItem
from fman.impl.dialog_title import DialogTitle
from fman.impl.tool_windows import minimize_button, minimize_button_side, \
	minimize_key_text, place_minimize_button
from fman.impl.util.qt.thread import run_in_main_thread
from fman.impl.transfer_rate import TransferRate, format_rate_line, \
	format_time_left_line
from fman.impl.workers_label import FixedWidthLabel, WorkersLabel
from PyQt5.QtCore import QTimer, Qt, QEvent, QSize
from PyQt5.QtWidgets import QProgressDialog, QProgressBar, QPushButton, QLabel, \
	QStyle
from time import monotonic

class ProgressDialog(QProgressDialog):

	"""
	Instead of using @run_in_main_thread on #set_text(...) and
	#set_progress(...), this class uses #_update_timer to only update the GUI
	every 100ms. This avoids the unnecessary overhead of syncing with the main
	thread for every status update, and thus improves performance.
	"""

	_MAX_C_INT = 2147483647
	_MINIMUM_DURATION_MS = 1000
	_UPDATE_INTERVAL_MS = 100

	@run_in_main_thread
	def __init__(
		self, parent, title, size, progress_bar_palette, options, tool_windows
	):
		# Would like the dialog to be non-resizable on all platforms, but only
		# Windows supports it as a flag. On other platforms, we use
		# setFixedSize(...). See #resizeEvent(...) below.
		args = (Qt.MSWindowsFixedSizeDialogHint,) if is_windows() else ()
		super().__init__(parent, *args)
		self._options = options
		self._tool_windows = tool_windows
		self._tool_windows.register(
			self, options.minimizable and not options.keeps_focus
		)
		if options.keeps_focus:
			self.setWindowModality(Qt.WindowModal)
		self._minimize_button = None
		if options.minimizable and not options.keeps_focus:
			self._minimize_button = minimize_button(self, self.minimize)
		self._title = title
		self._size = self.maximum()
		self._text = ''
		self._bytes = options.progress_in_bytes
		self._rate = TransferRate()
		self._size_final = False
		self._cancel_text = None
		self._progress = 0
		self._was_canceled = False
		self._workers_label = None
		self._title_label = None
		self._event_filter_installed = False
		self._bar = self.findChild(QProgressBar)
		self._bar.setPalette(progress_bar_palette)
		# Looked up now: the workers label adds buttons of its own later.
		self._cancel_button = self.findChild(QPushButton)
		label = self._label = FixedWidthLabel()
		# setLabel(...) does not re-apply the style's label alignment.
		label.setAlignment(self.findChild(QLabel).alignment())
		label.setContentsMargins(0, self._label_top_margin(), 0, 0)
		self.setLabel(label)
		self.setMinimumDuration(self._MINIMUM_DURATION_MS)
		self.setAutoReset(False)
		self.setWindowTitle(title)
		self.set_task_size(size)
		self.canceled.disconnect(super().cancel)
		self.canceled.connect(self.request_cancel)
		if options.minimizable and not options.keeps_focus:
			self._install_event_filter()
		self._update_timer = QTimer(self)
		self._update_timer.timeout.connect(self._update)
		# Ensure the progress dialog appears in 1 sec starting *now*:
		self.setValue(0)
	def show_title(self):
		"""
		For a dialog without an OS title bar. Call it before the dialog is shown.
		"""
		self._title_label = DialogTitle(self._title, self)
		self._title_label.ensurePolished()
		self._label.setContentsMargins(0, self._label_top_margin(), 0, 0)
		self.adjustSize()
	def _title_row_height(self):
		height = self._title_label.sizeHint().height()
		if self._minimize_button is not None:
			height = max(height, minimize_button_side(self._minimize_button))
		return height
	def _label_top_margin(self):
		result = self._margin(QStyle.PM_LayoutTopMargin)
		if self._title_label is not None:
			# QProgressDialog places its label at the very top.
			result += self._title_row_height() + \
				max(0, self._margin(QStyle.PM_LayoutVerticalSpacing))
		return result
	def _place_title(self):
		left = self._margin(QStyle.PM_LayoutLeftMargin)
		right = self.width() - self._margin(QStyle.PM_LayoutRightMargin)
		if self._minimize_button is not None:
			right = self._minimize_button.x() - left
		self._title_label.setGeometry(
			left, self._margin(QStyle.PM_LayoutTopMargin),
			max(0, right - left), self._title_row_height()
		)
	def set_text(self, text):
		self._text = text
	@run_in_main_thread
	def set_task_size(self, size):
		self._size = size
		self._apply_maximum()
	def _apply_maximum(self):
		# A byte total still grows while files are gathered: a bar measured
		# against it starts near 100% and falls back. Show a busy bar until
		# the total is final.
		growing = self._bytes and not self._size_final
		self.setMaximum(0 if growing else min(self._size, self._MAX_C_INT))
	def set_progress(self, progress):
		self._progress = progress
	def mark_size_final(self):
		self._size_final = True
	def get_progress(self):
		return self._progress
	def reject(self):
		# Called when the user presses the "Close window" button.
		self.request_cancel()
	@run_in_main_thread
	def cancel(self):
		super().cancel()
		self._tool_windows.remove(self)
		self.deleteLater()
	def minimize(self):
		if self._options.minimizable and not self._options.keeps_focus:
			self._tool_windows.minimize(
				self, self._title, self._options.icon
			)
	@run_in_main_thread
	def request_cancel(self):
		self.set_text(self._cancel_text or 'Canceling...')
		self._cancel_button.setEnabled(False)
		self._was_canceled = True
	def set_cancel_text(self, text):
		self._cancel_text = text
		if self._was_canceled:
			self.set_text(text or 'Canceling...')
	@run_in_main_thread
	def show_alert(self, *args, **kwargs):
		kwargs['title'] = kwargs.get('title') or self._title
		return self._show_without_popup(
			self.parent().show_alert, *args, **kwargs
		)
	@run_in_main_thread
	def show_overwrite_dialog(self, *args, **kwargs):
		return self._show_without_popup(
			self.parent().show_overwrite_dialog, *args, **kwargs
		)
	@run_in_main_thread
	def show_prompt(self, *args, **kwargs):
		return self._show_without_popup(
			self.parent().show_prompt, *args, **kwargs
		)
	@run_in_main_thread
	def show_input(self, *args, **kwargs):
		return self._show_without_popup(
			self.parent().show_input, *args, **kwargs
		)
	def _show_without_popup(self, show_dialog, *args, **kwargs):
		# Prevent the progress dialog from popping up while the alert is shown:
		self.setMinimumDuration(self._MAX_C_INT)
		# A visible one would cover a dialog drawn inside the main window. A modal
		# one stays: the main window then opens the dialog as a window above it.
		covers = self.isVisible() and not self.isModal()
		if covers:
			self.hide()
		try:
			return show_dialog(*args, **kwargs)
		finally:
			self.setMinimumDuration(self._MINIMUM_DURATION_MS)
			if covers and not self.wasCanceled():
				self.show()
	def was_canceled(self):
		return self._was_canceled
	@run_in_main_thread
	def show_workers(self, workers):
		self._workers_label = WorkersLabel(workers, self)
		self._workers_label.layout().setContentsMargins(
			0, self._label_top_margin(), 0, 0
		)
		self.setLabel(self._workers_label)
		self._install_event_filter()
	def _margin(self, metric):
		return self.style().pixelMetric(metric, None, self)
	def sizeHint(self):
		# Replace Qt's widgetless default margins with this dialog's margins.
		size = super().sizeHint()
		default = self.style().pixelMetric(QStyle.PM_DefaultTopLevelMargin)
		return QSize(
			size.width() - 2 * default +
			self._margin(QStyle.PM_LayoutLeftMargin) +
			self._margin(QStyle.PM_LayoutRightMargin),
			size.height() - 2 * default +
			self._margin(QStyle.PM_LayoutBottomMargin)
		)
	def _install_event_filter(self):
		if self._event_filter_installed:
			return
		self.installEventFilter(self)
		self._cancel_button.installEventFilter(self)
		if self._minimize_button is not None:
			self._minimize_button.installEventFilter(self)
		self._event_filter_installed = True
	def eventFilter(self, obj, e):
		# Filters the focused Cancel button too: it uses Up / Down itself.
		if e.type() != QEvent.KeyPress:
			return False
		if e.key() == Qt.Key_P and e.modifiers() & Qt.ControlModifier and \
				e.modifiers() & Qt.ShiftModifier:
			self._open_palette()
			return True
		return self._workers_label is not None and \
			self._workers_label.handle_key(e.key())
	def _open_palette(self):
		actions = self._workers_label.palette_actions(
			self.request_cancel
		) if self._workers_label is not None else [
			('Cancel', 'Esc', self.request_cancel)
		]
		if self._options.minimizable and not self._options.keeps_focus:
			actions.insert(len(actions) - 1, (
				'Minimize', minimize_key_text(), self.minimize
			))
		def suggest(query):
			# The dialog palette only needs a substring filter for its few actions.
			return [
				QuicksearchItem(action, title, hint=hint)
				for title, hint, action in actions
				if query.lower() in title.lower()
			]
		result = self.parent().show_quicksearch(suggest, title=self._title)
		if result and result[1]:
			result[1]()
	def focusNextPrevChild(self, next):
		# Tab leaves a non-modal dialog for the panes, closing the cycle that
		# SwitchPanes opens. Shift+Tab still moves between the buttons.
		if next and not self.isModal() and self.parent() is not None:
			self.parent().focus_after_tool_window(self)
			return True
		return super().focusNextPrevChild(next)
	def showEvent(self, e):
		self._tool_windows.shown(self)
		self._update()
		self._update_timer.start(self._UPDATE_INTERVAL_MS)
		super().showEvent(e)
	def closeEvent(self, e):
		self._update_timer.stop()
		super().closeEvent(e)
	def resizeEvent(self, e):
		super().resizeEvent(e)
		# Prevent the dialog from being resizable:
		if not is_windows():
			self.setFixedSize(self.size())
		if self._workers_label is not None:
			self._workers_label.place_file_count(
				self._bar, self._cancel_button
			)
		if self._minimize_button is not None:
			place_minimize_button(self, self._minimize_button)
		if self._title_label is not None:
			self._place_title()
	def _update(self):
		if self.wasCanceled():
			return
		lines = [self._text]
		if self._title_label is not None and self._text in ('', self._title):
			lines = []
		self._rate.add(self._progress, monotonic())
		if self._bytes:
			lines.append(format_rate_line(
				self._rate.bytes_per_second(),
				self._size - self._progress,
				self._size_final
			))
		# Size 0 is the busy bar of a task still gathering its files.
		elif self._size > 0 and self._progress > 0:
			lines.append(format_time_left_line(
				self._rate.bytes_per_second(), self._size - self._progress
			))
		text = '\n'.join(lines)
		if self._workers_label is None:
			self.setLabelText(text)
		# QLabel#setText(...) is not virtual, so setLabelText(...) would not
		# reach the workers label's own text.
		elif self._workers_label.refresh(text):
			self.adjustSize()
		# mark_size_final() comes from another thread; the range follows here.
		self._apply_maximum()
		self._set_value(self._progress)
	def _set_value(self, progress):
		if self._size > self._MAX_C_INT:
			# QProgressDialog#setValue(...) can only handle ints. If `progress`
			# is too large, we need to scale it down. If we didn't do this and
			# pass a larger number, it would overflow to a negative value.
			progress = self._MAX_C_INT * progress // self._size
		self.setValue(progress)
