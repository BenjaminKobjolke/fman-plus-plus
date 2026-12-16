"""Tests for the generated AI theme guide and schema."""

from glob import glob
from json import load
from json import dump
from os.path import basename, dirname, join
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace
import os
import re

import fman
from fman.impl.background import ANCHORS, FIT_MODES
from fman.impl.glass import GLASS_KEY, LEVELS
from fman.impl.theme import Theme
from fman.impl.theme_files import _NON_COLOR_KEYS
from fman.impl.theme_guide import build_schema, render_agents_md, \
	write_theme_guide
from fman.impl.themes import DEFAULT_COLORS, TOKEN_DESCRIPTIONS, \
	MAX_ICON_SIZE, MIN_ICON_SIZE, MIN_OPACITY, DEFAULT_OPACITY, list_themes, \
	CORE_TOKENS

_ROOT = dirname(dirname(dirname(dirname(dirname(__file__)))))
_RESOURCES = join(_ROOT, 'main', 'resources', 'base')
_TEMPLATE = join(_RESOURCES, 'ThemeGuide', 'AGENTS.md.template')


class ThemeGuideTest(TestCase):
	def test_token_descriptions_cover_each_theme_color(self):
		self.assertEqual(set(DEFAULT_COLORS), set(TOKEN_DESCRIPTIONS))
		guide = render_agents_md(_read_template(), _RESOURCES)
		properties = build_schema()['properties']['colors']['properties']
		self.assertEqual(set(DEFAULT_COLORS), set(properties))
		for token in DEFAULT_COLORS:
			self.assertIn('`%s`' % token, guide)
		self.assertTrue(set(CORE_TOKENS) <= set(DEFAULT_COLORS))
		for key in _NON_COLOR_KEYS:
			self.assertIn('`%s`' % key, guide)

	def test_schema_has_all_and_only_theme_keys(self):
		schema = build_schema()
		self.assertEqual(
			{'colors'} | set(_NON_COLOR_KEYS), set(schema['properties'])
		)
		self.assertIn(GLASS_KEY, _NON_COLOR_KEYS)

	def test_schema_enums_and_ranges_follow_theme_loaders(self):
		properties = build_schema()['properties']
		background = properties['backgrounds']['items']['properties']
		self.assertEqual(list(LEVELS), properties['glass']['enum'])
		self.assertEqual(list(FIT_MODES), background['fit']['enum'])
		self.assertEqual(sorted(ANCHORS), background['anchor']['enum'])
		self.assertEqual(MIN_OPACITY, properties['opacity']['minimum'])
		self.assertEqual(DEFAULT_OPACITY, properties['opacity']['maximum'])
		self.assertEqual(MIN_ICON_SIZE, properties['icon_size']['minimum'])
		self.assertEqual(MAX_ICON_SIZE, properties['icon_size']['maximum'])

	def test_rendered_guide_lists_every_theme_css_selector(self):
		guide = render_agents_md(_read_template(), _RESOURCES)
		for selector in Theme._CSS_TO_QSS:
			self.assertIn('`%s`' % selector, guide)

	def test_template_placeholders_are_all_known_and_filled(self):
		template = _read_template()
		placeholders = set(re.findall(r'\{([a-z_]+)\}', template))
		guide = render_agents_md(template, _RESOURCES)
		self.assertTrue(placeholders)
		self.assertNotRegex(guide, r'\{[a-z_]+\}')
		self.assertIn('Material', guide)
		self.assertIn('Roboto', guide)

	def test_bundled_themes_match_the_schema_rules(self):
		schema = build_schema()
		for path in glob(join(_RESOURCES, 'Themes', '*.json')):
			with self.subTest(theme=basename(path)):
				with open(path, encoding='utf-8') as theme_file:
					_validate_theme(load(theme_file), schema)

	def test_write_creates_files_without_rewriting_unchanged_files(self):
		with TemporaryDirectory() as user_dir:
			write_theme_guide(_TEMPLATE, user_dir)
			paths = [
				join(user_dir, 'AGENTS.md'), join(user_dir, 'CLAUDE.md'),
				join(user_dir, '.fman', 'theme.schema.json')
			]
			self.assertTrue(all(os.path.isfile(path) for path in paths))
			mtimes = [os.stat(path).st_mtime_ns for path in paths]
			write_theme_guide(_TEMPLATE, user_dir)
			self.assertEqual(mtimes, [os.stat(path).st_mtime_ns for path in paths])
			self.assertNotIn('theme.schema', list_themes([user_dir]))

	def test_write_replaces_guide_when_template_changes(self):
		with TemporaryDirectory() as temp_dir:
			template_path = join(temp_dir, 'AGENTS.md.template')
			with open(template_path, 'w', encoding='utf-8') as template_file:
				template_file.write(_read_template())
			write_theme_guide(template_path, temp_dir)
			path = join(temp_dir, 'AGENTS.md')
			before = os.stat(path).st_mtime_ns
			with open(template_path, 'a', encoding='utf-8') as template_file:
				template_file.write('\nTemplate update.\n')
			write_theme_guide(template_path, temp_dir)
			self.assertNotEqual(before, os.stat(path).st_mtime_ns)
			with open(path, encoding='utf-8') as guide_file:
				self.assertIn('Template update.', guide_file.read())

	def test_unwritable_directory_does_not_raise(self):
		with patch('fman.impl.theme_guide.makedirs', side_effect=OSError('denied')):
			write_theme_guide(_TEMPLATE, 'unwritable')

	def test_create_theme_preserves_glass_and_writes_guide_files(self):
		self._assert_theme_copy_writes_guide(fman.create_theme, 'Theme copy')

	def test_get_editable_theme_file_preserves_glass_and_writes_guide_files(self):
		self._assert_theme_copy_writes_guide(fman.get_editable_theme_file, None)

	def _assert_theme_copy_writes_guide(self, operation, name):
		with TemporaryDirectory() as temp_dir:
			source_dir = join(temp_dir, 'source')
			user_dir = join(temp_dir, 'user')
			os.makedirs(source_dir)
			with open(join(source_dir, 'GlassSource.json'), 'w', encoding='utf-8') as f:
				dump({'colors': {}, 'glass': 'medium'}, f)
			context = SimpleNamespace(
				theme_controller=SimpleNamespace(get_theme=lambda: 'GlassSource'),
				theme_dirs=[source_dir, user_dir], user_theme_dir=user_dir,
				get_resource=lambda resource: _TEMPLATE
			)
			with patch('fman._get_app_ctxt', return_value=context):
				path = operation(name) if name is not None else operation()
			with open(path, encoding='utf-8') as theme_file:
				self.assertEqual('medium', load(theme_file)['glass'])
			self.assertTrue(os.path.isfile(join(user_dir, 'AGENTS.md')))
			self.assertTrue(os.path.isfile(join(user_dir, 'CLAUDE.md')))
			self.assertTrue(os.path.isfile(
				join(user_dir, '.fman', 'theme.schema.json')
			))


