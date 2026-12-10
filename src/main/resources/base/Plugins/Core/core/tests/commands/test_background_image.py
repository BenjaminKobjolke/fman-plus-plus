from core.commands.background_image import FIT_ENTRIES, OPACITY_PRESETS, \
	TARGET_ENTRIES, local_image_path
from fman.impl.background import DEFAULT_FIT, DEFAULT_IMAGE_OPACITY, \
	DEFAULT_TARGET
from fman.url import as_url
from unittest import TestCase

class LocalImagePathTest(TestCase):
	def test_local_image(self):
		url = as_url(r'C:\pictures\Photo.PNG')
		self.assertEqual(r'C:\pictures\Photo.PNG', local_image_path(url))
	def test_not_an_image(self):
		self.assertIsNone(local_image_path(as_url(r'C:\notes\readme.txt')))
	def test_image_inside_an_archive(self):
		self.assertIsNone(
			local_image_path('zip://C:/pictures/photos.zip/Photo.png')
		)
	def test_no_file_under_cursor(self):
		self.assertIsNone(local_image_path(None))

class DefaultsFirstTest(TestCase):
	# Three Enters must give a wallpaper behind the whole window, so the
	# preselected first entry of each list is the engine default.
	def test_target(self):
		self.assertEqual(DEFAULT_TARGET, TARGET_ENTRIES[0][0])
	def test_fit(self):
		self.assertEqual(DEFAULT_FIT, FIT_ENTRIES[0][0])
	def test_opacity(self):
		self.assertEqual(DEFAULT_IMAGE_OPACITY, OPACITY_PRESETS[0])

class FitEntriesTest(TestCase):
	def test_offers_the_ticket_fits(self):
		self.assertEqual(
			['cover', 'contain', 'tile', 'none'],
			[value for value, _ in FIT_ENTRIES]
		)

class TargetEntriesTest(TestCase):
	def test_offers_window_every_active_left_and_right(self):
		self.assertEqual(
			['window', 'pane', 'pane.active', 'pane.0', 'pane.1'],
			[value for value, _ in TARGET_ENTRIES]
		)
