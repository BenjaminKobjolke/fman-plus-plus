"""
File-change watching for the text viewer (core/textviewer.py) - auto-reload
and tail mode. Split out of core/textviewer.py to stay under the project's
300-line file cap. Like core/textviewer_reload.py, the toggle/start/stop/
on_file_changed functions operate directly on the PaneTextView instance
(`view`) passed in - see core/textviewer_pane.py's confirm_close for the
same pattern.
"""
from core.textviewer_reload import reload_from_disk, scroll_to_end
from core.viewer_status import viewer_status
import os

from PyQt5.QtCore import QTimer

_POLL_INTERVAL_MS = 500

def start_watch(path, on_changed, parent):
	"""
	Polls `path` and calls `on_changed()` when its modification time or size
	changes. `parent` owns the timer's lifetime. Returns the started QTimer, or
	None if path is falsy.
	"""
	if not path:
		return None
	try:
		stat = os.stat(path)
		last_signature = (stat.st_mtime_ns, stat.st_size)
	except OSError:
		last_signature = None
	timer = QTimer(parent)
	timer.setInterval(_POLL_INTERVAL_MS)
	def _poll():
		nonlocal last_signature
		try:
			stat = os.stat(path)
			signature = (stat.st_mtime_ns, stat.st_size)
		except OSError:
			return
		if last_signature is None:
			last_signature = signature
		elif signature != last_signature:
			last_signature = signature
			on_changed()
	timer.timeout.connect(_poll)
	timer.start()
	return timer

def toggle_auto_reload(view):
	if view._watcher is not None and not view._tail:
		stop_auto_reload(view)
	else:
		start_auto_reload(view, tail=False)

def toggle_tail(view):
	if view._watcher is not None and view._tail:
		stop_auto_reload(view)
	else:
		start_auto_reload(view, tail=True)

def reload_actions(view):
	"""Palette rows for file watching, or none for text without a file."""
	if view._path is None:
		return []
	watching = view._watcher is not None
	auto_label = (
		'Disable auto-reload' if watching and not view._tail
		else 'Enable auto-reload'
	)
	tail_label = (
		'Disable tail mode' if watching and view._tail
		else 'Enable tail mode (follow end)'
	)
	return [
		(auto_label, lambda: toggle_auto_reload(view), '', 'text_toggle_auto_reload'),
		(tail_label, lambda: toggle_tail(view), '', 'text_toggle_tail'),
	]

def _watch_view(view):
	return start_watch(view._path, lambda: on_file_changed(view), view)

def rewatch(view):
	"""
	Re-points an active timer at view._path after a rename. A no-op when
	nothing is being watched.
	"""
	if view._watcher is None:
		return
	view._watcher.stop()
	view._watcher.deleteLater()
	view._watcher = _watch_view(view)

def start_auto_reload(view, tail):
	if view._watcher is None:
		view._watcher = _watch_view(view)
	view._tail = tail
	viewer_status(view._nav.pane, 'Tail mode on' if tail else 'Auto-reload on')
	if tail:
		scroll_to_end(view)

def stop_auto_reload(view):
	view._watcher.stop()
	view._watcher.deleteLater()
	view._watcher = None
	view._tail = False
	viewer_status(view._nav.pane, 'Auto-reload off')

def on_file_changed(view):
	if view._editing and view.document().isModified():
		viewer_status(view._nav.pane, 'File changed on disk (not reloaded)')
		return
	if not os.path.exists(view._path):
		return  # The file may be temporarily missing during replacement.
	reload_from_disk(view, tail=view._tail)