def _read_template():
	with open(_TEMPLATE, encoding='utf-8') as template_file:
		return template_file.read()


def _validate_theme(theme, schema):
	assert isinstance(theme, dict)
	properties = schema['properties']
	assert set(theme) <= set(properties)
	for key, value in theme.items():
		if key == 'colors':
			assert isinstance(value, dict)
			assert all(isinstance(color, str) for color in value.values())
		elif key == 'opacity':
			assert isinstance(value, (int, float)) and not isinstance(value, bool)
			assert MIN_OPACITY <= value <= DEFAULT_OPACITY
		elif key == 'glass':
			assert value in LEVELS
		elif key == 'icon_size':
			assert isinstance(value, int) and not isinstance(value, bool)
			assert MIN_ICON_SIZE <= value <= MAX_ICON_SIZE
		elif key in ('icons', 'icon_color', 'font'):
			assert isinstance(value, str)
		elif key == 'backgrounds':
			assert isinstance(value, list)
			for entry in value:
				assert isinstance(entry, dict) and isinstance(entry.get('image'), str)
				target = entry.get('target', 'window')
				assert target in (
					'window', 'pane', 'pane.active', 'pane.inactive'
				) or re.fullmatch(r'pane\.\d+', target)
				assert entry.get('fit', 'cover') in FIT_MODES
				assert entry.get('anchor', 'center') in ANCHORS
				opacity = entry.get('opacity', 1.0)
				assert isinstance(opacity, (int, float))
				assert not isinstance(opacity, bool)
				assert 0.0 <= opacity <= 1.0
