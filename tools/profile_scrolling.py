"""Profile repeated real-pane scrolling in disposable Windows UI sessions."""
import argparse
from dataclasses import dataclass
import io
import json
import os
from pathlib import Path
import pstats
import sys
import time
from unittest.mock import patch

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
from parser import _bounded_int, parser as driver_parser
from restart import clear_restart_marker, stop_for_restart
from session_api import api
from session_reaper import SESSION_FILE, close_session

ROOT = Path(__file__).resolve().parents[1]
BATCH = 16
TIMEOUT = 120
CYCLES = 5


@dataclass(frozen=True)
class Settings:
	count: int
	output: Path
	profiled: bool
	rows: int = 500
	minutes: int = 5


def _request(session, method, path, payload=None):
	profile = session.get('profile')
	if profile is not None:
		session_file = Path(profile).parent / SESSION_FILE
		if session_file.exists():
			os.utime(session_file, None)
	return api(session, method, path, payload, timeout=30)


def _state(session):
	return _request(session, 'GET', '/v1/state')


def _command(session, name, args):
	_request(session, 'POST', '/v1/command',
		{'name': name, 'args': args, 'pane': 0})


def _wait(session, predicate):
	deadline = time.perf_counter() + TIMEOUT
	while time.perf_counter() < deadline:
		state = _state(session)
		if predicate(state):
			return state
		time.sleep(.02)
	raise RuntimeError('Timed out waiting for the fixture cursor or path.')


def _ends_with(state, name):
	return (state['panes'][0]['cursor'] or '').endswith('/' + name)


def _keys(session, keys):
	_request(session, 'POST', '/v1/keys', {'keys': keys})


def _open(session, path, count):
	url = 'file://' + Path(path).resolve().as_posix()
	_command(session, 'open_directory', {'url': url})
	deadline = time.perf_counter() + TIMEOUT
	while time.perf_counter() < deadline:
		listing = _request(session, 'GET', '/v1/listing?pane=0')
		if listing['row_count'] == count:
			_keys(session, ['Home'])
			_wait(session, lambda state: _ends_with(state, 'file_00000.txt'))
			return
		time.sleep(.25)
	raise RuntimeError('Large fixture did not finish listing.')


def _resources(session):
	process = psutil.Process(session.get('fman_pid') or session['pid'])
	cpu = process.cpu_times()
	return {'cpu_s': cpu.user + cpu.system,
		'rss': process.memory_info().rss,
		'handles': process.num_handles()}


def _traverse(session, count, down, rows=None):
	start = time.perf_counter()
	before = _resources(session)
	end = count if rows is None else min(count, rows)
	current = 0 if down else end - 1
	timings = []
	while current != (end - 1 if down else 0):
		amount = min(BATCH, end - 1 - current if down else current)
		target = current + amount if down else current - amount
		tick = time.perf_counter()
		_keys(session, ['Down' if down else 'Up'] * amount)
		_wait(session, lambda state: _ends_with(
			state, 'file_%05d.txt' % target))
		timings.append(time.perf_counter() - tick)
		current = target
	after = _resources(session)
	elapsed = time.perf_counter() - start
	print('%s pass: %d rows, %.1f rows/s' % (
		'down' if down else 'up', end - 1,
		(end - 1) / max(elapsed, .001)), flush=True)
	return {'direction': 'down' if down else 'up',
		'elapsed_s': elapsed,
		'cpu_s': after['cpu_s'] - before['cpu_s'],
		'before': before, 'after': after, 'batch_seconds': timings}


def _small_probe(session, root):
	start = time.perf_counter()
	_open(session, root, 32)
	_traverse(session, 32, True)
	_traverse(session, 32, False)
	return time.perf_counter() - start


def _cycle_allowed(cycle, deadline, now=None):
	return cycle < 2 or (now if now is not None else time.perf_counter()) < deadline


def _write_result(output, suffix, result):
	(output / (suffix + '.json')).write_text(
		json.dumps(result, indent=2), encoding='utf-8')


