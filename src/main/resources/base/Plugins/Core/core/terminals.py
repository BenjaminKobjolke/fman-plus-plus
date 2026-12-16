"""Built-in Windows terminal presets and automatic terminal selection."""
from shutil import which
from typing import Dict, List, Tuple, Union


AUTO = 'auto'
TerminalPreset = Tuple[str, str, Dict[str, object]]

# PowerShell uses Popen's cwd to avoid path quoting problems and support UNC;
# cmd needs pushd because it cannot start with a UNC working directory.
PRESETS: Tuple[TerminalPreset, ...] = (
	(
		'Windows Terminal', 'wt.exe',
		{'args': ['wt.exe', '-d', '{curr_dir}']},
	),
	(
		'PowerShell 7', 'pwsh.exe',
		{'args': ['pwsh.exe'], 'cwd': '{curr_dir}', 'new_console': True},
	),
	(
		'Windows PowerShell', 'powershell.exe',
		{'args': ['powershell.exe'], 'cwd': '{curr_dir}', 'new_console': True},
	),
	(
		'Command Prompt', 'cmd.exe',
		{
			'args': [
				'C:\\Windows\\System32\\cmd.exe', '/k', 'pushd', '{curr_dir}',
			],
			'new_console': True,
		},
	),
)


def installed_presets() -> List[TerminalPreset]:
	"""Return built-in presets whose executables are available on PATH."""
	return [preset for preset in PRESETS if which(preset[1])]


def resolve(app: Union[str, Dict[str, object]]) -> Union[str, Dict[str, object]]:
	"""Resolve automatic selection, leaving custom Popen settings untouched."""
	if app != AUTO:
		return app
	for preset in installed_presets():
		return dict(preset[2])
	return dict(PRESETS[-1][2])
