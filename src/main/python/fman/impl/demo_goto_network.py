"""Bounded UI observations and fixture ownership for the network Go To demo."""

import json
import os
from pathlib import Path
import time

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication, QMessageBox, QWidget

from fman.impl.demo_goto_network_fixture import activate_network_demo_fixture
from fman.impl.demo_goto_network_steps import (
	CleanupNetworkDemo, PrepareNetworkDemo,
)


POLL_INTERVAL_MS = 100


class NetworkGoToDemo:
	"""Poll actual Qt state, capture it, and restore demo-only fixture state."""

	def __init__(self, window, client, screenshots, advance, fail, plugin_support):
		self._window = window
		self._client = client
		self._screenshots = screenshots
		self._advance = advance
		self._fail = fail
		self._plugin_support = plugin_support
		self._fixture = None
		self._timer = QTimer()
		self._timer.setInterval(POLL_INTERVAL_MS)
		self._timer.timeout.connect(self._poll)
		self._step = None
		self._deadline = 0
		app = QApplication.instance()
		if app is not None:
			app.aboutToQuit.connect(self.stop)

	def run(self, step):
		if isinstance(step, PrepareNetworkDemo):
			try:
				self._fixture = activate_network_demo_fixture(
					step.demo_id, os.environ['FMAN_DATA_DIRECTORY'])
			except Exception:
				self._fail()
				return
			self._advance()
		elif isinstance(step, CleanupNetworkDemo):
			self.stop()
			self._advance()
		else:
			self._step = step
			self._deadline = time.monotonic() + step.timeout_s
			self._poll()
			if self._step is not None:
				self._timer.start()

	def stop(self):
		self._timer.stop()
		self._step = None
		if self._fixture is not None:
			self._fixture.close()
			self._fixture = None

	def _poll(self):
		step = self._step
		if step is None:
			self._timer.stop()
			return
		if self._state_is_visible(step.state):
			self._timer.stop()
			self._step = None
			self._client.send_screenshot(
				step.name, png=self._screenshots.screenshot_png())
			self._advance()
		elif time.monotonic() >= self._deadline:
			self.stop()
			self._fail()

	def _state_is_visible(self, expected):
		if expected.startswith('alert:'):
			text = expected.partition(':')[2]
			return any(
				text in widget.text() for widget in QApplication.topLevelWidgets()
				if isinstance(widget, QMessageBox) and widget.isVisible())
		if expected.startswith('search:'):
			query = expected.partition(':')[2]
			return any(
				query in widget.windowTitle()
				for widget in QApplication.topLevelWidgets()
				if isinstance(widget, QWidget) and widget.isVisible())
		panes = self._plugin_support.get_panes()
		if not panes:
			return False
		pane = panes[0]
		path = pane.get_path()
		if expected.startswith('path:'):
			return path == expected.partition(':')[2]
		if expected.startswith('listing:'):
			wanted = set(expected.partition(':')[2].split(','))
			return wanted.issubset({item.name for item in pane.get_items()})
		if expected == 'history':
			visited = (
				Path(os.environ['FMAN_DATA_DIRECTORY'])
				/ 'Plugins/User/Settings/Visited Paths.json')
			try:
				saved_paths = json.loads(visited.read_text(encoding='utf-8'))
				return set(saved_paths) >= set(self._fixture.visited_paths)
			except (OSError, ValueError, AttributeError):
				return False
		return False
