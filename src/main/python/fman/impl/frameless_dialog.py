"""
Every dialog gets wider margins. Dialogs without a title bar, and every dialog
shown inside the main window, also get an outline and the popup background.

The margins come from the app's style (view.ProxyStyle asks extra_margin(...)),
not from `padding` in styles.qss: Qt ignores padding on dialogs, and
QProgressDialog places its children by hand using the style's layout margins.
Not from a style of the dialog's own either: its buttons would lose the
theme's stylesheet.
"""

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QTextDocument
from PyQt5.QtWidgets import QApplication, QDialog, QLabel, QMainWindow, QStyle, \
	QWidget

_PROPERTY = 'frameless'

_EXTRA_MARGIN = 8
_MIN_TEXT_CHARS = 44
_WRAP_TEXT_CHARS = 60
_MAX_SCREEN_SHARE = .5
_MAX_TEXT_WIDTH_WINDOW_SHARE = .8
_MAX_TEXT_HEIGHT_SCREEN_SHARE = .8

_MARGINS = (
	QStyle.PM_LayoutLeftMargin, QStyle.PM_LayoutTopMargin,
	QStyle.PM_LayoutRightMargin, QStyle.PM_LayoutBottomMargin
)

def make_frameless(dialog):
	# Set the flag before show(), so Qt does not recreate the native window.
	dialog.setWindowFlag(Qt.FramelessWindowHint)
	dialog.setProperty(_PROPERTY, True)

def extra_margin(metric, widget):
	if metric in _MARGINS and widget is not None and (
			isinstance(widget, QDialog) or widget.property(_PROPERTY)):
		return _EXTRA_MARGIN
	return 0

def text_width_floor(widget):
	char_width = widget.fontMetrics().horizontalAdvance('0')
	return min(char_width * _MIN_TEXT_CHARS, text_width_cap(widget))

def text_width_cap(widget: QWidget) -> int:
	screen = widget.screen() or QApplication.primaryScreen()
	cap = int(screen.availableGeometry().width() * _MAX_SCREEN_SHARE)
	window = _main_window_of(widget)
	if window is not None and window.width() > 0:
		# The main window cuts off dialogs that are shown inside it.
		cap = min(cap, int(window.width() * _MAX_TEXT_WIDTH_WINDOW_SHARE))
	return cap

def text_wrap_width(label: QLabel, max_height: int) -> int:
	"""Choose a width for a label that already has word wrap enabled."""
	cap = text_width_cap(label)
	metrics = label.fontMetrics()
	target = metrics.horizontalAdvance('0') * _WRAP_TEXT_CHARS
	if target >= cap:
		return cap
	# Qt can split at punctuation, but paths are easier to read together.
	word_width = max(
		(metrics.horizontalAdvance(word) for word in _label_words(label)), default=0
	)
	width = min(max(target, word_width, label.minimumSizeHint().width()), cap)
	if width == cap or label.heightForWidth(width) <= max_height:
		return width
	# Find the narrowest wider width that fits, or use the screen cap.
	lower, upper = width + 1, cap
	while lower < upper:
		middle = (lower + upper) // 2
		if label.heightForWidth(middle) <= max_height:
			upper = middle
		else:
			lower = middle + 1
	return lower

def _label_words(label: QLabel) -> list[str]:
	text = label.text()
	text_format = label.textFormat()
	if text_format == Qt.RichText or (text_format == Qt.AutoText and '<' in text):
		document = QTextDocument()
		document.setHtml(text)
		text = document.toPlainText()
	elif text_format == Qt.MarkdownText:
		document = QTextDocument()
		document.setMarkdown(text)
		text = document.toPlainText()
	return text.split()

def text_height_limit(widget: QWidget) -> int:
	screen = widget.screen() or QApplication.primaryScreen()
	height = screen.availableGeometry().height()
	window = _main_window_of(widget)
	if window is not None and window.height() > 0:
		height = min(height, window.height())
	return int(height * _MAX_TEXT_HEIGHT_SCREEN_SHARE)

def _main_window_of(widget: QWidget) -> QMainWindow | None:
	window = widget
	while window is not None and not isinstance(window, QMainWindow):
		window = window.parentWidget()
	return window
