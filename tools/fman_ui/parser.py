"""Command line parser for the fman UI automation driver."""

import argparse
from pathlib import Path

from document_fixture_args import add_document_fixture_args
from file_contents import DEFAULT_PREVIEW_BYTES
from paced_typing_args import ACTION as PACED_TYPING, add_paced_typing_parser
from wheel_args import ACTION as WHEEL, add_wheel_parser
from window_size import MIN_HEIGHT, MIN_WIDTH


def _bounded_int(minimum: int):
	def parse(text: str) -> int:
		value = int(text)
		if value < minimum:
			raise argparse.ArgumentTypeError('must be at least %d' % minimum)
		return value
	return parse


def _bounded_int_range(minimum: int, maximum: int):
	def parse(text: str) -> int:
		value = int(text)
		if not minimum <= value <= maximum:
			raise argparse.ArgumentTypeError(
				'must be between %d and %d' % (minimum, maximum))
		return value
	return parse


def _nonempty_text(text: str) -> str:
	if not text.strip():
		raise argparse.ArgumentTypeError('must not be empty')
	return text


def _absolute_json_path(text: str) -> str:
	path = Path(text)
	if not path.is_absolute() or path.suffix.lower() != '.json':
		raise argparse.ArgumentTypeError(
			'must be an absolute path ending in .json')
	return str(path)


class _IncreasingInts(argparse.Action):
	def __call__(self, parser, namespace, values, option_string=None):
		if not 1 <= len(values) <= 32 or values != sorted(set(values)):
			raise argparse.ArgumentError(
				self, 'must contain 1-32 strictly increasing distinct values')
		setattr(namespace, self.dest, values)


