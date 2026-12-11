"""
"Set background image" puts a picture behind the window or a pane without
writing a theme file, "Clear background image" hands that choice back to the
theme, and "Set background blur" softens the image. These choices are saved
by the fman background APIs and drawn by the same engine that draws a theme's
`backgrounds` (fman.impl.background). See docs/functions/background-image.md.
"""
from core.commands.theme import _matched_items
from core.imageviewer import IMAGE_EXTENSIONS, is_image
from fman import ApplicationCommand, DirectoryPaneCommand, \
	get_background_blur, set_background_blur, set_background_image, \
	show_file_open_dialog, show_quicksearch, show_status_message
from fman.impl.background import ACTIVE_PANE, COVER, PANE, TILE, WINDOW
from fman.url import as_human_readable, splitscheme

__all__ = ['ClearBackgroundImage', 'SetBackgroundBlur', 'SetBackgroundImage']

# The first entry of each list is the engine default and is preselected, so
# three Enters give a wallpaper behind the whole window.
TARGET_ENTRIES = (
	(WINDOW, 'Whole window'),
	(PANE, 'Every pane'),
	(ACTIVE_PANE, 'Active pane'),
	(PANE + '.0', 'Left pane'),
	(PANE + '.1', 'Right pane')
)
# `stretch` stays available in theme files; the palette offers the four
# fits that keep the picture's proportions.
FIT_ENTRIES = (
	(COVER, 'Cover (fill, crop)'),
	('contain', 'Contain (fit inside)'),
	(TILE, 'Tile'),
	('none', 'Original size')
)
OPACITY_PRESETS = (1.0, 0.75, 0.5, 0.3, 0.15)
OPACITY_ENTRIES = tuple(
	(value, '%d%%' % round(value * 100)) for value in OPACITY_PRESETS
)
BLUR_ENTRIES = ((0, 'Off'),) + tuple(
	(percent, '%d%%' % percent) for percent in range(10, 101, 10)
)
_FILE_SCHEME = 'file://'
_DIALOG_TITLE = 'Choose a background image'
_IMAGE_FILTER = 'Images (%s)' % ' '.join('*' + ext for ext in IMAGE_EXTENSIONS)

def local_image_path(url):
	"""
	The plain path of `url` when it is a local image, else None. Qt can only
	paint a file it can open, so an image inside an archive or on FTP does
	not count.
	"""
	if url is None or not is_image(url):
		return None
	return _local_path(url)

def _local_path(url):
	scheme, _ = splitscheme(url)
	return as_human_readable(url) if scheme == _FILE_SCHEME else None

def _choose(entries, title):
	result = show_quicksearch(
		lambda query: _matched_items(entries, None, query), title=title
	)
	return result[1] if result else None

class SetBackgroundImage(DirectoryPaneCommand):

	aliases = ('Set background image',)

	def __call__(self):
		path = local_image_path(self.pane.get_file_under_cursor()) or \
			show_file_open_dialog(
				_DIALOG_TITLE, _local_path(self.pane.get_path()) or '',
				_IMAGE_FILTER
			)
		if not path:
			return
		target = _choose(TARGET_ENTRIES, 'Show the image behind')
		if target is None:
			return
		fit = _choose(FIT_ENTRIES, 'Fit')
		if fit is None:
			return
		opacity = _choose(OPACITY_ENTRIES, 'Opacity')
		if opacity is None:
			return
		try:
			set_background_image(path, target, fit, opacity)
		except ValueError as error:
			show_status_message(str(error), timeout_secs=5)

class ClearBackgroundImage(ApplicationCommand):

	aliases = ('Clear background image',)

	def __call__(self):
		set_background_image(None)

class SetBackgroundBlur(ApplicationCommand):

	aliases = ('Set background blur',)

	def __call__(self) -> None:
		result = show_quicksearch(
			lambda query: _matched_items(
				BLUR_ENTRIES, get_background_blur(), query
			),
			title='Background blur'
		)
		if result is None:
			return
		value = result[1]
		set_background_blur(None if value == 0 else value)
