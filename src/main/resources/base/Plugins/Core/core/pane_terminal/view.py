"""Qt view that paints a pyte screen and forwards input to a pseudo-terminal shell."""
from core.pane_terminal.keys import SHIFT, clipboard_action, \
	terminal_modifiers, vt_sequence
from core.pane_terminal.session import TerminalSession, follow_target
from core.pane_terminal.snapshot import TerminalSnapshot, limit_snapshot_rows
from core.settings import SETTINGS_FILE, get_setting
from core.textviewer_zoom import DECREASE_COMMAND, INCREASE_COMMAND
from core.viewer_navigation import open_viewer_palette
from core.viewer_pane_commands import pane_command_actions, pane_command_for
from fman import DirectoryPane, PLATFORM
from fman.impl.util.qt.thread import run_in_main_thread
from fman.impl.util.qt.key_event import QtKeyEvent
from PyQt5.QtCore import QEvent, QPoint, QTimer, Qt
from PyQt5.QtGui import (
	QColor, QFontDatabase, QFontMetrics, QKeyEvent, QMouseEvent, QPainter,
	QPaintEvent,
	QResizeEvent, QWheelEvent,
)
from PyQt5.QtWidgets import QApplication, QWidget
from typing import Callable
import pyte


_ANSI = (
	'#000000', '#cd0000', '#00cd00', '#cdcd00', '#0000ee', '#cd00cd',
	'#00cdcd', '#e5e5e5', '#7f7f7f', '#ff0000', '#00ff00', '#ffff00',
	'#5c5cff', '#ff00ff', '#00ffff', '#ffffff',
)
_ANSI_NAMES = dict(zip(
	('black', 'red', 'green', 'brown', 'blue', 'magenta', 'cyan', 'white',
	 'brightblack', 'brightred', 'brightgreen', 'brightbrown', 'brightblue',
	 'brightmagenta', 'brightcyan', 'brightwhite'),
	_ANSI,
))


