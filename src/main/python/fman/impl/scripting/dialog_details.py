"""Read-only text and font-size readouts for fman's in-window dialogs."""

from dataclasses import asdict

from PyQt5.QtWidgets import (
	QAbstractItemView, QDialogButtonBox, QLabel, QLineEdit, QPlainTextEdit,
)

from fman.impl.scripting.quicksearch_readout import quicksearch_list_readout


def _point_size(widget):
	if widget is None or widget.isHidden():
		return None
	widget.ensurePolished()
	return widget.font().pointSizeF()


def quicksearch_details(dialog):
	header = dialog.findChild(QLabel, 'header')
	footer = dialog.findChild(QLabel, 'footer')
	query = dialog.focusProxy()
	result = {
		'type': type(dialog).__name__,
		'title': header.text() if header and header.isVisible() else '',
		'text': footer.text() if footer else '',
		'value': query.text(),
		'buttons': [],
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


def rename_editor_details(window):
	for view in window.findChildren(QAbstractItemView):
		if view.state() != QAbstractItemView.EditingState:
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
