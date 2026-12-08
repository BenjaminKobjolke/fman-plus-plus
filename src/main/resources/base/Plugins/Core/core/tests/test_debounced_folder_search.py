from unittest import TestCase
from unittest.mock import Mock

from core.debounced_folder_search import DebouncedFolderSearch


class DebouncedFolderSearchTest(TestCase):
	class Timer:
		def __init__(self, fn):
			self.fn = fn
			self.cancelled = False

		def cancel(self):
			self.cancelled = True

	class TimerStarter:
		def __init__(self):
			self.timers = []

		def __call__(self, _delay, fn):
			timer = DebouncedFolderSearchTest.Timer(fn)
			self.timers.append(timer)
			return timer

	def _search(self, find_folders):
		self.timers = self.TimerStarter()
		search = DebouncedFolderSearch(find_folders, start_timer=self.timers)
		search.set_refresh(self.refresh)
		return search

	def setUp(self):
		self.refresh = Mock()

	def test_searches_after_timer_and_caches_results(self):
		find_folders = Mock(return_value=['project-folder'])
		search = self._search(find_folders)

		self.assertIsNone(search('project'))
		self.assertEqual(1, len(self.timers.timers))
		self.timers.timers[0].fn()

		self.assertEqual(['project-folder'], search('project'))
		self.assertEqual(1, len(self.timers.timers))
		find_folders.assert_called_once_with('project')
		self.refresh.assert_called_once_with()

	def test_new_query_cancels_pending_search(self):
		find_folders = Mock(return_value=['project-folder'])
		search = self._search(find_folders)

		self.assertIsNone(search('pro'))
		self.assertIsNone(search('proj'))
		self.assertTrue(self.timers.timers[0].cancelled)
		self.timers.timers[1].fn()

		find_folders.assert_called_once_with('proj')
		self.refresh.assert_called_once_with()

	def test_failed_search_caches_empty_result_and_refreshes(self):
		find_folders = Mock(side_effect=RuntimeError('search failed'))
		search = self._search(find_folders)

		self.assertIsNone(search('project'))
		self.timers.timers[0].fn()

		self.assertEqual([], search('project'))
		find_folders.assert_called_once_with('project')
		self.refresh.assert_called_once_with()
