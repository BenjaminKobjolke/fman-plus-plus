"""Generate the theme guide and JSON schema from fman's theme rules."""

from os import listdir, makedirs
from os.path import dirname, isdir, isfile, join
from json import dumps
from logging import getLogger
import re

from fman.impl.background import ANCHORS, FIT_MODES, INACTIVE_PANE, \
	ACTIVE_PANE, PANE, WINDOW
from fman.impl.glass import LEVELS
from fman.impl.model.icon_set import DEFAULT_ICON_SET
from fman.impl.theme import Theme
from fman.impl.theme_files import _NON_COLOR_KEYS
from fman.impl.themes import DEFAULT_COLORS, DEFAULT_OPACITY, MAX_ICON_SIZE, \
	MIN_ICON_SIZE, MIN_OPACITY, TOKEN_DESCRIPTIONS, FALLBACKS, _FADED, \
	_FADED_OPACITY, CORE_TOKENS

_LOG = getLogger(__name__)
_PLACEHOLDER = re.compile(r'\{([a-z_]+)\}')
_CLAUDE_GUIDE = 'See AGENTS.md in this folder for the fman++ theme format.\n'


def build_schema():
	"""Return a draft-07 schema for the values fman reads from theme files."""
	properties = {
		'colors': {
			'type': 'object',
			'properties': {
				token: {'type': 'string', 'description': description}
				for token, description in TOKEN_DESCRIPTIONS.items()
			},
			# Unknown tokens are ignored by fman, so they remain valid JSON.
			'additionalProperties': True
		},
		'opacity': {
			'type': 'number', 'minimum': MIN_OPACITY,
			'maximum': DEFAULT_OPACITY
		},
		'glass': {'type': 'string', 'enum': list(LEVELS)},
		'icons': {'type': 'string'},
		'icon_size': {
			'type': 'integer', 'minimum': MIN_ICON_SIZE,
			'maximum': MAX_ICON_SIZE
		},
		'icon_color': {'type': 'string'},
		'font': {'type': 'string'},
		'backgrounds': {
			'type': 'array',
			'items': {
				'type': 'object',
				'properties': {
					'image': {'type': 'string'},
					'target': {
						'oneOf': [
							{'enum': [WINDOW, PANE, ACTIVE_PANE, INACTIVE_PANE]},
							{'type': 'string', 'pattern': r'^pane\.[0-9]+$'}
						]
					},
					'fit': {'enum': list(FIT_MODES)},
					'anchor': {'enum': sorted(ANCHORS)},
					'opacity': {
						'type': 'number', 'minimum': 0.0, 'maximum': 1.0
					}
				},
				'required': ['image'],
				'additionalProperties': True
			}
		}
	}
	if set(properties) != {'colors'} | set(_NON_COLOR_KEYS):
		raise ValueError('Theme schema properties do not match theme keys.')
	return {
		'$schema': 'http://json-schema.org/draft-07/schema#',
		'title': 'fman++ theme',
		'type': 'object',
		'properties': properties,
		'additionalProperties': True
	}


def render_agents_md(template_text, resources_dir=None):
	"""Fill every known placeholder in the theme guide template."""
	values = _template_values(resources_dir)
	used = set(_PLACEHOLDER.findall(template_text))
	unknown = used - set(values)
	if unknown:
		raise ValueError('Unknown theme guide placeholders: %s' %
			', '.join(sorted(unknown)))
	result = _PLACEHOLDER.sub(lambda match: values[match.group(1)], template_text)
	if _PLACEHOLDER.search(result):
		raise ValueError('Theme guide has an unfilled placeholder.')
	return result.replace('\r\n', '\n')


def _template_values(resources_dir):
	icons = sorted({DEFAULT_ICON_SET} | _directories(
		join(resources_dir, 'Icons') if resources_dir else None, 'manifest.json'
	))
	fonts_dir = join(resources_dir, 'Plugins', 'Core', 'Fonts') \
		if resources_dir else None
	fonts = sorted(_directories(fonts_dir))
	core_tokens = [token for token in DEFAULT_COLORS if token in CORE_TOKENS]
	derived_tokens = [token for token in DEFAULT_COLORS if token not in CORE_TOKENS]
	return {
		'core_tokens': _token_table(core_tokens),
		'derived_tokens': _token_table(derived_tokens),
		'opacity_range': '%s to %s' % (MIN_OPACITY, DEFAULT_OPACITY),
		'glass_levels': _inline_values(LEVELS),
		'background_targets': _inline_values(
			(WINDOW, PANE, ACTIVE_PANE, INACTIVE_PANE)
		),
		'background_fit_modes': _inline_values(FIT_MODES),
		'background_anchors': _inline_values(sorted(ANCHORS)),
		'background_opacity_range': '0.0 to 1.0',
		'icon_sets': _inline_values(icons),
		'icon_size_range': '%s to %s' % (MIN_ICON_SIZE, MAX_ICON_SIZE),
		'fonts': _inline_values(fonts) if fonts else 'any installed font family',
		'css_selectors': '\n'.join(
			'- `%s`' % selector for selector in Theme._CSS_TO_QSS
		)
	}


def _directories(path, marker=None):
	if path is None or not isdir(path):
		return set()
	return {
		name for name in listdir(path)
		if isdir(join(path, name)) and (
			marker is None or isfile(join(path, name, marker))
		)
	}


def _token_table(tokens):
	rows = ['| Token | Description |', '|---|---|']
	for token in tokens:
		description = TOKEN_DESCRIPTIONS[token]
		parent = FALLBACKS.get(token) or _FADED.get(token)
		if parent and token in _FADED:
			description += ' Defaults to %d%% of `%s`.' % (
				round(_FADED_OPACITY * 100), parent
			)
		elif parent:
			description += ' Inherits from `%s` when unset.' % parent
		rows.append('| `%s` | %s |' % (token, description))
	return '\n'.join(rows)


def _inline_values(values):
	return ', '.join('`%s`' % value for value in values)


def write_theme_guide(template_path, user_dir):
	"""Write the generated guide, Claude pointer and schema without disrupting fman."""
	try:
		with open(template_path, 'r', encoding='utf-8') as template_file:
			template_text = template_file.read()
		resources_dir = dirname(dirname(template_path))
		agents = render_agents_md(template_text, resources_dir)
		schema = dumps(build_schema(), indent='\t', ensure_ascii=False) + '\n'
		_write_if_changed(join(user_dir, 'AGENTS.md'), agents)
		_write_if_changed(join(user_dir, 'CLAUDE.md'), _CLAUDE_GUIDE)
		_write_if_changed(join(user_dir, '.fman', 'theme.schema.json'), schema)
	except OSError:
		_LOG.exception('Could not write generated theme guide to %s.', user_dir)


def _write_if_changed(path, contents):
	try:
		with open(path, 'r', encoding='utf-8') as existing:
			if existing.read() == contents:
				return
	except FileNotFoundError:
		pass
	makedirs(dirname(path), exist_ok=True)
	with open(path, 'w', encoding='utf-8', newline='\n') as output:
		output.write(contents)
