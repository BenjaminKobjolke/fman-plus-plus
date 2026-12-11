"""
The thin row of tabs above a pane. It only shows the pane's PaneTabs and
reports clicks: switching and closing tabs is the tab commands' job, so the
bar never changes its current tab on its own. Hidden while there is one tab.
"""
from fman.impl.pane_tabs import PaneTabs, TabState
from fman.url import as_human_readable, basename
from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtWidgets import QTabBar, QWidget

OBJECT_NAME = 'paneTabBar'

class PaneTabBar(QTabBar):

	tab_clicked = pyqtSignal(int)
	tab_double_clicked = pyqtSignal(int)
	tab_close_requested = pyqtSignal(int)

	def __init__(self, parent: QWidget = None):
		super().__init__(parent)
		self.setObjectName(OBJECT_NAME)
		self.setDocumentMode(True)
		self.setExpanding(False)
		# Qt elides tab names at the end when the row runs out of space.
		self.setElideMode(Qt.ElideRight)
		self.setUsesScrollButtons(False)
		# Keys stay with the file list.
		self.setFocusPolicy(Qt.NoFocus)
		self.hide()
	def tabSizeHint(self, index):
		size = super().tabSizeHint(index)
		natural = [
			super(PaneTabBar, self).tabSizeHint(i).width()
			for i in range(self.count())
		]
		if sum(natural) <= self.width():
			return size
		return QSize(_fit_widths(natural, self.width())[index], size.height())
	def sync(self, tabs: PaneTabs) -> None:
		while self.count() > tabs.count:
			self.removeTab(self.count() - 1)
		for index, tab in enumerate(tabs.tabs):
			if index == self.count():
				self.addTab('')
			self.setTabText(index, tab_label(tab))
			self.setTabToolTip(index, as_human_readable(tab.location))
		self.setCurrentIndex(tabs.active_index)
		self.setVisible(tabs.count > 1)
	def mousePressEvent(self, event) -> None:
		if event.button() != Qt.LeftButton:
			super().mousePressEvent(event)
			return
		index = self.tabAt(event.pos())
		if index >= 0:
			self.tab_clicked.emit(index)
	def mouseReleaseEvent(self, event) -> None:
		index = self.tabAt(event.pos())
		if event.button() == Qt.MiddleButton and index >= 0:
			self.tab_close_requested.emit(index)
			return
		super().mouseReleaseEvent(event)
	def mouseDoubleClickEvent(self, event) -> None:
		index = self.tabAt(event.pos())
		if event.button() == Qt.LeftButton and index >= 0:
			self.tab_double_clicked.emit(index)
			return
		super().mouseDoubleClickEvent(event)

def install_tab_bar(pane: QWidget, controller) -> PaneTabBar:
	"""
	Creates the bar, puts it above everything else in the pane and forwards
	its clicks to the controller, which runs the matching tab command.
	"""
	result = PaneTabBar(pane)
	pane.layout().insertWidget(0, result)
	result.tab_clicked.connect(
		lambda index: controller.on_tab_clicked(pane, index)
	)
	result.tab_close_requested.connect(
		lambda index: controller.on_tab_close_requested(pane, index)
	)
	result.tab_double_clicked.connect(
		lambda index: controller.on_tab_double_clicked(pane, index)
	)
	return result

def _fit_widths(natural: list[int], available: int) -> list[int]:
	"""
	Narrow tabs keep their natural width; the widest share what is left
	equally, so only their titles get elided.
	"""
	remaining = available
	cap = max(natural)
	for done, width in enumerate(sorted(natural)):
		share = remaining // (len(natural) - done)
		if width > share:
			cap = share
			break
		remaining -= width
	return [min(width, cap) for width in natural]

def tab_label(tab: TabState) -> str:
	if tab.name:
		return tab.name
	# Roots like drives:// have no folder name.
	return basename(tab.location) or as_human_readable(tab.location)
