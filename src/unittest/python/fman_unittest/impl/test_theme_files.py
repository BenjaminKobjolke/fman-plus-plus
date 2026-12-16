from fman.impl.theme_files import create_theme, export_theme, \
	get_editable_theme_file, list_theme_files, read_theme_file, \
	theme_file_path, write_theme, validate_theme_name
from fman.impl.themes import list_themes, load_backgrounds, load_font, \
	load_icon_color, load_icon_set_name, load_icon_size, load_opacity, \
	load_theme, resolve_colors
from fman_unittest.impl.test_themes import _THEMES_DIR
from os import makedirs
from os.path import exists, join
from tempfile import TemporaryDirectory
from unittest import TestCase

import json

_LOADERS = (
	('opacity', load_opacity), ('icons', load_icon_set_name),
	('icon_size', load_icon_size), ('icon_color', load_icon_color),
	('font', load_font)
)

def _write(path, text):
	with open(path, 'w', encoding='utf-8') as f:
		f.write(text)

class ExportThemeTest(TestCase):
	def test_every_bundled_theme_exports_to_the_same_look(self):
		dirs = [_THEMES_DIR]
		for name in list_themes(dirs):
			with self.subTest(theme=name):
				exported = export_theme(name, dirs)
				self.assertEqual(
					load_theme(name, dirs), resolve_colors(exported)
				)
				with TemporaryDirectory() as user_dir:
					write_theme(exported, _THEMES_DIR, user_dir, name)
					copy = [user_dir]
					for _, load in _LOADERS:
						self.assertEqual(load(name, dirs), load(name, copy))
					self.assertEqual(
						len(load_backgrounds(name, dirs)),
						len(load_backgrounds(name, copy))
					)
	def test_empty_theme_exports_every_root_color(self):
		colors = export_theme('Monokai', [_THEMES_DIR])['colors']
		self.assertIn('pane_bg', colors)
		self.assertIn('bright_fg', colors)
	def test_inheritance_survives_where_the_look_allows_it(self):
		# Dracula names pane_bg but not base_bg, which follows pane_bg -
		# so the export must leave base_bg out and keep following it.
		colors = export_theme('Dracula', [_THEMES_DIR])['colors']
		self.assertNotIn('base_bg', colors)

class WriteThemeTest(TestCase):
	def test_copies_relative_background_images(self):
		contents = export_theme('Matrix', [_THEMES_DIR])
		with TemporaryDirectory() as user_dir:
			path = write_theme(contents, _THEMES_DIR, user_dir, 'Mine')
			self.assertEqual(join(user_dir, 'Mine.json'), path)
			self.assertTrue(exists(join(user_dir, 'Matrix', 'corner.png')))
	def test_does_not_overwrite_an_existing_image(self):
		contents = export_theme('Matrix', [_THEMES_DIR])
		with TemporaryDirectory() as user_dir:
			makedirs(join(user_dir, 'Matrix'))
			image = join(user_dir, 'Matrix', 'corner.png')
			_write(image, 'mine')
			write_theme(contents, _THEMES_DIR, user_dir, 'Mine')
			with open(image, encoding='utf-8') as f:
				self.assertEqual('mine', f.read())
	def test_does_not_copy_outside_the_user_dir(self):
		with TemporaryDirectory() as root:
			source_dir = join(root, 'a', 'source')
			user_dir = join(root, 'b', 'user')
			makedirs(source_dir)
			_write(join(root, 'a', 'secret.png'), 'x')
			contents = {'backgrounds': [{'image': '../secret.png'}]}
			write_theme(contents, source_dir, user_dir, 'Mine')
			self.assertFalse(exists(join(root, 'b', 'secret.png')))
			self.assertTrue(exists(join(user_dir, 'Mine.json')))

class ReadThemeFileTest(TestCase):
	def test_reports_broken_files(self):
		with TemporaryDirectory() as dir_:
			path = join(dir_, 'T.json')
			for text in ('{', '[]', '5'):
				with self.subTest(text=text):
					_write(path, text)
					result = read_theme_file(path)
					self.assertIsNone(result.contents)
					self.assertTrue(result.error)
	def test_reports_a_missing_file(self):
		with TemporaryDirectory() as dir_:
			self.assertTrue(read_theme_file(join(dir_, 'nope.json')).error)
	def test_reads_a_good_file(self):
		with TemporaryDirectory() as dir_:
			path = join(dir_, 'T.json')
			_write(path, '{"colors": {"pane_bg": "#000000"}}')
			result = read_theme_file(path)
			self.assertIsNone(result.error)
			self.assertEqual({'pane_bg': '#000000'}, result.contents['colors'])

