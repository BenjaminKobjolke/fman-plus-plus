"""Persistent file type actions, with the OS association as the fallback.

Existing paths take precedence over parsing so legacy paths containing spaces
remain plain program names.
"""
from core.os_ import get_popen_kwargs_for_opening
from fman import PLATFORM, load_json, save_json, show_status_message
from fman.url import as_url
from dataclasses import dataclass
from enum import Enum
from os.path import basename, exists
from shutil import which
from subprocess import Popen
from typing import Collection, Protocol, Sequence

from core.text_editor import format_arguments, parse_arguments


FILE_TYPE_ACTIONS_JSON = 'File Type Actions.json'
FILE_PLACEHOLDER = '{file}'


class ActionKind(Enum):
	COMMAND = 'command'
	COMMAND_LINE = 'command_line'


@dataclass(frozen=True)
class FileTypeAction:
	kind: ActionKind
	command: str = ''
	args: tuple[str, ...] = ()
	app: str = ''

	def label(self) -> str:
		if self.app:
			return self.app
		if self.kind is ActionKind.COMMAND:
			return {
				'view_file': 'fman viewer',
				'open_with_editor': 'fman editor (F4)',
			}.get(self.command, self.command)
		return basename(self.args[0]) if self.args else ''

	def to_json(self) -> dict[str, object]:
		if self.kind is ActionKind.COMMAND:
			return {'command': self.command}
		value = {'command_line': list(self.args)}
		if self.app:
			value['app'] = self.app
		return value

	@classmethod
	def from_json(cls, value: object) -> 'FileTypeAction | None':
		if not isinstance(value, dict):
			return None
		command = value.get('command')
		if isinstance(command, str) and command:
			return cls(ActionKind.COMMAND, command=command)
		args = value.get('command_line')
		app = value.get('app', '')
		if isinstance(args, list) and args and all(
			isinstance(argument, str) for argument in args
		) and isinstance(app, str):
			return cls(ActionKind.COMMAND_LINE, args=tuple(args), app=app)
		return None


def suffix_of(file_name: str) -> str:
	index = file_name.rfind('.')
	return file_name[index:] if index >= 0 else ''


def action_for(file_name: str) -> FileTypeAction | None:
	name = file_name.lower()
	actions = _load_actions()
	for suffix in sorted(actions, key=len, reverse=True):
		if (isinstance(suffix, str) and suffix.startswith('.')
				and name.endswith(suffix.lower())):
			action = FileTypeAction.from_json(actions[suffix])
			if action is not None:
				return action
	return None


def action_for_exact_suffix(suffix: str) -> FileTypeAction | None:
	"""Return an action stored for this suffix, without suffix fallback."""
	value = _load_actions().get(suffix.lower())
	return FileTypeAction.from_json(value)


def set_action(suffix: str, action: FileTypeAction) -> None:
	actions = _load_actions()
	actions[suffix.lower()] = action.to_json()
	_save_actions()


def remove_action(suffix: str) -> None:
	actions = _load_actions()
	actions.pop(suffix.lower(), None)
	_save_actions()


def _with_placeholder(arguments: Sequence[str]) -> tuple[str, ...]:
	if any(FILE_PLACEHOLDER in argument for argument in arguments):
		return tuple(arguments)
	return (*arguments, FILE_PLACEHOLDER)


def command_line_for(program: str, arguments: Sequence[str]) -> tuple[str, ...]:
	"""Build a command line that starts program with the files."""
	arguments = _with_placeholder(arguments)
	if PLATFORM == 'Mac' and program.rstrip('/').lower().endswith('.app'):
		# A bundle is a folder and cannot be executed. Only the file goes the
		# Finder way; other arguments need a new instance (-n), because a
		# running app drops what `open --args` passes.
		if arguments == (FILE_PLACEHOLDER,):
			return ('/usr/bin/open', '-a', program, FILE_PLACEHOLDER)
		return ('/usr/bin/open', '-n', '-a', program, '--args', *arguments)
	return (program, *arguments)


