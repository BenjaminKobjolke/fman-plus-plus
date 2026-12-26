"""Read-only text and font-size readouts for fman's in-window dialogs."""

from dataclasses import asdict

from PyQt5 import sip
from PyQt5.QtWidgets import (
	QAbstractItemView, QDialogButtonBox, QLabel, QLineEdit, QListWidget,
	QMessageBox, QPlainTextEdit, QProgressDialog, QPushButton,
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QTextDocument

from fman.impl.prompt_popup import Prompt
from fman.impl.quicksearch import Quicksearch
from fman.impl.scripting.quicksearch_readout import (
	quicksearch_list_readout, quicksearch_progress_readout,
)
from fman.impl.text_input_popup import TextInputPrompt


def _point_size(widget):
	if widget is None or widget.isHidden():
		return None
	widget.ensurePolished()
	return widget.font().pointSizeF()


def quicksearch_details(dialog: Quicksearch) -> dict[str, object]:
	header = dialog.findChild(QLabel, 'header')
	footer = dialog.findChild(QLabel, 'footer')
	query = dialog.focusProxy()
	progress = quicksearch_progress_readout(dialog)
	result = {
		'type': type(dialog).__name__,
		'title': header.text() if header and header.isVisible() else '',
		'text': footer.text() if footer else '',
		'value': query.text(),
		'buttons': [],
		'progress': asdict(progress) if progress is not None else None,
		'font_sizes': {
			'title': _point_size(header),
			'value': _point_size(query),
			'footer': _point_size(footer),
		},
	}
	list_readout = asdict(quicksearch_list_readout(dialog))
	list_readout['items'] = list(list_readout['items'])
	return {**result, **list_readout}


def prompt_font_sizes(prompt):
	return {
		'title': _point_size(prompt.findChild(QLabel, 'header')),
		'value': _point_size(prompt.focusProxy()),
		'detail': _point_size(prompt.findChild(QLabel, 'detail')),
	}


def text_input_details(dialog):
	header = dialog.findChild(QLabel, 'header')
	detail = dialog.findChild(QLabel, 'detail')
	footer = dialog.findChild(QLabel, 'footer')
	editor = dialog.findChild(QPlainTextEdit, 'text')
	labels = [label.text() for label in (detail, footer)
		if label is not None and label.isVisible()]
	buttons = dialog.findChild(QDialogButtonBox, 'buttons')
	return {
		'type': type(dialog).__name__,
		'title': dialog.windowTitle(),
		'text': '\n'.join(labels),
		'value': dialog.textValue(),
		'buttons': [button.text() for button in buttons.buttons()],
		'font_sizes': {
			'title': _point_size(header),
			'value': _point_size(editor),
			'detail': _point_size(detail),
			'footer': _point_size(footer),
		},
	}


def checklist_details(dialog):
	"""Read a visible checkable list without depending on its owning plugin."""
	checklist = next((widget for widget in dialog.findChildren(QListWidget)
		if widget.isVisible() and any(
			widget.item(row).flags() & Qt.ItemIsUserCheckable
			for row in range(widget.count()))), None)
	if checklist is None:
		return None
	labels = [label.text() for label in dialog.findChildren(QLabel)
		if label.isVisible() and label.text()]
	button_box = dialog.findChild(QDialogButtonBox)
	return {
		'type': type(dialog).__name__,
		'title': dialog.windowTitle(),
		'text': '\n'.join(labels),
		'buttons': [button.text() for button in button_box.buttons()]
			if button_box else [],
		'items': [{
			'text': checklist.item(row).text(),
			'checked': checklist.item(row).checkState() == Qt.Checked,
			'current': checklist.currentRow() == row,
		} for row in range(checklist.count())
			if checklist.item(row).flags() & Qt.ItemIsUserCheckable],
	}


def rename_editor_details(window):
	for view in window.findChildren(QAbstractItemView):
		# Views Qt creates itself, such as every table's QHeaderView, refuse
		# the protected state() call, and none of them is fman's rename editor.
		if not sip.ispycreated(view) or \
				view.state() != QAbstractItemView.EditingState:
			continue
		editor = next((editor for editor in
			view.viewport().findChildren(QLineEdit) if editor.isVisible()), None)
		if editor is None:
			continue
		return {
			'type': 'RenameEditor',
			'title': '',
			'text': str(view.model().data(view.currentIndex())),
			'value': editor.text(),
			'buttons': [],
			'font_sizes': {'value': _point_size(editor)},
		}
	return None


def overlay_details(overlay):
	document = QTextDocument()
	document.setHtml(overlay.label.text())
	return {
		'type': 'Overlay',
		'title': '',
		'text': document.toPlainText(),
		'buttons': [button.text().replace('&', '') for button in
			overlay.findChildren(QPushButton)],
	}


def dialog_details(dialog):
	if isinstance(dialog, QProgressDialog):
		return {
			'type': type(dialog).__name__,
			'title': dialog.windowTitle(),
			'text': dialog.labelText(),
			'buttons': [],
			'progress': {
				'value': dialog.value(),
				'maximum': dialog.maximum(),
			},
		}
	if isinstance(dialog, Prompt):
		return {
			'type': type(dialog).__name__,
			'title': dialog.windowTitle(),
			'text': dialog.labelText(),
			'value': None if dialog.is_password() else dialog.textValue(),
			'buttons': [button.text() for button in dialog.findChild(
				QDialogButtonBox, 'buttons'
			).buttons()],
			'font_sizes': prompt_font_sizes(dialog),
		}
	if isinstance(dialog, TextInputPrompt):
		return text_input_details(dialog)
	if isinstance(dialog, Quicksearch):
		return quicksearch_details(dialog)
	checklist = checklist_details(dialog)
	if checklist is not None:
		return checklist
	if not isinstance(dialog, QMessageBox):
		return {
			'type': type(dialog).__name__,
			'title': dialog.windowTitle(),
			'text': '',
			'buttons': [],
		}
	return {
		'type': type(dialog).__name__,
		'title': dialog.windowTitle(),
		'text': dialog.text(),
		'buttons': [button.text() for button in dialog.buttons()],
	}
