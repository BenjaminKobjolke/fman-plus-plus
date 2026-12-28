"""Checklist dialog for shortcut changes requested by a plugin."""
from typing import TYPE_CHECKING

from PyQt5 import sip
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
	QApplication, QDialog, QDialogButtonBox, QListWidget,
	QListWidgetItem, QVBoxLayout, QWidget,
)

from fman.impl.util.qt.thread import run_in_main_thread
from fman.impl.wrapped_label import WrappedLabel

if TYPE_CHECKING:
	from core.plugin_binding_conflicts import BindingConflict


@run_in_main_thread
def show_plugin_binding_conflict_dialog(
		plugin_name: str,
		conflicts: list['BindingConflict'],
	) -> list['BindingConflict'] | None:
	"""Present the checklist on Qt's thread and return accepted choices."""
	dialog = None
	try:
		dialog = PluginBindingConflictDialog(plugin_name, conflicts)
		if dialog.exec_() != QDialog.Accepted:
			return None
		return dialog.refused_conflicts()
	finally:
		if dialog is not None and (
				not isinstance(dialog, QDialog) or not sip.isdeleted(dialog)):
			dialog.deleteLater()


class PluginBindingConflictDialog(QDialog):
	def __init__(
			self,
			plugin_name: str,
			conflicts: list['BindingConflict'],
			parent: QWidget | None = None,
		) -> None:
		if parent is None:
			parent = QApplication.activeWindow()
			while isinstance(parent, QDialog):
				parent = parent.parentWidget()
		super().__init__(parent)
		self.setWindowTitle('Plugin %s changes shortcuts' % plugin_name)
		layout = QVBoxLayout(self)
		layout.addWidget(WrappedLabel(
			'Plugin %s wants to change these shortcuts:' % plugin_name, self
		))
		layout.addWidget(WrappedLabel(
			'Unticked shortcuts keep their current command:', self
		))
		self._list = QListWidget(self)
		for conflict in conflicts:
			text = '%s: %s → %s' % (
				conflict.shortcut, conflict.current_command,
				conflict.plugin_command,
			)
			item = QListWidgetItem(text, self._list)
			item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
			item.setCheckState(Qt.Checked)
			item.setData(Qt.UserRole, conflict)
		self._list.setMinimumWidth(
			max(self._list.sizeHintForColumn(index)
				for index in range(self._list.count())) + 88
		)
		layout.addWidget(self._list)
		buttons = QDialogButtonBox(
			QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self
		)
		buttons.accepted.connect(self.accept)
		buttons.rejected.connect(self.reject)
		layout.addWidget(buttons)

	def refused_conflicts(self) -> list['BindingConflict']:
		return [
			self._list.item(index).data(Qt.UserRole)
			for index in range(self._list.count())
			if self._list.item(index).checkState() == Qt.Unchecked
		]