class PaneTerminalView(QWidget):
	"""A focusable terminal screen mounted in a directory pane."""

	def __init__(
		self, pane: DirectoryPane, url: str, bg: str, fg: str,
		on_close: Callable[[], None], font_size: int | None = None,
	) -> None:
		super().__init__()
		self._pane = pane
		self._url = url
		self._bg = bg
		self._fg = fg
		self._on_close = on_close
		self._closing = False
		self._selection = None
		self.setFocusPolicy(Qt.StrongFocus)
		self.setStyleSheet(
			'PaneTerminalView { color: %s; background-color: %s; }' % (fg, bg)
		)
		self._screen = pyte.HistoryScreen(80, 24, history=5000)
		self._stream = pyte.ByteStream(self._screen)
		self._last_cwd = ''
		self._idle_timer = QTimer(self)
		self._idle_timer.setSingleShot(True)
		self._idle_timer.setInterval(300)
		self._idle_timer.timeout.connect(self._remember_cwd)
		self._session = TerminalSession(
			self._path_from_url(url), self._receive_output, self._shell_exited
		)
		self.set_font_size(font_size)

	def set_font_size(self, size: int | None) -> None:
		"""Zoom with the panes; None means the system fixed font's own size."""
		self._font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
		if size is not None:
			self._font.setPointSize(size)
		self.setFont(self._font)
		# From the painted font, not the widget's: fman's stylesheet sets a
		# font of its own, which would size the cells for other glyphs.
		# With self as the device, for the DPI of the widget's own screen.
		self._metrics = QFontMetrics(self._font, self)
		self._cell_width = self._metrics.horizontalAdvance('M')
		self._cell_height = self._metrics.height()
		self._fit_grid()
		self.update()

	@property
	def session(self) -> TerminalSession:
		return self._session

	@property
	def last_cwd(self) -> str:
		return self._last_cwd or self._session.last_cwd

	def get_location(self) -> str:
		return self._url

	@run_in_main_thread
	def terminal_state(self) -> TerminalSnapshot:
		"""Return a bounded snapshot of the screen used by the terminal painter."""
		rows = tuple(
			''.join(
				self._screen.buffer.get(row, {}).get(column).data
				if column in self._screen.buffer.get(row, {}) else ' '
				for column in range(self._screen.columns)
			).rstrip()
			for row in range(self._screen.lines)
		)
		rows, truncated = limit_snapshot_rows(rows)
		cwd = self._session.cwd() or self.last_cwd or None
		cursor = self._screen.cursor
		return TerminalSnapshot(
			self._session.pid, cwd,
			self._screen.columns, self._screen.lines,
			cursor.x, cursor.y, rows, truncated,
		)

	@staticmethod
	def _path_from_url(url: str) -> str:
		from fman.url import as_human_readable
		return as_human_readable(url)

	@run_in_main_thread
	def _receive_output(self, data: bytes) -> None:
		self._stream.feed(data)
		self.update()
		self._idle_timer.start()

	@run_in_main_thread
	def _remember_cwd(self) -> None:
		cwd = self._session.cwd()
		if cwd:
			self._last_cwd = cwd

	@run_in_main_thread
	def _shell_exited(self) -> None:
		if self._closing:
			return
		if get_setting(SETTINGS_FILE, 'pane_terminal_follow_cwd', True):
			target = follow_target(self._url, self.last_cwd)
			if target:
				self._pane.set_path(target)
		self._on_close()

	def close_terminal(self, follow: bool = True) -> None:
		if self._closing:
			return
		self._closing = True
		target = None
		if follow:
			target = follow_target(self._url, self._session.cwd() or self.last_cwd)
		self._session.terminate()
		self._on_close()
		if target:
			self._pane.set_path(target)

	def _cell_color(self, value: str | None, default: str) -> QColor:
		if value in ('default', None):
			return QColor(default)
		if value.startswith('#'):
			return QColor(value)
		if len(value) == 6 and all(char in '0123456789abcdefABCDEF' for char in value):
			return QColor('#' + value)
		if value in _ANSI_NAMES:
			return QColor(_ANSI_NAMES[value])
		return QColor(default)

	def _text(
		self, painter: QPainter, row: int, column: int, cell: pyte.screens.Char
	) -> None:
		fg = self._cell_color(cell.fg, self._fg)
		bg = self._cell_color(cell.bg, self._bg)
		if cell.reverse:
			fg, bg = bg, fg
		painter.fillRect(
			column * self._cell_width, row * self._cell_height,
			self._cell_width, self._cell_height, bg,
		)
		painter.setPen(fg)
		font = self._font
		font.setBold(cell.bold)
		painter.setFont(font)
		painter.drawText(
			column * self._cell_width,
			(row + 1) * self._cell_height - self._metrics.descent(),
			cell.data,
		)

	def paintEvent(self, event: QPaintEvent) -> None:
		painter = QPainter(self)
		painter.fillRect(event.rect(), QColor(self._bg))
		# The whole rect was cleared above, so every row must be drawn again.
		for row in range(self._screen.lines):
			if row not in self._screen.buffer:
				continue
			for column, cell in self._screen.buffer[row].items():
				self._text(painter, row, column, cell)
		self._paint_selection(painter)
		cursor = self._screen.cursor
		if not cursor.hidden:
			x, y = cursor.x * self._cell_width, cursor.y * self._cell_height
			painter.fillRect(
				x, y, self._cell_width, self._cell_height, QColor(self._fg)
			)
			cell = self._screen.buffer.get(cursor.y, {}).get(cursor.x)
			painter.setPen(QColor(self._bg))
			painter.drawText(
				x, y + self._metrics.ascent(), cell.data if cell else ' '
			)
		self._screen.dirty.clear()

	def _paint_selection(self, painter: QPainter) -> None:
		if self._selection is None:
			return
		start, end = sorted(self._selection)
		for index in range(start, end + 1):
			col, row = index % self._screen.columns, index // self._screen.columns
			painter.fillRect(
				col * self._cell_width, row * self._cell_height,
				self._cell_width, self._cell_height, QColor('#4477aa'),
			)
			cell = self._screen.buffer.get(row, {}).get(col)
			painter.setPen(QColor('#ffffff'))
			painter.drawText(
				col * self._cell_width,
				(row + 1) * self._cell_height - self._metrics.descent(),
				cell.data if cell else ' ',
			)

	def resizeEvent(self, event: QResizeEvent) -> None:
		super().resizeEvent(event)
		self._fit_grid()

	def _fit_grid(self) -> None:
		cols = max(1, self.width() // max(1, self._cell_width))
		rows = max(1, self.height() // max(1, self._cell_height))
		self._screen.resize(lines=rows, columns=cols)
		self._session.resize(cols, rows)

	def event(self, event: QEvent) -> bool:
		if event.type() == QEvent.ShortcutOverride:
			if self._is_fman_chord(event):
				# Not claimed, so app shortcuts such as Cmd+Q still work.
				return super().event(event)
			event.accept()
			return True
		return super().event(event)

	@staticmethod
	def _is_fman_chord(event: QKeyEvent) -> bool:
		"""
		A macOS Cmd chord other than copy and paste: the shell never sees
		Cmd (terminal_modifiers), so it belongs to fman.
		"""
		if PLATFORM != 'Mac':
			return False
		modifiers = int(event.modifiers())
		return terminal_modifiers(modifiers, True) is None and \
			clipboard_action(event.key(), modifiers, True) is None

	def focusNextPrevChild(self, _next: bool) -> bool:
		return False

	def keyPressEvent(self, event: QKeyEvent) -> None:
		key_event = QtKeyEvent(
			event.key(), event.modifiers(), event.nativeScanCode()
		)
		is_fman_chord = self._is_fman_chord(event)
		# The terminal shares the pane font size. Other viewers own their zoom.
		if is_fman_chord:
			command = pane_command_for(
				self._pane, key_event, (INCREASE_COMMAND, DECREASE_COMMAND)
			)
		else:
			command = pane_command_for(self._pane, key_event)
		if command == 'toggle_terminal_in_pane':
			self._pane.run_command('toggle_terminal_in_pane')
			return
		if is_fman_chord:
			# Like the viewers: Cmd+Shift+P opens a palette of the commands
			# usable in a viewer, such a command's own chord runs it, and any
			# other chord goes on to the widgets around the terminal.
			if event.key() == Qt.Key_P and \
					event.modifiers() & Qt.ShiftModifier:
				open_viewer_palette(lambda: pane_command_actions(
					self._pane, self._pane.run_command
				))
			elif command is None:
				event.ignore()
			else:
				self._pane.run_command(command)
			return
		modifiers = int(event.modifiers())
		mac = PLATFORM == 'Mac'
		action = clipboard_action(event.key(), modifiers, mac)
		if action == 'copy':
			QApplication.clipboard().setText(self._selected_text())
		elif action == 'paste':
			text = QApplication.clipboard().text()
			if 2004 in self._screen.mode:
				text = '\x1b[200~' + text + '\x1b[201~'
			self._session.write(text.encode('utf-8'))
		elif modifiers & SHIFT and event.key() == Qt.Key_PageUp:
			self._screen.prev_page()
			self.update()
		elif modifiers & SHIFT and event.key() == Qt.Key_PageDown:
			self._screen.next_page()
			self.update()
		else:
			shell_modifiers = terminal_modifiers(modifiers, mac)
			if shell_modifiers is not None:
				self._session.write(vt_sequence(
					event.key(), shell_modifiers, event.text(), mac
				))

	def _selected_text(self) -> str:
		if self._selection is None:
			return ''
		start, end = sorted(self._selection)
		start_row, start_col = divmod(start, self._screen.columns)
		end_row, end_col = divmod(end, self._screen.columns)
		lines = []
		for row in range(start_row, end_row + 1):
			first = start_col if row == start_row else 0
			last = end_col if row == end_row else self._screen.columns - 1
			cells = self._screen.buffer.get(row, {})
			lines.append(''.join(
				cells[col].data if col in cells else ' '
				for col in range(first, last + 1)
			).rstrip())
		return '\n'.join(lines)

	def _cell_at(self, pos: QPoint) -> int:
		col = max(0, min(self._screen.columns - 1, pos.x() // self._cell_width))
		row = max(0, min(self._screen.lines - 1, pos.y() // self._cell_height))
		return row * self._screen.columns + col

	def mousePressEvent(self, event: QMouseEvent) -> None:
		if event.button() == Qt.LeftButton:
			self._selection = (self._cell_at(event.pos()),) * 2
			self.update()

	def mouseMoveEvent(self, event: QMouseEvent) -> None:
		if self._selection is not None:
			self._selection = (self._selection[0], self._cell_at(event.pos()))
			self.update()

	def wheelEvent(self, event: QWheelEvent) -> None:
		if event.angleDelta().y() > 0:
			self._screen.prev_page()
		else:
			self._screen.next_page()
		self.update()