@dataclass(frozen=True)
class AppEntry:
	program: str
	arguments: tuple[str, ...] = ()

	@classmethod
	def from_json(cls, value: str) -> 'AppEntry':
		if exists(value):
			return cls(value)
		# CommandLineToArgvW accepts an unmatched double quote, so preserve the
		# existing fallback for malformed Windows command lines. Single quotes
		# are ordinary characters there and can appear inside double quotes.
		if PLATFORM == 'Windows' and value.count('"') % 2:
			return cls(value)
		try:
			tokens = parse_arguments(value)
		except (ValueError, OSError):
			return cls(value)
		if len(tokens) <= 1:
			return cls(tokens[0] if tokens else value)
		return cls(tokens[0], tuple(tokens[1:]))

	@classmethod
	def from_parts(cls, program: str, arguments: Sequence[str]) -> 'AppEntry':
		if not arguments or tuple(arguments) == (FILE_PLACEHOLDER,):
			return cls(program)
		return cls(program, _with_placeholder(arguments))

	def to_json(self) -> str:
		if not self.arguments:
			return self.program
		return format_arguments((self.program, *self.arguments))

	def command_line(self) -> tuple[str, ...]:
		if self.arguments:
			return command_line_for(self.program, self.arguments)
		kwargs = get_popen_kwargs_for_opening(
			[FILE_PLACEHOLDER], with_=self.program
		)
		return tuple(kwargs['args'])


def launch_commands(args: Sequence[str], files: Sequence[str]) -> list[list[str]]:
	file_argument = next(
		(argument for argument in args[1:] if argument == FILE_PLACEHOLDER), None
	)
	if file_argument is not None:
		index = args.index(file_argument)
		return [list(args[:index]) + list(files) + list(args[index + 1:])]
	if any(FILE_PLACEHOLDER in argument for argument in args):
		return [
			[argument.replace(FILE_PLACEHOLDER, path) for argument in args]
			for path in files
		]
	return [list(args)]


def app_args(app_path: str) -> tuple[str, ...]:
	return AppEntry.from_json(app_path).command_line()


def rename_app(old_name: str, new_name: str, new_value: str) -> None:
	actions = _load_actions()
	for suffix, value in actions.items():
		action = FileTypeAction.from_json(value)
		if action and action.kind is ActionKind.COMMAND_LINE and action.app == old_name:
			actions[suffix] = FileTypeAction(
				ActionKind.COMMAND_LINE, args=app_args(new_value), app=new_name
			).to_json()
	_save_actions()


class _FileTypeActionPane(Protocol):
	def get_commands(self) -> Collection[str]: ...
	def place_cursor_at(self, url: str) -> None: ...
	def run_command(self, name: str) -> None: ...


def run_file_type_actions(
	paths: Sequence[str], pane: _FileTypeActionPane
) -> list[str]:
	remaining = []
	for path in paths:
		action = action_for(basename(path))
		if action is None:
			remaining.append(path)
			continue
		suffix = suffix_of(basename(path))
		try:
			if action.kind is ActionKind.COMMAND_LINE:
				program = action.args[0]
				if which(program) is None:
					raise OSError('program not found: %s' % program)
				Popen([
					argument.replace(FILE_PLACEHOLDER, path)
					for argument in action.args
				])
			else:
				if action.command not in pane.get_commands():
					raise ValueError('unknown fman command: %s' % action.command)
				pane.place_cursor_at(as_url(path))
				pane.run_command(action.command)
			continue
		except (OSError, ValueError) as error:
			show_status_message(
				'Could not apply the %s action: %s. '
				'Opening with the system default.' % (
					suffix, error
				), timeout_secs=5
			)
			remaining.append(path)
	return remaining


def _load_actions() -> dict[str, object]:
	value = load_json(FILE_TYPE_ACTIONS_JSON, {})
	return value if isinstance(value, dict) else {}


def _save_actions() -> None:
	save_json(FILE_TYPE_ACTIONS_JSON)
