"""Resize and place the main window for UI automation."""

from dataclasses import dataclass

from PyQt5.QtWidgets import QApplication, QWidget


class UnknownScreen(Exception):
	"""Raised when a requested screen index does not exist."""

	def __init__(self, screen_count):
		self.screen_count = screen_count
		super().__init__(screen_count)


@dataclass(frozen=True)
class WindowSize:
	width: int
	height: int
	available_width: int
	available_height: int
	screen_index: int | None = None
	hwnd: int | None = None


def resize_window(main_window: QWidget, width: int, height: int,
		x: int | None = None, y: int | None = None,
		screen: int | None = None) -> WindowSize:
	screens = QApplication.screens()
	if screen is not None:
		if screen < 0 or screen >= len(screens):
			raise UnknownScreen(len(screens))
		target_screen = screens[screen]
		available = target_screen.availableGeometry()
	main_window.showNormal()
	main_window.resize(width, height)
	if screen is not None:
		main_window.move(
			available.x() + (available.width() - width) // 2,
			available.y() + (available.height() - height) // 2,
		)
	elif x is not None or y is not None:
		current = main_window.frameGeometry().topLeft()
		main_window.move(current.x() if x is None else x,
			current.y() if y is None else y)
		target_screen = main_window.screen() or QApplication.primaryScreen()
		available = target_screen.availableGeometry()
	else:
		main_window.center_on_screen()
		target_screen = main_window.screen() or QApplication.primaryScreen()
		available = target_screen.availableGeometry()
	size = main_window.size()
	hwnd = None
	if QApplication.platformName().lower() == 'windows':
		hwnd = int(main_window.winId())
	return WindowSize(
		size.width(), size.height(),
		available.width(), available.height(),
		screens.index(target_screen) if target_screen in screens else None,
		hwnd,
	)