def _measure_cycles(session, settings, suffix, result):
	output = settings.output
	deadline = time.perf_counter() + settings.minutes * 60
	for cycle in range(CYCLES):
		if not _cycle_allowed(cycle, deadline):
			break
		result['cycles'].append({
			'number': cycle + 1,
			'down': _traverse(session, settings.count, True, settings.rows),
			'up': _traverse(session, settings.count, False, settings.rows)})
		result['finished'] = cycle + 1 >= 2 and time.perf_counter() >= deadline
		_write_result(output, suffix, result)
		if cycle == 0:
			(output / (suffix + '-cycle-%s.png' % (cycle + 1))).write_bytes(
				_request(session, 'GET', '/v1/screenshot'))
		if cycle >= 1 and time.perf_counter() >= deadline:
			break
	if result['cycles']:
		cycle = result['cycles'][-1]['number']
		(output / (suffix + '-cycle-%s.png' % cycle)).write_bytes(
			_request(session, 'GET', '/v1/screenshot'))


def _run(settings, width, height, suffix):
	output = settings.output
	session = None
	original = fman_ui.launch_command
	profile_path = output / (suffix + '.prof')

	def launch(session_data, environment, repository_root, python):
		command, cwd = original(
			session_data, environment, repository_root, python)
		if settings.profiled:
			command = [command[0], '-m', 'cProfile', '-o',
				str(profile_path), *command[1:]]
		return command, cwd

	try:
		args = driver_parser().parse_args(
			['launch', '--large', str(settings.count)])
		with patch.object(fman_ui, 'launch_command', launch):
			session = fman_ui._launch(args)
		root = Path(session['left']) / 'large'
		small = Path(session['left']) / 'scroll-small'
		small.mkdir()
		for index in range(32):
			(small / ('file_%05d.txt' % index)).write_text('', encoding='utf-8')
		window = _request(session, 'POST', '/v1/window',
			{'width': width, 'height': height})
		result = {'build': session['build'], 'count': settings.count,
			'window': window, 'profiled': settings.profiled, 'cycles': []}
		result['small_before_s'] = _small_probe(session, small)
		_open(session, root, settings.count)
		time.sleep(5)
		_measure_cycles(session, settings, suffix, result)
		result['small_after_s'] = _small_probe(session, small)
		_write_result(output, suffix, result)
		stop_for_restart(session, _request)
		if settings.profiled:
			if not profile_path.is_file():
				raise RuntimeError('Graceful exit produced no profile.')
			text = io.StringIO()
			pstats.Stats(str(profile_path), stream=text).sort_stats(
				'cumulative').print_stats(60)
			(output / (suffix + '-profile.txt')).write_text(
				text.getvalue(), encoding='utf-8')
		try:
			with patch.object(fman_ui, 'launch_command', original):
				fman_ui._start_fman(session, Path(session['profile']).parent)
		finally:
			clear_restart_marker(Path(session['profile']).parent)
		_request(session, 'POST', '/v1/window', {'width': width, 'height': height})
		result['small_restart_s'] = _small_probe(session, small)
		_open(session, root, settings.count)
		time.sleep(5)
		result['restart_down'] = _traverse(session, settings.count, True, settings.rows)
		result['finished'] = True
		_write_result(output, suffix, result)
	finally:
		if session is not None:
			try:
				stop_for_restart(session, _request)
			finally:
				close_session(Path(session['profile']).parent)


def main() -> None:
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument('--count', type=int, choices=(5000, 20000), default=5000)
	parser.add_argument('--output', type=Path, required=True)
	parser.add_argument('--profiled', action='store_true')
	# One row would leave no cursor move to time.
	parser.add_argument('--rows', type=_bounded_int(2), default=500)
	parser.add_argument('--minutes', type=_bounded_int(1), default=5)
	parser.add_argument('--window', choices=('1000x700', '1280x800'),
		default='1000x700')
	args = parser.parse_args()
	if sys.platform != 'win32':
		parser.error('This diagnostic requires a Windows desktop.')
	output = args.output.resolve()
	try:
		output.mkdir(parents=True, exist_ok=False)
	except FileExistsError:
		parser.error('output directory already exists: %s' % output)
	settings = Settings(args.count, output, args.profiled, args.rows, args.minutes)
	width, height = (int(value) for value in args.window.split('x'))
	_run(settings, width, height, '%sx%s' % (width, height))


if __name__ == '__main__':
	main()
