"""Load terminal presets from Core and plugins.

Plugins can add presets by shipping a ``Terminals.json`` or
``Terminals (<platform>).json`` list. Each entry has a ``name``, an optional
``exe`` and a ``terminal`` Popen settings dict. Core's entries are put first
because ``load_json`` joins lists as ``next_value + result``, which otherwise
puts later plugin directories before Core.
"""
import json
from os.path import dirname, exists, isabs, join
from shutil import which
from typing import Dict, List, Optional, Tuple, Union

from fman import PLATFORM, load_json, show_status_message


AUTO = 'auto'
TERMINALS_FILE = 'Terminals.json'
TerminalPreset = Tuple[str, Optional[str], Dict[str, object]]


def load_presets() -> List[TerminalPreset]:
	"""Return Core presets followed by unique, valid plugin presets."""
	core_path = join(
		dirname(dirname(__file__)), 'Terminals (%s).json' % PLATFORM,
	)
	try:
		with open(core_path, encoding='utf-8') as file:
			core_entries = json.load(file)
	except FileNotFoundError:
		core_entries = []

	try:
		merged_entries = load_json(TERMINALS_FILE, default=[])
	except ValueError:
		show_status_message(
			'Could not load plugin terminal presets; using Core presets.',
			timeout_secs=5,
		)
		merged_entries = core_entries

	entries = list(core_entries)
	entries.extend(entry for entry in merged_entries if entry not in entries)
	presets = []
	malformed_count = 0
	for entry in entries:
		if not isinstance(entry, dict):
			malformed_count += 1
			continue
		name = entry.get('name')
		terminal = entry.get('terminal')
		exe = entry.get('exe')
		if (not isinstance(name, str) or not name or
				not isinstance(terminal, dict) or
				(exe is not None and not isinstance(exe, str))):
			malformed_count += 1
			continue
		presets.append((name, exe, terminal))

	if malformed_count:
		show_status_message(
			'Skipped %d malformed terminal preset(s).' % malformed_count,
			timeout_secs=5,
		)
	return presets


def installed_presets() -> List[TerminalPreset]:
	"""Return presets whose executables are available."""
	installed = []
	for preset in load_presets():
		_exe = preset[1]
		if _exe is None:
			installed.append(preset)
		elif isabs(_exe):
			if exists(_exe):
				installed.append(preset)
		elif which(_exe):
			installed.append(preset)
	return installed


def resolve(app: Union[str, Dict[str, object]]) -> Union[str, Dict[str, object]]:
	"""Resolve automatic selection and complete saved partial settings."""
	if app == AUTO:
		presets = installed_presets()
		if presets:
			return dict(presets[0][2])
		presets = load_presets()
		return dict(presets[-1][2]) if presets else {}
	if isinstance(app, dict) and 'args' not in app:
		resolved = resolve(AUTO)
		resolved.update(app)
		return resolved
	return app
