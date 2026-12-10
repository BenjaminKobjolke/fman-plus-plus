"""
The Windows half of window glass: whether this machine can show the acrylic
backdrop, whether glass applies right now, and switching the backdrop on a
window. The pure rules (levels, tint alphas) are fman.impl.glass.
"""

from fbs_runtime.platform import is_windows
from fman.impl.glass import OFF

import ctypes
import logging
import sys

try:
	import winreg
except ImportError:  # Not available off Windows, where glass is unsupported.
	winreg = None

# DWMWA_SYSTEMBACKDROP_TYPE, the documented backdrop API, needs Windows 11
# 22H2.
MIN_BUILD = 22621
REASON_OLD_WINDOWS = 'Window glass needs Windows 11, version 22H2 or later.'
REASON_NO_TRANSPARENCY = \
	'Window glass needs Windows "Transparency effects". Switch them on in ' \
	'Settings > Personalization > Colors, then try again.'
REASON_TITLE_BAR_HIDDEN = \
	'Window glass needs the title bar. Show it with "Toggle title bar", ' \
	'then try again.'

_PERSONALIZE_KEY = \
	r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize'
_TRANSPARENCY_VALUE = 'EnableTransparency'
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_SYSTEMBACKDROP_TYPE = 38
_DWMSBT_NONE = 1
_DWMSBT_TRANSIENTWINDOW = 3  # Acrylic: a live blur of what is behind.

_LOG = logging.getLogger(__name__)

def unsupported_reason():
	"""
	Why this machine cannot show window glass, as a message for the user, or
	None if it can.
	"""
	if not is_windows() or sys.getwindowsversion().build < MIN_BUILD:
		return REASON_OLD_WINDOWS
	if not _transparency_enabled():
		# Acrylic then renders solid, so glass would only darken the window.
		return REASON_NO_TRANSPARENCY
	return None

def glass_applies(level, title_bar_visible):
	"""
	Whether glass `level` is shown right now. The one place that decides it.
	A hidden title bar makes the window frameless, which Windows draws as a
	layered window - and a layered window gets no backdrop.
	"""
	return level != OFF and title_bar_visible and unsupported_reason() is None

def effective_opacity(level, opacity, title_bar_visible):
	"""
	The window opacity to apply: 1.0 while glass applies, because a faded
	window is layered and gets no blur; `opacity` otherwise.
	"""
	return 1.0 if glass_applies(level, title_bar_visible) else opacity

def apply_backdrop(window, enabled, dark):
	"""
	Switch the acrylic backdrop of `window` on or off, with the `dark` or
	light tint. `window` must already be a translucent native window for the
	backdrop to show in its client area. Returns False if Windows refused.
	"""
	from PyQt5.QtWinExtras import QtWin
	margin = -1 if enabled else 0
	QtWin.extendFrameIntoClientArea(window, margin, margin, margin, margin)
	backdrop = _DWMSBT_TRANSIENTWINDOW if enabled else _DWMSBT_NONE
	return _set_dwm_attribute(window, _DWMWA_USE_IMMERSIVE_DARK_MODE, int(dark)) \
		and _set_dwm_attribute(window, _DWMWA_SYSTEMBACKDROP_TYPE, backdrop)

def _set_dwm_attribute(window, attribute, value):
	data = ctypes.c_int(value)
	hresult = ctypes.windll.dwmapi.DwmSetWindowAttribute(
		ctypes.c_void_p(int(window.winId())), attribute,
		ctypes.byref(data), ctypes.sizeof(data)
	)
	if hresult != 0:
		_LOG.warning(
			'DwmSetWindowAttribute(%d, %d) failed: HRESULT 0x%08X',
			attribute, value, hresult & 0xFFFFFFFF
		)
	return hresult == 0

def _transparency_enabled():
	try:
		with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE_KEY) as key:
			return winreg.QueryValueEx(key, _TRANSPARENCY_VALUE)[0] != 0
	except OSError:
		return True  # Windows' default when the value is missing.