class ThemeFilePathTest(TestCase):
	def test_later_dir_wins_even_when_broken(self):
		with TemporaryDirectory() as user_dir:
			_write(join(user_dir, 'Dracula.json'), '{')
			self.assertEqual(
				join(user_dir, 'Dracula.json'),
				theme_file_path('Dracula', [_THEMES_DIR, user_dir])
			)
	def test_none_when_missing(self):
		self.assertIsNone(theme_file_path('Nope', [_THEMES_DIR]))

class ListThemeFilesTest(TestCase):
	def test_reports_user_only_overriding_bundled_and_bundled_only_files(self):
		with TemporaryDirectory() as root:
			bundled_dir = join(root, 'bundled')
			user_dir = join(root, 'user')
			makedirs(bundled_dir)
			makedirs(user_dir)
			_write(join(user_dir, 'Mine.json'), '{}')
			_write(join(bundled_dir, 'Dracula.json'), '{}')
			_write(join(user_dir, 'Dracula.json'), '{}')
			_write(join(bundled_dir, 'Nord.json'), '{}')

			infos = {
				info.name: info
				for info in list_theme_files([bundled_dir], user_dir)
			}

			self.assertEqual(join(user_dir, 'Mine.json'), infos['Mine'].user_file)
			self.assertFalse(infos['Mine'].bundled)
			self.assertEqual(join(user_dir, 'Dracula.json'), infos['Dracula'].user_file)
			self.assertTrue(infos['Dracula'].bundled)
			self.assertIsNone(infos['Nord'].user_file)
			self.assertTrue(infos['Nord'].bundled)

	def test_reports_default_theme_when_no_file_exists(self):
		with TemporaryDirectory() as root:
			bundled_dir = join(root, 'bundled')
			user_dir = join(root, 'user')
			makedirs(bundled_dir)
			makedirs(user_dir)

			infos = list_theme_files([bundled_dir], user_dir)

			self.assertEqual(1, len(infos))
			self.assertEqual('Monokai', infos[0].name)
			self.assertIsNone(infos[0].user_file)
			self.assertFalse(infos[0].bundled)

class ValidateThemeNameTest(TestCase):
	def test_rejects(self):
		for name in ('', '  ', 'a/b', 'a:b', 'x.', 'x ', 'dracula'):
			with self.subTest(name=name):
				self.assertIsNotNone(validate_theme_name(name, ['Dracula']))
	def test_accepts(self):
		self.assertIsNone(validate_theme_name('My Theme', ['Dracula']))

class CreateThemeTest(TestCase):
	def test_writes_the_active_theme_under_a_new_name(self):
		with TemporaryDirectory() as user_dir:
			dirs = [_THEMES_DIR, user_dir]
			path = create_theme('Mine', 'Dracula', dirs, user_dir)
			self.assertEqual(join(user_dir, 'Mine.json'), path)
			self.assertEqual(load_theme('Dracula', dirs), load_theme('Mine', dirs))
	def test_refuses_an_existing_name(self):
		with TemporaryDirectory() as user_dir:
			with self.assertRaises(ValueError):
				create_theme('nord', 'Dracula', [_THEMES_DIR, user_dir], user_dir)

class GetEditableThemeFileTest(TestCase):
	def test_copies_a_bundled_theme_once(self):
		with TemporaryDirectory() as user_dir:
			dirs = [_THEMES_DIR, user_dir]
			path = get_editable_theme_file('Monokai', dirs, user_dir)
			self.assertEqual(join(user_dir, 'Monokai.json'), path)
			with open(path, encoding='utf-8') as f:
				self.assertTrue(json.load(f)['colors'])
			_write(path, '{')
			self.assertEqual(path, get_editable_theme_file('Monokai', dirs, user_dir))
			with open(path, encoding='utf-8') as f:
				self.assertEqual('{', f.read())
