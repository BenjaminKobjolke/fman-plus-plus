"""
Window glass: how much of the theme's own background colors stays over the
blurred desktop behind fman's main window. Pure rules only - no Qt, no
Win32; whether this machine can show glass is fman.impl.window_glass.

Glass is the seventh non-color theme key and resolves like opacity: the
user's `window_glass` in Local/Settings.json beats the theme's `glass` key,
which beats DEFAULT_GLASS.
"""

from fman.impl.themes import _load_theme_value

GLASS_SETTING = 'window_glass'
GLASS_KEY = 'glass'

OFF = 'off'
LIGHT = 'light'
MEDIUM = 'medium'
STRONG = 'strong'
LEVELS = (OFF, LIGHT, MEDIUM, STRONG)
DEFAULT_GLASS = OFF

# The alpha the window and panes paint their theme background colors at.
# Text, icons and the cursor row are never faded. OFF has none: it paints
# opaque, as fman did before glass.
_TINT_ALPHAS = {LIGHT: 0.85, MEDIUM: 0.7, STRONG: 0.5}

def normalize_glass(value):
	"""
	`value` as one of LEVELS, or None if it is not one. Shared by the theme
	files and the user's own setting so both answer to one contract.
	"""
	return value if isinstance(value, str) and value in LEVELS else None

def load_glass(name, dirs):
	"""
	The glass level theme `name` asks for, or None if it asks for none.
	"""
	return _load_theme_value(name, dirs, GLASS_KEY, normalize_glass)

def tint_alpha(level):
	"""
	The alpha (0-1) the background colors are painted at for `level`, or
	None for OFF.
	"""
	return _TINT_ALPHAS.get(level)
