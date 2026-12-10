from pathlib import Path
from unittest import TestCase
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))

import theme_reload


class FakeLinksApi:
	"""Answers /v1/links with the next history; the last one repeats."""

	def __init__(self, histories):
		self._histories = list(histories)
		self.calls = []

	def __call__(self, session, method, path, payload=None):
		self.calls.append((method, path))
		texts = self._histories.pop(0) if len(self._histories) > 1 \
			else self._histories[0]
		return {'opened_urls': [], 'status_messages': [
			{'text': text, 'links': []} for text in texts]}


class ThemeReloadTest(TestCase):
	def _wait(self, histories, wait_ms=300):
		api = FakeLinksApi(histories)
		before = theme_reload.status_texts({}, api)
		return theme_reload.wait_for_theme_reload({}, api, before, wait_ms)

	def test_returns_a_reload(self):
		reload = self._wait([['Ready'], ['Ready', "Theme 'X' reloaded."]])
		self.assertEqual((True, "Theme 'X' reloaded."), (
			reload.ok, reload.text))
		self.assertGreaterEqual(reload.elapsed_ms, 0)

	def test_returns_a_failed_reload(self):
		text = "Theme 'X' not reloaded: Expecting value"
		reload = self._wait([[], [text]])
		self.assertEqual((False, text), (reload.ok, reload.text))

	def test_returns_none_without_a_new_message(self):
		self.assertIsNone(self._wait([["Theme 'X' reloaded."]], 200))

	def test_ignores_unrelated_messages(self):
		self.assertIsNone(self._wait([[], ['Copied 1 file']], 200))


if __name__ == '__main__':
	from unittest import main
	main()
