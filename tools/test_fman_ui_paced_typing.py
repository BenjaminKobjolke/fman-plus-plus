"""Deterministic tests for timed, single-character UI driver input."""

from pathlib import Path
import sys
from unittest import TestCase, main

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
from paced_typing import run_paced_typing
from paced_typing_args import PacedTypingOptions, TypingTarget


class _Timeline:
	"""Script API replies and advance time without a real desktop or sleep."""

	def __init__(self, replies):
		self.now_ms = 0
		self.sleeps = []
		self.calls = []
		self.replies = iter(replies)

	def clock(self):
		return self.now_ms / 1000

	def sleep(self, seconds):
		self.sleeps.append(round(seconds * 1000, 6))
		self.now_ms += seconds * 1000

	def api(self, session, method, path, payload=None):
		self.calls.append((method, path, payload))
		duration_ms, response = next(self.replies)
		self.now_ms += duration_ms
		if isinstance(response, Exception):
			raise response
		return response


def _popup(query='', titles=(), current_index=None):
	return {'dialog': {
		'type': 'QuicksearchWindow', 'title': 'Find files', 'text': 'Footer',
		'value': query, 'current_index': current_index,
		'items': [{'title': title, 'hint': 'H', 'description': 'D'}
			for title in titles],
	}}


def _pane(*files):
	return {'pane': 0, 'files': list(files)}


_DIALOG = '/v1/dialog'
_FILES = '/v1/files?pane=0'
_KEYS = '/v1/keys'
_NO_DIALOG = {'dialog': None}
_OK = {'ok': True}


