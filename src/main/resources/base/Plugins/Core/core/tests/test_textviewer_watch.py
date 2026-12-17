import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from core.tests.test_textviewer_integration import _Pane
from core.textviewer import show_text_viewer
from fman.url import as_url
from pathlib import Path
from PyQt5.QtWidgets import QApplication
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import TestCase


_APP = QApplication.instance() or QApplication([])


class _ViewerPane(_Pane):
	def mount_widget(self, view, focus=True, location=None):
		super().mount_widget(view, focus=focus)


class TextViewerWatchTest(TestCase):
	def setUp(self):
		self.folder = TemporaryDirectory()
		self.addCleanup(self.folder.cleanup)
		self.path = Path(self.folder.name) / 'log.txt'
		self.path.write_text('initial\n', encoding='utf-8')
		self.pane = _ViewerPane()
		show_text_viewer(self.pane, as_url(str(self.path)))
		self.view = self.pane._mounted

	def _until(self, predicate, timeout=2):
		deadline = monotonic() + timeout
		while monotonic() < deadline:
			_APP.processEvents()
			if predicate():
				return True
		return predicate()

	def _tail(self):
		from core.textviewer_watch import start_auto_reload
		start_auto_reload(self.view, tail=True)

	def _wait_for_polls(self, count):
		# Connected after the watcher's own slot, so it runs once that poll is done.
		polls = []
		self.view._watcher.timeout.connect(lambda: polls.append(None))
		self.assertTrue(self._until(lambda: len(polls) >= count, timeout=5))

	def test_tail_reads_flush_from_open_writer(self):
		self._tail()
		with self.path.open('a', encoding='utf-8') as writer:
			writer.write('flushed line\n')
			writer.flush()
			self.assertTrue(self._until(
				lambda: 'flushed line' in self.view.toPlainText()
			))

	def test_recreated_file_is_followed_after_missing_tick(self):
		self._tail()
		self.path.unlink()
		self._wait_for_polls(1)
		self.assertEqual('initial\n', self.view.toPlainText())
		self.path.write_text('recreated\n', encoding='utf-8')
		self.assertTrue(self._until(lambda: self.view.toPlainText() == 'recreated\n'))

	def test_unchanged_file_does_not_reload(self):
		self._tail()
		self.view.setPlainText('sentinel')
		self._wait_for_polls(2)
		self.assertEqual('sentinel', self.view.toPlainText())

	def test_unsaved_edits_are_kept_and_reported_once(self):
		self._tail()
		self.view._enter_edit_mode()
		self.view.setPlainText('local edits')
		self.view.document().setModified(True)
		self.path.write_text('disk change\n', encoding='utf-8')
		message = 'File changed on disk (not reloaded)'
		self.assertTrue(self._until(
			lambda: self.pane.status_messages[-1:] == [message]
		))
		self.assertEqual('local edits', self.view.toPlainText())
		self.assertEqual(1, self.pane.status_messages.count(message))

	def test_turning_auto_reload_off_stops_reload(self):
		from core.textviewer_watch import start_auto_reload, stop_auto_reload
		start_auto_reload(self.view, tail=False)
		stop_auto_reload(self.view)
		self.path.write_text('disk change\n', encoding='utf-8')
		_APP.processEvents()
		self.assertEqual('initial\n', self.view.toPlainText())

	def test_rewatch_uses_new_path(self):
		from core.textviewer_watch import rewatch, start_auto_reload
		start_auto_reload(self.view, tail=False)
		new_path = Path(self.folder.name) / 'new.txt'
		new_path.write_text('new initial\n', encoding='utf-8')
		self.view._path = str(new_path)
		rewatch(self.view)
		new_path.write_text('updated\n', encoding='utf-8')
		self.assertTrue(self._until(lambda: self.view.toPlainText() == 'updated\n'))
