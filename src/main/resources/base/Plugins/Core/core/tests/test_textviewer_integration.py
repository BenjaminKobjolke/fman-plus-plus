import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from core.textviewer import show_text_viewer
from core.textviewer_pane import confirm_close
from core.textviewer_save import save
from fman import YES
from fman.url import as_url
from pathlib import Path
from PyQt5.QtWidgets import QApplication, QVBoxLayout, QWidget
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch


_APP = QApplication.instance() or QApplication([])


class _LocationBar:
	def set_location(self, location):
		self.location = location


class _Pane:
	def __init__(self):
		self._widget = QWidget()
		self._widget._location_bar = _LocationBar()
		self._mounted = None
		self.status_messages = []

	def get_mounted_widget(self):
		return self._mounted

	def unmount_widget(self):
		self._mounted = None

	def get_colors(self):
		return '#ffffff', '#000000'

	def mount_widget(self, view, focus=True, location=None):
		self._mounted = view
		if location is not None:
			self._widget._location_bar.set_location(location)
			self._widget._mounted_location = location

	def show_status_message(self, text, timeout_secs=None):
		self.status_messages.append(text)

	def run_command(self, name):
		pass


class _HostedPane(_Pane):
	"""Mounts into a shown, sized widget, so the view gets a real viewport."""
	def __init__(self):
		super().__init__()
		self.host = QWidget()
		self.host.resize(600, 600)
		QVBoxLayout(self.host)
		self.host.show()

	def mount_widget(self, view, focus=True, location=None):
		super().mount_widget(view, focus, location)
		self.host.layout().addWidget(view)


class TextViewerIntegrationTest(TestCase):
	def test_open_edit_and_save_json_keeps_pretty_text(self):
		with TemporaryDirectory() as folder:
			path = Path(folder) / 'sample.json'
			path.write_text('{"name":"Ada","count":2}', encoding='utf-8')
			pane = _Pane()
			show_text_viewer(pane, as_url(str(path)))
			view = pane._mounted

			self.assertEqual(
				'{\n  "name": "Ada",\n  "count": 2\n}',
				view.toPlainText(),
			)
			view._enter_edit_mode()
			self.assertFalse(view.document().isModified())
			self.assertIn('Save reformats the file', pane.status_messages[-1])
			with patch('core.textviewer_save.notify_file_changed'):
				save(view)
			self.assertEqual(
				'{\n  "name": "Ada",\n  "count": 2\n}',
				path.read_text(encoding='utf-8'),
			)

	def test_save_writes_the_copy_back_into_its_archive(self):
		# Viewing a file inside a zip shows a temp copy (core/commands/util.py
		# local_copy); Save must also update the entry in the archive.
		with TemporaryDirectory() as folder:
			path = Path(folder) / 'README.txt'
			path.write_text('old', encoding='utf-8')
			pane = _Pane()
			show_text_viewer(pane, as_url(str(path)))
			view = pane._mounted
			view._enter_edit_mode()
			view.setPlainText('new')
			with patch('core.textviewer_save.notify_file_changed'), \
					patch('core.textviewer_save.write_back_now') as write_back:
				save(view)
			write_back.assert_called_once_with(as_url(str(path)))
			self.assertEqual('new', path.read_text(encoding='utf-8'))

	def test_closing_with_unsaved_edits_can_save_them(self):
		with TemporaryDirectory() as folder:
			path = Path(folder) / 'notes.txt'
			path.write_text('old', encoding='utf-8')
			pane = _Pane()
			show_text_viewer(pane, as_url(str(path)))
			view = pane._mounted
			view._enter_edit_mode()
			view.setPlainText('new')
			view.document().setModified(True)
			with patch('core.textviewer_pane.show_alert', return_value=YES), \
					patch('core.textviewer_save.notify_file_changed'):
				self.assertTrue(confirm_close(view))
			self.assertEqual('new', path.read_text(encoding='utf-8'))

	def test_line_selects_and_shows_that_line(self):
		with TemporaryDirectory() as folder:
			path = Path(folder) / 'lines.txt'
			path.write_text(
				''.join('line %d\n' % n for n in range(1, 51)), encoding='utf-8'
			)
			pane = _Pane()
			show_text_viewer(pane, as_url(str(path)), line=30)
			cursor = pane._mounted.textCursor()

			self.assertEqual(29, cursor.blockNumber())
			self.assertEqual('line 30', cursor.selectedText())

	def test_line_past_the_end_goes_to_the_last_line(self):
		with TemporaryDirectory() as folder:
			path = Path(folder) / 'short.txt'
			path.write_text('a\nb', encoding='utf-8')
			pane = _Pane()
			show_text_viewer(pane, as_url(str(path)), line=9)

			self.assertEqual(1, pane._mounted.textCursor().blockNumber())

	def test_line_shows_json_in_its_original_formatting(self):
		with TemporaryDirectory() as folder:
			path = Path(folder) / 'sample.json'
			raw = '{"name":"Ada",\n"count":2}'
			path.write_text(raw, encoding='utf-8')
			pane = _Pane()
			show_text_viewer(pane, as_url(str(path)), line=2)
			view = pane._mounted

			self.assertEqual(raw, view.toPlainText())
			self.assertEqual('"count":2}', view.textCursor().selectedText())

	def test_rename_updates_syntax_lexer_for_new_extension(self):
		with TemporaryDirectory() as folder:
			path = Path(folder) / 'sample.json'
			path.write_text('{"name":"Ada"}', encoding='utf-8')
			pane = _Pane()
			show_text_viewer(pane, as_url(str(path)))
			view = pane._mounted
			self.assertEqual(as_url(str(path)), pane._widget._location_bar.location)

			new_path = Path(folder) / 'sample.unknownext'
			new_url = as_url(str(new_path))
			view._on_renamed(new_url)

			self.assertEqual(str(new_path), view._syntax._highlighter._path)
			self.assertEqual([], view._syntax._highlighter._spans)
			self.assertEqual(new_url, pane._widget._location_bar.location)

	def test_line_is_centered_in_a_long_file(self):
		view = self._open_hosted_line(200)
		cursor_y = view.cursorRect().center().y()
		height = view.viewport().height()
		self.assertLess(abs(cursor_y - height / 2), height * 0.2)

	def test_line_near_the_start_stays_at_its_place(self):
		# The viewer cannot scroll above line 1, so such a line is not centered.
		view = self._open_hosted_line(6)
		self.assertEqual(0, view.firstVisibleBlock().blockNumber())

	def _open_hosted_line(self, line):
		folder = TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		path = Path(folder.name) / 'long.txt'
		path.write_text(
			''.join('line %d\n' % n for n in range(1, 401)), encoding='utf-8'
		)
		pane = _HostedPane()
		self.addCleanup(pane.host.close)
		show_text_viewer(pane, as_url(str(path)), line=line)
		for _ in range(5):
			_APP.processEvents()
		return pane._mounted