class PacedTypingTest(TestCase):
	def _run(self, timeline, text='abc', target=TypingTarget.POPUP,
			interval=100, settle=1000):
		return run_paced_typing(
			PacedTypingOptions(text, target, interval, settle),
			{'session_id': 'sandbox'}, timeline.api, clock=timeline.clock,
			sleep=timeline.sleep).to_dict()

	def test_measures_paced_unicode_input_without_catching_up(self):
		baseline = _popup('seed', ('z', 'a'), 1)
		first = _popup('seedé', ('z', 'a'), 0)
		second = _popup('seedé猫')
		third = _popup('seedé猫x', ('a',), 0)
		final = _popup('seedé猫x', ('after wait',), 0)
		timeline = _Timeline([
			(250, baseline), (0, baseline), (10, _OK), (30, first),
			(0, first), (20, _OK), (250, second),
			(0, second), (10, _OK), (5, third),
			(0, third), (10, _OK), (5, third), (6, final),
		])

		result = self._run(timeline, 'é猫xy', settle=300)

		self.assertEqual(
			[('GET', _DIALOG, None)] +
			[(method, path, data) for char in 'é猫xy' for method, path, data in (
				('GET', _DIALOG, None), ('POST', _KEYS, {'text': char}),
				('GET', _DIALOG, None))] + [('GET', _DIALOG, None)],
			timeline.calls)
		self.assertEqual([60, 85, 285], timeline.sleeps)
		self.assertEqual('sandbox', result['session_id'])
		self.assertEqual('popup', result['target'])
		self.assertEqual(100, result['interval_ms'])
		self.assertEqual(300, result['settle_ms'])
		self.assertEqual(
			(-250, 0), (result['baseline']['start_ms'],
				result['baseline']['end_ms']))
		self.assertEqual(
			[{'title': name, 'hint': 'H', 'description': 'D'} for name in ('z', 'a')],
			result['baseline']['items'])
		letters = result['letters']
		self.assertEqual(list('é猫xy'), [row['character'] for row in letters])
		self.assertEqual(['é', 'é猫', 'é猫x', 'é猫xy'],
			[row['text_sent'] for row in letters])
		self.assertEqual([0, 100, 370, 470],
			[row['send_start_ms'] for row in letters])
		self.assertEqual([10, 120, 380, 480],
			[row['send_end_ms'] for row in letters])
		self.assertEqual([None, 100, 270, 100],
			[row['actual_gap_ms'] for row in letters])
		self.assertEqual([0, 0, 170, 0], [row['late_by_ms'] for row in letters])
		self.assertEqual('seedé', letters[0]['snapshot']['query'])
		self.assertEqual('Find files', letters[0]['snapshot']['title'])
		self.assertEqual('Footer', letters[0]['snapshot']['footer'])
		self.assertEqual(0, letters[0]['snapshot']['current_index'])
		self.assertEqual(2, letters[0]['snapshot']['count'])
		self.assertEqual((120, 370), (letters[1]['snapshot']['start_ms'],
			letters[1]['snapshot']['end_ms']))
		self.assertEqual([], letters[1]['snapshot']['items'])
		self.assertIsNone(letters[1]['snapshot']['current_index'])
		self.assertEqual(770, result['final_observation']['start_ms'])
		self.assertEqual(776, result['elapsed_ms'])
		self.assertEqual('after wait', result['final_observation']['items'][0]['title'])

	def test_pane_preserves_full_order_and_empty_list(self):
		files = [f'file://fixture/{index}.txt' for index in range(10, 0, -1)]
		timeline = _Timeline([
			(0, _NO_DIALOG), (0, _pane(*files)),
			(0, _NO_DIALOG), (0, _OK),
			(0, _NO_DIALOG), (0, _pane()),
			(0, _NO_DIALOG), (0, _pane(files[-1])),
		])
		result = self._run(timeline, 'x', TypingTarget.PANE, settle=0)

		self.assertEqual([_DIALOG, _FILES, _DIALOG, _KEYS,
			_DIALOG, _FILES, _DIALOG, _FILES],
			[path for _, path, _ in timeline.calls])
		self.assertEqual([], timeline.sleeps)
		self.assertEqual(files, result['baseline']['files'])
		self.assertEqual(10, result['baseline']['count'])
		self.assertEqual([], result['letters'][0]['snapshot']['files'])
		self.assertEqual(0, result['letters'][0]['snapshot']['count'])
		self.assertEqual([files[-1]], result['final_observation']['files'])

	def test_refuses_missing_or_wrong_dialog_before_typing(self):
		for target, response in (
			(TypingTarget.POPUP, _NO_DIALOG),
			(TypingTarget.POPUP, {'dialog': {'type': 'Prompt'}}),
			(TypingTarget.PANE, _popup()),
		):
			with self.subTest(target=target, response=response):
				timeline = _Timeline([(0, response)])
				with self.assertRaisesRegex(RuntimeError, 'dialog'):
					self._run(timeline, target=target)
				self.assertEqual([('GET', _DIALOG, None)], timeline.calls)

	def test_checks_the_target_again_before_sending_the_next_letter(self):
		popup = _popup()
		timeline = _Timeline([
			(0, popup), (0, popup), (0, _OK), (0, _popup('a')),
			(0, {'dialog': {'type': 'Prompt'}}),
		])
		with self.assertRaisesRegex(RuntimeError, 'Quicksearch'):
			self._run(timeline)
		self.assertEqual([('POST', _KEYS, {'text': 'a'})],
			[call for call in timeline.calls if call[0] == 'POST'])

	def test_invalid_responses_stop_before_the_next_input(self):
		for response in (None, {}, {'dialog': []},
			{'dialog': {**_popup()['dialog'], 'items': ['row']}},
			{'dialog': {**_popup()['dialog'], 'items': [{'title': 'row'}]}},
			{'dialog': {**_popup()['dialog'], 'current_index': True}},
			_popup('a', (), 0),
		):
			with self.subTest(response=response):
				popup = _popup()
				timeline = _Timeline([
					(0, popup), (0, popup), (0, _OK), (0, response),
				])
				with self.assertRaisesRegex(RuntimeError, 'malformed'):
					self._run(timeline)
				self.assertEqual(4, len(timeline.calls))
		for response in ({'pane': 0, 'samples': ['file://fixture/a']},
			_pane(3), {'pane': True, 'files': []}, {'pane': 1, 'files': []},
		):
			with self.subTest(response=response):
				timeline = _Timeline([(0, _NO_DIALOG), (0, response)])
				with self.assertRaisesRegex(RuntimeError, 'malformed'):
					self._run(timeline, target=TypingTarget.PANE)
				self.assertEqual(2, len(timeline.calls))

	def test_does_not_retry_timed_out_character(self):
		timeline = _Timeline([
			(0, _popup()), (0, _popup()), (0, TimeoutError('request timed out')),
		])
		with self.assertRaisesRegex(TimeoutError, 'request timed out'):
			self._run(timeline)
		self.assertEqual(('POST', _KEYS, {'text': 'a'}), timeline.calls[-1])
		self.assertEqual(3, len(timeline.calls))

	def test_rejects_malformed_character_acknowledgement(self):
		timeline = _Timeline([(0, _popup()), (0, _popup()), (0, {'ok': 1})])
		with self.assertRaisesRegex(RuntimeError, 'malformed'):
			self._run(timeline)
		self.assertEqual(3, len(timeline.calls))

	def test_invalid_options_are_refused_before_any_api_call(self):
		valid = ('abc', TypingTarget.POPUP, 100, 1000)
		for index, value in (
			(0, ''), (0, 'a' * 65), (0, 'a\nb'), (0, 'a\tb'), (0, '\u200b'),
			(1, 'other'), (2, 0), (2, 10001), (2, True),
			(3, -1), (3, 10001),
		):
			with self.subTest(index=index, value=value):
				options = list(valid)
				options[index] = value
				timeline = _Timeline([])
				with self.assertRaises(ValueError):
					self._run(timeline, *options)
				self.assertEqual([], timeline.calls)
		PacedTypingOptions('a' * 64, TypingTarget.PANE, 1, 0)
		PacedTypingOptions('abcdef', TypingTarget.PANE, 10000, 10000)
		with self.assertRaisesRegex(ValueError, '60000'):
			PacedTypingOptions('abcdefg', TypingTarget.PANE, 10000, 1)


if __name__ == '__main__':
	main()
