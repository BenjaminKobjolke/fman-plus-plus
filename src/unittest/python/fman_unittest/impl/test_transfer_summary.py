from unittest import TestCase

from fman.impl.transfer_summary import TransferSummary, TransferVerb


class TransferSummaryTest(TestCase):
	def test_formats_file_and_folder_counts(self):
		now = [10.0]
		summary = TransferSummary(TransferVerb.COPY, clock=lambda: now[0])
		summary.add_selection('one', False)
		summary.add_selection('two', True)
		summary.add_selection('three', False)
		now[0] = 11.3
		self.assertEqual('Copied 2 files and 1 folder in 1.3 s', summary.finish())

	def test_formats_large_counts_and_singular_plural(self):
		now = [0.0]
		summary = TransferSummary(TransferVerb.MOVE, clock=lambda: now[0])
		for i in range(1002):
			summary.add_selection(str(i), False)
		now[0] = 63.27
		self.assertEqual('Moved 1,002 files in 63.3 s', summary.finish())

		singular = TransferSummary(TransferVerb.EXTRACT, clock=lambda: 0.0)
		singular.add_selection('folder', True)
		self.assertEqual('Extracted 1 folder in 0.0 s', singular.finish())

	def test_elapsed_time_is_frozen_after_finish(self):
		now = [1.0]
		summary = TransferSummary(TransferVerb.COPY, clock=lambda: now[0])
		summary.add_selection('one', False)
		now[0] = 4.0
		self.assertEqual('Copied 1 file in 3.0 s', summary.finish())
		now[0] = 100.0
		self.assertEqual(3.0, summary.elapsed_seconds)
		self.assertEqual('Copied 1 file in 3.0 s', summary.finish())

	def test_incomplete_transfer_has_no_success_message(self):
		summary = TransferSummary(TransferVerb.COPY, clock=lambda: 5.0)
		summary.add_selection('one', False)
		summary.mark_incomplete()
		self.assertIsNone(summary.finish())

	def test_counts_a_selected_source_only_once(self):
		summary = TransferSummary(TransferVerb.COPY, clock=lambda: 0.0)
		summary.add_selection('same', False)
		summary.add_selection('same', False)
		self.assertEqual('Copied 1 file in 0.0 s', summary.finish())
