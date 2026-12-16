"""Launch options, demo arguments and exit wait for the command-error recording."""

from types import SimpleNamespace
import time

from command_error_fixture import RECORDING_DEMO_ID
from command_error_recording import (
	RecordingOptions, record_command_error_demo, run_owned_recording,
)

EXIT_TIMEOUT_S = 20


def launch_args():
	"""Ordinary launch options with only the command-error fixture enabled."""
	return SimpleNamespace(
		left=None, right=None, large=0, large_text=False, deep=0, archive=0,
		archive_large_file=False, core_settings=None, previous_version=None,
		first_start=False, demo=None, plugin_info_fixtures=False,
		plugin_update_fixtures=False, mapped_drive=False, virtual_phone=False,
		network_share=False, platform_test_plugin=False, shortcuts=False,
		favorites_plugin=False, command_error_fixture=True,
		binding_conflict_plugin=False, test_editor=False, frozen_exe=None,
	)


def session_fields(options):
	"""Session keys that start demo 60; none for an ordinary launch."""
	if options is None:
		return {}
	return {
		'demo': RECORDING_DEMO_ID,
		'requested_window': {'width': options.width, 'height': options.height},
		'command_error_recording': options.session_data(),
	}


def demo_arguments(session):
	"""fman arguments that start the session's demo and its recorder."""
	if 'demo' not in session:
		return []
	arguments = ['--automation-demo', str(session['demo'])]
	recording = session.get('command_error_recording')
	if recording is not None:
		arguments += [
			'--automation-demo-port', str(recording['port']),
			'--automation-demo-width', str(recording['width']),
			'--automation-demo-height', str(recording['height']),
		]
	return arguments


def run_recording(args, launch, close, api, identity):
	"""Own demo 60's session from launch to close and return its evidence."""
	def record(session, options):
		evidence = record_command_error_demo(session, options, api)
		wait_for_exit(session, identity)
		return evidence
	return run_owned_recording(
		RecordingOptions.from_namespace(args), launch, record, close)


def wait_for_exit(session, identity, timeout_s=EXIT_TIMEOUT_S):
	"""Keep the launcher alive until demo 60 ends naturally after evidence."""
	if session.get('pid') is None or session.get('fman_pid') is None:
		return
	expected = (session['fman_pid'], session['fman_start_time'])
	deadline = time.monotonic() + timeout_s
	while identity(session['pid'], session) == expected:
		remaining = deadline - time.monotonic()
		if remaining <= 0:
			raise TimeoutError('Command-error demo did not exit after evidence.')
		time.sleep(min(.1, remaining))
