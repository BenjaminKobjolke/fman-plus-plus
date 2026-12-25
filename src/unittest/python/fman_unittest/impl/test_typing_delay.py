from fman.impl.typing_delay import DEFAULT_TYPING_DELAY_MS, \
	TYPING_DELAY_KEY, typing_delay_ms
from unittest import TestCase
from unittest.mock import patch


class TypingDelayTest(TestCase):
	def test_valid_value(self):
		self.assertEqual(400, self._delay({TYPING_DELAY_KEY: 400}))

	def test_zero_turns_the_delay_off(self):
		self.assertEqual(0, self._delay({TYPING_DELAY_KEY: 0}))

	def test_missing_key(self):
		self.assertEqual(DEFAULT_TYPING_DELAY_MS, self._delay({}))

	def test_invalid_values(self):
		for value in (-1, True, False, '200', 1.5, None):
			with self.subTest(value=value):
				self.assertEqual(
					DEFAULT_TYPING_DELAY_MS,
					self._delay({TYPING_DELAY_KEY: value})
				)

	def _delay(self, settings):
		with patch(
			'fman.impl.typing_delay.load_json', return_value=settings
		):
			return typing_delay_ms()
