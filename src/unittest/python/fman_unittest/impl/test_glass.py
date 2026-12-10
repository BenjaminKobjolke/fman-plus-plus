from fman.impl.glass import DEFAULT_GLASS, GLASS_KEY, LEVELS, LIGHT, MEDIUM, \
	OFF, STRONG, load_glass, normalize_glass, tint_alpha
from os.path import join
from tempfile import TemporaryDirectory
from unittest import TestCase

import json

class NormalizeGlassTest(TestCase):
	def test_accepts_every_level(self):
		for level in (OFF, LIGHT, MEDIUM, STRONG):
			self.assertEqual(level, normalize_glass(level))
	def test_rejects_other_strings(self):
		for value in ('', 'Medium', 'mica', ' light'):
			self.assertIsNone(normalize_glass(value), value)
	def test_rejects_non_strings(self):
		for value in (None, 0, 0.7, True, False, [], {}):
			self.assertIsNone(normalize_glass(value), value)
	def test_default_is_off(self):
		self.assertEqual(OFF, DEFAULT_GLASS)

class LoadGlassTest(TestCase):
	def _load(self, contents):
		with TemporaryDirectory() as dir_:
			with open(join(dir_, 'Test.json'), 'w') as f:
				json.dump(contents, f)
			return load_glass('Test', [dir_])
	def test_reads_the_key(self):
		self.assertEqual(MEDIUM, self._load({GLASS_KEY: MEDIUM}))
	def test_theme_without_the_key(self):
		self.assertIsNone(self._load({'opacity': 0.9}))
	def test_rejects_an_unknown_level(self):
		self.assertIsNone(self._load({GLASS_KEY: 'mica'}))
	def test_missing_theme(self):
		with TemporaryDirectory() as dir_:
			self.assertIsNone(load_glass('Nonexistent', [dir_]))

class TintAlphaTest(TestCase):
	def test_each_level(self):
		self.assertIsNone(tint_alpha(OFF))
		self.assertEqual(0.85, tint_alpha(LIGHT))
		self.assertEqual(0.7, tint_alpha(MEDIUM))
		self.assertEqual(0.5, tint_alpha(STRONG))
	def test_stronger_glass_keeps_less_of_the_theme_color(self):
		alphas = [tint_alpha(level) for level in LEVELS[1:]]
		self.assertEqual(sorted(alphas, reverse=True), alphas)
