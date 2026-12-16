from core.quicksearch_progress import content_progress, mention_progress
from unittest import TestCase


_TEXTS = {
	'files': '%s files',
	'indexing': 'Indexing… %s files',
	'checking': '%s files from index, checking…',
	'limit': '%s files (limit reached)',
	'searching': 'Searching %s / %s files',
	'searched': '%s files searched',
}


class MentionProgressTest(TestCase):
	def test_checking_count_and_finished_count(self):
		self.assertEqual(
			(True, '12,345 files from index, checking…'),
			mention_progress('count', 12345, False, False, _TEXTS, checking=True)
		)
		self.assertEqual(
			(False, '12,345 files'),
			mention_progress('count', 12345, True, False, _TEXTS, checking=True)
		)

	def test_count_mode_shows_running_count_and_truncated_total(self):
		self.assertEqual(
			(True, 'Indexing… 12,345 files'),
			mention_progress('count', 12345, False, False, _TEXTS)
		)
		self.assertEqual(
			(False, '48,210 files (limit reached)'),
			mention_progress('count', 48210, True, True, _TEXTS)
		)
		self.assertEqual(
			(False, '48,210 files'),
			mention_progress('count', 48210, True, False, _TEXTS)
		)
		self.assertEqual(
			(True, 'Indexing… 12,345 files'),
			mention_progress('unexpected', 12345, False, False, _TEXTS)
		)

	def test_bar_and_off_modes(self):
		self.assertEqual((True, ''), mention_progress(
			'bar', 12, False, False, _TEXTS
		))
		self.assertEqual((False, ''), mention_progress(
			'bar', 12, True, False, _TEXTS
		))
		self.assertIsNone(mention_progress(
			'off', 12, False, False, _TEXTS
		))


class ContentProgressTest(TestCase):
	def test_count_mode_shows_scan_count_and_final_total(self):
		self.assertEqual(
			(True, 'Searching 3,100 / 12,345 files'),
			content_progress(
				'count', 'needle', 3100, 12345, False, False, _TEXTS
			)
		)
		self.assertEqual(
			(False, '12,345 files searched'),
			content_progress(
				'count', 'needle', 12345, 12345, True, True, _TEXTS
			)
		)
		self.assertEqual(
			(True, 'Searching 3,100 / 12,345 files'),
			content_progress(
				'unexpected', 'needle', 3100, 12345, False, False, _TEXTS
			)
		)

	def test_empty_query_reports_index_progress(self):
		self.assertEqual(
			(True, 'Indexing… 12,345 files'),
			content_progress(
				'count', '', 0, 12345, True, False, _TEXTS
			)
		)
		self.assertEqual(
			(False, 'Indexing… 12,345 files'),
			content_progress(
				'count', '', 0, 12345, True, True, _TEXTS
			)
		)
		self.assertEqual(
			(True, '12,345 files from index, checking…'),
			content_progress(
				'count', '', 0, 12345, True, False, _TEXTS, checking=True
			)
		)

	def test_bar_and_off_modes(self):
		self.assertEqual((True, ''), content_progress(
			'bar', '', 0, 2, True, False, _TEXTS
		))
		self.assertEqual((False, ''), content_progress(
			'bar', '', 0, 2, True, True, _TEXTS
		))
		self.assertEqual((True, ''), content_progress(
			'bar', 'needle', 1, 2, False, False, _TEXTS
		))
		self.assertEqual((False, ''), content_progress(
			'bar', 'needle', 2, 2, True, True, _TEXTS
		))
		self.assertIsNone(content_progress(
			'off', 'needle', 1, 2, False, False, _TEXTS
		))
