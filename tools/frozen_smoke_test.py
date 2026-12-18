"""Smoke-test a frozen fman build through the UI driver.

Plugins load at runtime, so a freeze can succeed while the app it produced
cannot load Core or crashes on its first command: the macOS build once
missed pyte, and the command palette once imported a Windows-only module.
This starts the build in an isolated driver session and checks that Core
loaded, that the command palette lists the commands and that the bundled
7-Zip opens an archive.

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
USAGE = 'Usage: frozen_smoke_test.py <fman.app or fman.exe>'


class SmokeTestFailure(Exception):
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
		raise SmokeTestFailure('fman_ui %s: %s' % (args[0], result['error']))
	return result


def check(condition, message):
	if not condition:
		raise SmokeTestFailure(message)
	print('ok:', message, flush=True)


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
