"""Smoke-test a frozen fman build through the UI driver.

Plugins load at runtime, so a freeze can succeed while the app it produced
cannot load Core or crashes on its first command: the macOS build once
missed pyte, and the command palette once imported a Windows-only module.
This starts the build in an isolated driver session and checks that Core
loaded, that the command palette lists the commands, that a file moved to
the Trash comes back with Undo, that the terminal opens in a pane and that
the bundled 7-Zip opens an archive.

Usage: frozen_smoke_test.py <fman.app | fman.app/Contents/MacOS/fman | fman.exe>
Exits 0 when every check passed, 1 otherwise.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
DRIVER = TOOLS / 'fman_ui' / 'fman_ui.py'
ARCHIVE_FILES = 3
# Fewer would mean commands failed to register.
MIN_PALETTE_COMMANDS = 100
SETTLE_SECONDS = 1.5
WAIT_SECONDS = 45
TRASHED_FILE = 'visible.txt'
USAGE = 'Usage: frozen_smoke_test.py <fman.app or fman.exe>'


class SmokeTestFailure(Exception):
	pass


class SmokeTestTimeout(SmokeTestFailure):
	pass


def driver(*args, session=None):
	command = [sys.executable, str(DRIVER), *args]
	if session is not None:
		command += ['--session', session]
	completed = subprocess.run(
		command, capture_output=True, text=True, timeout=300)
	try:
		result = json.loads(completed.stdout.strip().splitlines()[-1])
	except (IndexError, ValueError) as error:
		raise SmokeTestFailure(
			'fman_ui %s gave no result: %s%s'
			% (args[0], completed.stdout, completed.stderr)) from error
	if isinstance(result, dict) and result.get('error'):
		error = result['error']
		failure = SmokeTestTimeout if error == 'timed out' else SmokeTestFailure
		raise failure('fman_ui %s: %s' % (args[0], error))
	return result


def check(condition, message):
	if not condition:
		raise SmokeTestFailure(message)
	print('ok:', message, flush=True)


def wait_for(predicate, timeout=WAIT_SECONDS):
	deadline = time.monotonic() + timeout
	last_timeout = None
	value = False
	while time.monotonic() < deadline:
		try:
			value = predicate()
			last_timeout = None
			if value:
				return value
		except SmokeTestTimeout as error:
			# The runner can briefly stall during a file operation. Keep polling
			# read-only state, but fail if the expected result never arrives.
			last_timeout = error
		time.sleep(0.3)
	if last_timeout:
		raise last_timeout
	return value


def pane_names(session):
	files = driver('files', '--pane', '0', session=session)['files']
	return {url.rsplit('/', 1)[-1] for url in files}


def check_trash_and_undo(session):
	driver('click', '--file', TRASHED_FILE, '--pane', '0', session=session)
	driver('command', 'move_to_trash', '--pane', '0', session=session)
	time.sleep(SETTLE_SECONDS)
	# The confirmation; Return answers Yes.
	driver('keys', 'Return', session=session)
	check(wait_for(lambda: TRASHED_FILE not in pane_names(session)),
		'%s was moved to the Trash' % TRASHED_FILE)
	driver('command', 'undo', '--pane', '0', session=session)
	check(wait_for(lambda: TRASHED_FILE in pane_names(session)),
		'Undo put %s back' % TRASHED_FILE)


def terminal_rows(session):
	viewer = driver('viewer', '--pane', '0', session=session)['viewer'] or {}
	terminal = viewer.get('terminal') or {}
	return [row for row in terminal.get('rows', []) if row.strip()]


def check_pane_terminal(session):
	driver('command', 'toggle_terminal_in_pane', '--pane', '0', session=session)
	check(wait_for(lambda: terminal_rows(session)),
		'the terminal opened in the pane and its shell printed a prompt')
	driver('command', 'toggle_terminal_in_pane', '--pane', '0', session=session)
	check(wait_for(lambda: driver(
		'viewer', '--pane', '0', session=session)['viewer'] is None),
		'the terminal closed again')


def run_checks(session):
	dialog = driver('dialog', session=session)['dialog']
	check(dialog is None, 'fman started without an error dialog (got %r)' % dialog)

	driver('keys', 'Ctrl+Shift+P', session=session)
	time.sleep(SETTLE_SECONDS)
	dialog = driver('dialog', session=session)['dialog'] or {}
	items = dialog.get('items', [])
	check(dialog.get('type') == 'Quicksearch'
		and len(items) >= MIN_PALETTE_COMMANDS,
		'the command palette lists %d commands (dialog %s)'
		% (len(items), dialog.get('type') or dialog))
	driver('keys', 'Escape', session=session)

	check_trash_and_undo(session)
	check_pane_terminal(session)

	driver('click', '--file', 'archive.zip', '--double', '--pane', '0',
		session=session)
	time.sleep(SETTLE_SECONDS)
	dialog = driver('dialog', session=session)['dialog']
	path = driver('state', session=session)['panes'][0]['path']
	files = driver('files', '--pane', '0', session=session)['files']
	check(dialog is None and path.startswith('zip://') and len(files) > 0,
		'7-Zip opened archive.zip with %d entries (path %s, dialog %r)'
		% (len(files), path, dialog))


def main(argv):
	if len(argv) != 2:
		print(USAGE, file=sys.stderr)
		return 1
	try:
		session = driver('launch', '--frozen-exe', argv[1],
			'--archive', str(ARCHIVE_FILES))['session_id']
	except SmokeTestFailure as failure:
		print('FAILED:', failure, file=sys.stderr)
		return 1
	try:
		run_checks(session)
	except SmokeTestFailure as failure:
		print('FAILED:', failure, file=sys.stderr)
		return 1
	finally:
		try:
			driver('close', session=session)
		except SmokeTestFailure as failure:
			print('warning: could not close the session:', failure)
	print('Frozen smoke test OK')
	return 0


if __name__ == '__main__':
	sys.exit(main(sys.argv))
