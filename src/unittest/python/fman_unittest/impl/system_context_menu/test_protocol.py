from dataclasses import replace
from fman.impl.system_context_menu import protocol
from fman.impl.system_context_menu.models import ActionSelected, \
	Activity, FailureStage, MenuCancelled, MenuEntry, MenuFailed, MenuRequest, \
	Modifiers, ShellInvoked, ShellTarget, TargetKind
from fman.impl.system_context_menu.protocol import FrameReader, ProtocolError
from fman.impl.system_context_menu.targets import MAX_TARGET_CHARACTERS
from unittest import TestCase

import json

REQUEST = MenuRequest(
	ShellTarget(TargetKind.ITEMS, (
		'C:\\ä 日本\\😀 100%25.txt', 'C:\\ä 日本\\\ud800'
	)),
	(MenuEntry('Cut', 'Ctrl+X', 1), MenuEntry('-', '', None)),
	(-1200, 40), Modifiers.SHIFT | Modifiers.CONTROL
)


def frame(message):
	return protocol.encode_frame(message, protocol.MAX_REPLY_BYTES)


def payload(data):
	reader = FrameReader(protocol.MAX_REQUEST_BYTES)
	result, = reader.frames(data)
	return result


class FrameReaderTest(TestCase):
	def setUp(self):
		self.reader = FrameReader(20)

	def test_joins_a_frame_that_arrives_byte_by_byte(self):
		received = []
		for byte in frame('hello'):
			received.extend(self.reader.frames(bytes([byte])))
		self.assertEqual([b'"hello"'], received)

	def test_splits_frames_that_arrive_together(self):
		data = frame('one') + frame('two') + frame('three')[:-1]
		self.assertEqual([b'"one"', b'"two"'], list(self.reader.frames(data)))

	def test_refuses_an_oversized_frame_before_its_content_arrives(self):
		header = frame('x' * 30)[:4]
		with self.assertRaises(ProtocolError):
			list(self.reader.frames(header))

	def test_yields_a_valid_frame_before_refusing_the_next(self):
		frames = self.reader.frames(frame('ok') + frame('x' * 30))
		self.assertEqual(b'"ok"', next(frames))
		with self.assertRaises(ProtocolError):
			next(frames)

	def test_refuses_to_encode_what_the_other_side_would_refuse(self):
		with self.assertRaises(ProtocolError):
			protocol.encode_frame('x' * 30, 20)


class RequestTest(TestCase):
	def test_round_trip_keeps_every_character(self):
		data = protocol.encode_request(REQUEST)
		self.assertEqual(REQUEST, protocol.decode_request(payload(data)))

	def test_largest_target_fits_into_a_frame(self):
		target = ShellTarget(TargetKind.ITEMS, ('😀' * MAX_TARGET_CHARACTERS,))
		request = MenuRequest(target, REQUEST.entries, (0, 0), Modifiers.NONE)
		self.assertTrue(payload(protocol.encode_request(request)))

	def test_accepts_every_kind_of_target(self):
		for kind, *paths in (
			(TargetKind.BACKGROUND, 'C:\\'), (TargetKind.BACKGROUND, 'C:\\a'),
			(TargetKind.ITEMS, 'C:\\', 'D:\\'),
			(TargetKind.ITEMS, '\\\\server\\a', '\\\\server\\b'),
			(TargetKind.ITEMS, '\\\\server\\a\\b', '\\\\server\\a\\c')
		):
			with self.subTest(kind=kind, paths=paths):
				request = replace(REQUEST, target=ShellTarget(kind, tuple(paths)))
				data = payload(protocol.encode_request(request))
				self.assertEqual(request, protocol.decode_request(data))

	def test_refuses_malformed_requests(self):
		valid = json.loads(payload(protocol.encode_request(REQUEST)))
		for key, value in (
			('kind', 'other'), ('paths', []), ('paths', 'C:\\'),
			('paths', [1]), ('entries', [['Cut', 'Ctrl+X']]),
			('entries', [['Cut', 'Ctrl+X', True]]),
			('entries', [['Cut', 'Ctrl+X', 0]]),
			('entries', [['Cut', '', 1], ['Copy', '', 1]]),
			('entries', [['Cut', '', None]]), ('entries', [['-', '', 1]]),
			('kind', 'background'), ('paths', ['C:\\a', 'C:\\b\\c']),
			('paths', ['C:\\', 'C:\\a']), ('paths', ['a.txt']), ('paths', ['']),
			('position', [1]), ('position', [1, '2']), ('modifiers', 'shift'),
			('modifiers', 64)
		):
			with self.subTest(key=key, value=value):
				with self.assertRaises(ProtocolError):
					protocol.decode_request(json.dumps({**valid, key: value}))
		del valid['paths']
		with self.assertRaises(ProtocolError):
			protocol.decode_request(json.dumps(valid))


class ReplyTest(TestCase):
	def test_activity_round_trip(self):
		for activity in Activity:
			with self.subTest(activity=activity):
				data = payload(protocol.encode_activity(activity))
				self.assertEqual(activity, protocol.decode_reply(data, ()))

	def test_round_trip(self):
		for result in (
			MenuCancelled(), ActionSelected(1), ShellInvoked(),
			MenuFailed(FailureStage.MENU)
		):
			with self.subTest(result=result):
				data = payload(protocol.encode_result(result))
				self.assertEqual(result, protocol.decode_reply(data, {1}))

	def test_refuses_malformed_results(self):
		for message in (
			{}, [], None, 'cancelled', {'result': 'other'},
			{'result': 'action'}, {'result': 'action', 'id': 2},
			{'result': 'action', 'id': True}, {'result': 'action', 'id': [1]},
			{'result': 'failed', 'stage': 'other'}, {'activity': 'other'}
		):
			with self.subTest(message=message):
				with self.assertRaises(ProtocolError):
					protocol.decode_reply(json.dumps(message), {1})
		for data in (b'', b'\xff\xfe\xfd', b'{', b'[' * 4000):
			with self.subTest(data=data[:4]):
				with self.assertRaises(ProtocolError):
					protocol.decode_reply(data, {1})

	def test_error_does_not_quote_the_message(self):
		with self.assertRaises(ProtocolError) as context:
			protocol.decode_reply(b'{"result": "C:/secret"}', {1})
		self.assertNotIn('secret', str(context.exception))
		self.assertTrue(context.exception.__suppress_context__)


class HelloTest(TestCase):
	def test_accepts_only_this_sessions_token(self):
		data = payload(protocol.encode_hello('token'))
		self.assertTrue(protocol.is_valid_hello(data, 'token'))
		for message in ({'token': 'tokeN'}, {'token': 'ä'}, {'token': 1}, {}, []):
			with self.subTest(message=message):
				self.assertFalse(
					protocol.is_valid_hello(json.dumps(message), 'token')
				)
