"""A helper process whose behavior process_test.py picks by name."""

from fman.impl.system_context_menu import protocol
from fman.impl.system_context_menu.helper import run_helper, TOKEN_VARIABLE
from fman.impl.system_context_menu.models import ActionSelected, \
	Activity, FailureStage, MenuCancelled, MenuFailed
from fman.impl.system_context_menu.targets import \
	MAX_TARGET_CHARACTERS, MAX_TARGET_COUNT
from functools import partial
from pathlib import Path
from PyQt5.QtNetwork import QLocalSocket
from time import sleep

import ctypes
import os
import subprocess
import sys

ACCESS_VIOLATION = 0xC0000005
LONG_PATH = 'C:\\' + '😀' * (MAX_TARGET_CHARACTERS // MAX_TARGET_COUNT)
# Names the file that tells a test what an action did.
ACTION_FILE_VARIABLE = 'FMAN_TEST_ACTION_FILE'
CANCELLED = protocol.encode_result(MenuCancelled())
SELECTED = protocol.encode_result(ActionSelected(1))

def crash(_=None):
	kernel32 = ctypes.windll.kernel32
	kernel32.GetCurrentProcess.restype = ctypes.c_void_p
	kernel32.TerminateProcess(
		ctypes.c_void_p(kernel32.GetCurrentProcess()),
		ctypes.c_uint(ACCESS_VIOLATION)
	)

def crash_in_native_call(_=None):
	from fman.impl.system_context_menu.com import call
	call(ctypes.memmove, 1, 1, 1)

def select_if_isolated(request):
	loaded = {'fman.impl.application_context', 'fman.impl.plugins'}
	isolated = not loaded.intersection(sys.modules) \
		and TOKEN_VARIABLE not in os.environ \
		and request.target.paths[0] not in ' '.join(sys.argv)
	return ActionSelected(2 if isolated else 1)

def count_long_names(request):
	return ActionSelected(
		sum(path == LONG_PATH for path in request.target.paths)
	)

def always(result):
	return lambda _: result

# Each returns the result to send.
PRESENTERS = {
	'count_long_names': count_long_names,
	'select': select_if_isolated,
	'select_first': always(ActionSelected(1)),
	'cancel': always(MenuCancelled()),
	'fail': always(MenuFailed(FailureStage.MENU)),
	'process_id': lambda _: ActionSelected(os.getpid()),
	'unknown_id': always(ActionSelected(99)),
	'separator_id': always(ActionSelected(3)),
	'crash_in_menu': crash,
	'crash_in_native_call': crash_in_native_call
}

# Longer than fman waits for a native call.
LONG_SECONDS = 7

def make_calls(connection, count, seconds):
	for _ in range(count):
		connection.send_activity(Activity.BUSY)
		sleep(seconds)
		connection.send_activity(Activity.IDLE)

def browse(connection):
	connection.send_activity(Activity.IDLE)
	sleep(LONG_SECONDS)
	connection.send_result(MenuCancelled())

def make_slow_calls(connection):
	make_calls(connection, 3, LONG_SECONDS / 3)
	connection.send_result(MenuCancelled())

def hang_in_call(connection):
	connection.send_activity(Activity.IDLE)
	make_calls(connection, 1, 60)

def crash_in_call(connection):
	connection.send_activity(Activity.IDLE)
	connection.send_activity(Activity.BUSY)
	crash_in_native_call()

def cancel_and_crash(connection):
	connection.send_result(MenuCancelled())
	crash()

def cancel_and_hang(connection):
	connection.send_result(MenuCancelled())
	sleep(60)

def act(connection, seconds=0):
	assert connection.start_action()
	sleep(seconds)

def fail_in_action(connection):
	act(connection)
	raise RuntimeError

def crash_in_action(connection):
	act(connection)
	crash()

def act_when_allowed(connection):
	if connection.start_action():
		Path(os.environ[ACTION_FILE_VARIABLE]).touch()

def launch_and_hang(connection):
	act(connection)
	program = subprocess.Popen(
		[sys.executable, '-c', 'import time; time.sleep(60)']
	)
	path = Path(os.environ[ACTION_FILE_VARIABLE])
	path.with_suffix('.tmp').write_text(str(program.pid))
	path.with_suffix('.tmp').rename(path)
	sleep(60)

# Each talks to fman itself.
SCENARIOS = {
	'shell': act,
	'slow_action': partial(act, seconds=LONG_SECONDS),
	'hang_in_action': partial(act, seconds=60),
	'fail_in_action': fail_in_action,
	'crash_in_action': crash_in_action,
	'act_when_allowed': act_when_allowed,
	'launch_and_hang': launch_and_hang,
	'browse': browse,
	'slow_calls': make_slow_calls,
	'hang_before_menu': lambda _: sleep(60),
	'hang_in_call': hang_in_call,
	'crash_in_call': crash_in_call,
	'cancel_and_crash': cancel_and_crash,
	'cancel_and_hang': cancel_and_hang
}

def show_menu(behavior, request, connection):
	if behavior in SCENARIOS:
		SCENARIOS[behavior](connection)
	else:
		connection.send_result(PRESENTERS[behavior](request))

# What to send after authenticating, instead of one proper result.
RAW_REPLIES = {
	'duplicate': CANCELLED + SELECTED,
	'result_then_garbage': CANCELLED + b'\xff' * 8,
	'oversized': b'\xff' * 8,
	'partial': SELECTED[:-1]
}

def reply_raw(data, channel):
	socket = QLocalSocket()
	socket.connectToServer(channel)
	socket.waitForConnected(5000)
	socket.write(protocol.encode_hello(os.environ[TOKEN_VARIABLE]))
	socket.waitForReadyRead(5000)
	socket.write(data)
	socket.waitForBytesWritten(5000)
	if data == RAW_REPLIES['partial']:
		socket.disconnectFromServer()
	# Stay alive so that only the parent's reaction can end this process.
	sleep(60)

if __name__ == '__main__':
	behavior, channel_name = sys.argv[1:]
	if behavior == 'crash_at_start':
		crash()
	elif behavior == 'hang_at_start':
		sleep(60)
	elif behavior == 'bad_token':
		os.environ[TOKEN_VARIABLE] = 'wrong'
		sys.exit(run_helper([channel_name]))
	elif behavior in RAW_REPLIES:
		reply_raw(RAW_REPLIES[behavior], channel_name)
	else:
		sys.exit(run_helper([channel_name], partial(show_menu, behavior)))
