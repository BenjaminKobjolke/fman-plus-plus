"""Capture demo stills before a pending search or filter can update its rows."""

import logging
from dataclasses import dataclass
from typing import Optional

from automated_screenshot_connector import DemoClient
from PyQt5.QtCore import QEvent
from PyQt5.QtWidgets import QApplication, QWidget

from fman.impl.scripting.automation import AutomationActions
from fman.impl.util.qt.key_events import post_chord, post_text


@dataclass(frozen=True)
class CaptureWhileWaiting:
	"""Type text and capture the waiting UI before its results arrive."""

	text: str
	still: str
	press_return: bool = False


def capture_while_waiting(
	step: CaptureWhileWaiting, target: QWidget, client: DemoClient,
	screenshots: AutomationActions,
) -> bool:
	post_text(target, step.text)
	# Deliver the keys without running the event loop so timers and queued
	# search results cannot update the rows before the still.
	QApplication.sendPostedEvents(target)
	if not _is_waiting(target):
		logging.getLogger(__name__).error(
			'Cannot capture %s: no pending typing delay after typing %r',
			step.still, step.text,
		)
		return False
	# Let labels and the filter box resize for the still without running timers.
	QApplication.sendPostedEvents(None, QEvent.LayoutRequest)
	client.send_screenshot(step.still, png=screenshots.screenshot_png())
	if step.press_return:
		post_chord(target, 'Return')
		QApplication.sendPostedEvents(target)
	return True


def _is_waiting(widget: Optional[QWidget]) -> bool:
	from fman.impl.quicksearch import Quicksearch
	from fman.impl.widgets import DirectoryPaneWidget

	while widget is not None:
		if isinstance(widget, Quicksearch):
			hold = widget._typing_hold
			return bool(widget._curr_items) and (
				widget._pending or (hold is not None and hold.active)
			)
		if isinstance(widget, DirectoryPaneWidget):
			bar = widget._filter_bar
			return bar.isVisible() and bar._typing_delay.isActive()
		widget = widget.parentWidget()
	return False
