"""Checklist dialog for shortcut changes requested by a plugin."""
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
	QApplication, QDialog, QDialogButtonBox, QLabel, QListWidget,
	QListWidgetItem, QVBoxLayout,
)


class PluginBindingConflictDialog(QDialog):
	def __init__(self, plugin_name, conflicts, parent=None):
		super().__init__(parent or QApplication.activeWindow())
		self.setWindowTitle('Plugin %s changes shortcuts' % plugin_name)
		layout = QVBoxLayout(self)
		layout.addWidget(QLabel(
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

	def refused_conflicts(self):
		return [
			self._list.item(index).data(Qt.UserRole)
			for index in range(self._list.count())
			if self._list.item(index).checkState() == Qt.Unchecked
		]