def parser():
	parser = argparse.ArgumentParser(prog='fman_ui')
	commands = parser.add_subparsers(dest='action', required=True)
	launch = commands.add_parser('launch')
	launch.add_argument('--left')
	launch.add_argument('--right')
	launch.add_argument('--frozen-exe', metavar='PATH',
		help=('launch an isolated copy of an unpacked Windows build (fman.exe) '
			'or a macOS fman.app'))
	launch.add_argument('--large', type=int, default=0,
		help="number of files in the left fixture's large folder (max 250000)")
	launch.add_argument('--large-text', action='store_true',
		help="write searchable text in --large files, with sparse needle matches")
	launch.add_argument('--deep', type=int, default=0,
		help=("number of sibling folders per level in the left fixture's "
			"deep folder tree"))
	launch.add_argument('--archive', type=int, default=0,
		help=("number of small files in the left fixture's archive.zip, "
			"which may include a large file with --archive-large-file"))
	launch.add_argument('--archive-large-file', action='store_true',
		help="include the 4 GiB large_file.bin in archive.zip")
	launch.add_argument('--network-share', action='store_true',
		help=("create a share folder reachable as "
			"\\\\localhost\\<drive>$ for network checks"))
	launch.add_argument('--shortcuts', action='store_true',
		help=("add a normal and an unreachable-network folder shortcut "
			"to the left fixture (Windows only)"))
	launch.add_argument('--mapped-drive', action='store_true',
		help="create an isolated Windows drive-letter fixture for Open with")
	launch.add_argument('--virtual-phone', action='store_true',
		help="attach an isolated virtual Android phone over USB/IP (Windows only)")
	launch.add_argument('--core-settings', default=None,
		help=("JSON object written to the profile's Core Settings.json "
			"before fman starts"))
	launch.add_argument('--previous-version',
		help=("saved fman version written to the profile so startup "
			"shows the update message"))
	launch.add_argument('--first-start', action='store_true',
		help="start with no saved fman settings or session")
	launch.add_argument('--demo', type=int, metavar='ID',
		help=("start fman in automation demo mode with this demo id; "
			"consent stays unanswered"))
	launch.add_argument('--drop-plugin', action='store_true',
		help="install the test plugin that claims external file drops")
	launch.add_argument('--platform-test-plugin', action='store_true',
		help="install a test command restricted to Linux")
	launch.add_argument('--favorites-plugin', action='store_true',
		help="install the disposable FMAN-Favorites command fixture")
	launch.add_argument('--plugin-info-fixtures', action='store_true',
		help="show local plugin description fixtures in Install plugin")
	launch.add_argument('--plugin-update-fixtures', action='store_true',
		help="install disposable local plugins for update checks")
	launch.add_argument('--command-error-fixture', action='store_true',
		help="enable the isolated local command-error reporting fixture")
	launch.add_argument('--binding-conflict-plugin', action='store_true',
		help="install the isolated shortcut-conflict driver fixture")
	launch.add_argument('--test-editor', action='store_true',
		help=("configure a stand-in text editor that records the file "
			"fman opens (for Edit theme); edit it with editor-file"))
	recording = commands.add_parser(
		'record-command-error-demo',
		help='record the isolated command-error demo and collect local evidence')
	recording.add_argument('--port', type=_bounded_int_range(1, 65535), required=True,
		metavar='PORT', help='screenshot recorder event-socket port')
	recording.add_argument('--width', type=_bounded_int_range(1280, 7680),
		required=True, metavar='WIDTH')
	recording.add_argument('--height', type=_bounded_int_range(768, 4320),
		required=True, metavar='HEIGHT')
	recording.add_argument('--evidence', type=_absolute_json_path, required=True,
		metavar='ABSOLUTE_JSON_PATH',
		help='absolute JSON path for the validated local receipt evidence')
	commands.add_parser('restart').add_argument(
		'--restore-panes', action='store_true',
		help=("start fman without the launch folders so the saved panes "
			"and tabs come back"))
	release = commands.add_parser(
		'plugin-update-release',
		help='advertise a fixed release in an opted-in fixture session')
	release.add_argument('version', choices=('v2.0.0', 'v3.0.0'))
	for name in ('state', 'commands', 'close', 'dialog', 'links', 'status',
			'command-error-reports',
			'native-windows', 'close-native-windows'):
		commands.add_parser(name)
	status_check = commands.add_parser(
		'status-check', help='observe one status message at timed checkpoints')
	status_check.add_argument('--contains', required=True, type=_nonempty_text)
	status_check.add_argument('--after-id', type=_bounded_int(0))
	status_check.add_argument('--at', nargs='+', type=_bounded_int_range(0, 60000),
		action=_IncreasingInts, default=[1000, 4000, 7500, 9000], metavar='MS')
	status_check.add_argument('--wait', type=_bounded_int_range(0, 60000),
		default=5000, metavar='MS')
	commands.add_parser('read-check',
		help=("open the mapped fixture with the controlled test app "
			"and verify its receipt"))
	editor_file = commands.add_parser('editor-file',
		help=("read or edit the JSON file fman last opened with the "
			"--test-editor stand-in"))
	editor_file.add_argument('--set', action='append', metavar='KEY=VALUE',
		help="dotted key path and JSON-or-string value; may be repeated")
	editor_file.add_argument('--remove', action='append', metavar='KEY',
		help="dotted key path to delete; may be repeated")
	editor_file.add_argument('--text',
		help="exact file content to save, for example a broken theme")
	editor_file.add_argument('--in-place', action='store_true',
		help="write the same file instead of an atomic replace")
	editor_file.add_argument('--settle', type=int, default=5000,
		help="longest wait in ms for fman's theme reload message after a save")
	file_contents = commands.add_parser('file-contents',
		help='read and hash a file inside the automation session')
	file_contents.add_argument('file', help='absolute path, or a file name in '
		'the --pane folder; must be inside the session folder')
	file_contents.add_argument('--pane', type=int, default=0)
	file_contents.add_argument('--bytes', type=int, default=DEFAULT_PREVIEW_BYTES,
		help='how many leading bytes to return as text')
	listing_check = commands.add_parser(
		'listing-check', help='wait for a pane path and row count to be ready')
	listing_check.add_argument('--pane', type=_bounded_int(0), default=0)
	listing_check.add_argument('--path', required=True, type=_nonempty_text)
	listing_check.add_argument('--count', required=True, type=_bounded_int(0))
	listing_check.add_argument('--wait', type=_bounded_int_range(0, 600000),
		default=120000, metavar='MS')
	viewer = commands.add_parser('viewer')
	viewer.add_argument('--pane', type=int, default=0)
	clipboard_check = commands.add_parser(
		'clipboard-check',
		help='compare the clipboard with a fixture pane path without revealing it')
	clipboard_check.add_argument('--pane', type=int, default=0)
	clipboard_check.add_argument('--forward-slashes', action='store_true',
		help='expect forward slashes instead of native path separators')
	command = commands.add_parser('command')
	command.add_argument('name')
	command.add_argument('args_json', nargs='?', default='{}')
	command.add_argument('--pane', type=int, default=0)
	command.add_argument('--settle', type=int, default=500)
	files = commands.add_parser('files')
	files.add_argument('--pane', type=int, default=0)
	keys = commands.add_parser('keys')
	keys.add_argument('chords', nargs='+')
	keys.add_argument('--settle', type=int, default=500)
	terminal_check = commands.add_parser('terminal-window-check')
	terminal_check.add_argument('--key', choices=('Shift+F9', 'F9'), required=True)
	terminal_check.add_argument('--duration',
		type=_bounded_int_range(100, 60000), default=15000)
	terminal_check.add_argument('--interval',
		type=_bounded_int_range(10, 1000), default=50)
	hotkey_check = commands.add_parser('global-hotkey-check',
		help=("check fman's global hotkey with real key presses before and "
			"after a restart (Windows only)"))
	hotkey_check.add_argument('--native-input', action='store_true',
		required=True, help=("allow real keyboard input and short changes of "
			"the foreground window on this desktop"))
	hotkey_check.add_argument('--wait', type=_bounded_int_range(1000, 60000),
		default=5000, metavar='MS', help='longest wait for each observed step')
	frames = commands.add_parser(
		'frames', help='capture screen frames while performing one UI step')
	step = frames.add_mutually_exclusive_group(required=True)
	step.add_argument('--keys', nargs='+', metavar='CHORD')
	step.add_argument('--restore', action='store_true')
	frames.add_argument('--duration', type=_bounded_int(1), default=1500,
		metavar='MS')
	frames.add_argument('--interval', type=_bounded_int(0), default=0,
		metavar='MS')
	frames.add_argument('--max-frames', type=_bounded_int(1), default=120)
	frames.add_argument('--save-dir')
	frames.add_argument('--minimized-wait', type=_bounded_int(0), default=500,
		metavar='MS')
	for name in ('key-down', 'key-up'):
		modifier = commands.add_parser(name)
		modifier.add_argument('modifier')
		modifier.add_argument('--settle', type=int, default=500)
	type_text = commands.add_parser('type')
	type_text.add_argument('text')
	type_text.add_argument('--settle', type=int, default=500)
	add_paced_typing_parser(commands.add_parser, _bounded_int_range)
	click = commands.add_parser('click')
	choice = click.add_mutually_exclusive_group(required=True)
	choice.add_argument('--file')
	choice.add_argument('--x', type=int)
	click.add_argument('--y', type=int)
	click.add_argument('--pane', type=int, default=0)
	button = click.add_mutually_exclusive_group()
	button.add_argument('--right', action='store_true')
	button.add_argument('--middle', action='store_true')
	click.add_argument('--double', action='store_true')
	click.add_argument('--settle', type=int, default=500)
	add_wheel_parser(commands.add_parser, _bounded_int_range)
	drag = commands.add_parser('drag')
	drag.add_argument('--x', type=int, required=True)
	drag.add_argument('--y', type=int, required=True)
	drag.add_argument('--to-x', type=int, required=True)
	drag.add_argument('--to-y', type=int, required=True)
	drag.add_argument('--settle', type=int, default=500)
	drop = commands.add_parser('drop')
	drop.add_argument('--file', action='append', required=True,
		help="session-owned file to drop; may be repeated")
	drop.add_argument('--pane', type=int, default=0)
	drop.add_argument('--onto')
	action = drop.add_mutually_exclusive_group()
	action.add_argument('--copy', action='store_true')
	action.add_argument('--move', action='store_true')
	drop.add_argument('--settle', type=int, default=500)
	drag_file = commands.add_parser('drag-file')
	drag_file.add_argument('--file', action='append', required=True,
		help="file-list row to drag; may be repeated")
	drag_file.add_argument('--pane', type=int, default=0,
		help='source pane')
	drag_file.add_argument('--to-pane', type=int, default=1,
		help='target pane')
	drag_file.add_argument('--onto')
	action = drag_file.add_mutually_exclusive_group()
	action.add_argument('--copy', action='store_true')
	action.add_argument('--move', action='store_true')
	drag_file.add_argument('--settle', type=int, default=500)
	hover = commands.add_parser('hover')
	hover.add_argument('--x', type=int, required=True)
	hover.add_argument('--y', type=int, required=True)
	hover.add_argument('--settle', type=int, default=500)
	window = commands.add_parser('window')
	window.add_argument('--width', type=int, default=MIN_WIDTH)
	window.add_argument('--height', type=int, default=MIN_HEIGHT)
	window.add_argument('--x', type=int)
	window.add_argument('--y', type=int)
	window.add_argument('--screen', type=int)
	screenshot = commands.add_parser('screenshot')
	screenshot.add_argument('png_path')
	screenshot.add_argument('--screen', action='store_true')
	installer = commands.add_parser('installer')
	installer_actions = installer.add_subparsers(
		dest='installer_action', required=True)
	launch_installer = installer_actions.add_parser('launch')
	launch_installer.add_argument('--setup', default=None)
	launch_installer.add_argument('--windows', type=int, default=2)
	for action in ('start', 'update', 'state', 'cleanup'):
		installer_actions.add_parser(action)
	close_installer_window = installer_actions.add_parser('close-window')
	close_installer_window.add_argument('--index', type=int, default=0)
	answer = installer_actions.add_parser('answer')
	choices = answer.add_subparsers(dest='choice', required=True)
	choices.add_parser('retry')
	choices.add_parser('cancel')
	for name, command in commands.choices.items():
		if name not in ('launch', 'installer'):
			command.add_argument('--session', dest='session',
				required=name in (PACED_TYPING, WHEEL, 'plugin-update-release',
					'terminal-window-check', 'global-hotkey-check'),
				help=("session_id from the launch result; required when "
					"several sessions run"))
	add_document_fixture_args(launch, _bounded_int_range, commands.add_parser)
	return parser
