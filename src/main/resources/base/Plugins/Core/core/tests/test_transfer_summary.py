"""Core's transfer lifecycle contributes selected roots and final outcomes."""

from core.fileoperations import CopyFiles
from core.tests import StubFS
from core.tests.mock_progress_dialog import MockProgressDialog
from fman.impl.transfer_summary import TransferSummary, TransferVerb
from fman.url import as_url
from tempfile import TemporaryDirectory
from unittest import TestCase

import os
from fman.impl.overwrite_dialog import OverwriteChoice

class CoreTransferSummaryTest(TestCase):
	def test_copy_counts_top_level_files_and_folders(self):
		with TemporaryDirectory() as root:
			source = os.path.join(root, 'source')
			destination = os.path.join(root, 'destination')
			os.makedirs(source)
			os.makedirs(destination)
			file_path = os.path.join(source, 'one.txt')
			with open(file_path, 'w') as stream:
				stream.write('one')
			folder_path = os.path.join(source, 'folder')
			os.makedirs(folder_path)
			with open(os.path.join(folder_path, 'nested.txt'), 'w') as stream:
				stream.write('nested')
			fs = StubFS()
			summary = TransferSummary(TransferVerb.COPY, clock=lambda: 0.0)
			operation = CopyFiles(
				[as_url(file_path), as_url(folder_path)], as_url(destination),
				fs=fs, summary=summary,
			)
			operation._dialog = MockProgressDialog(self)
			operation()
			operation._dialog.verify_expected_dialogs_were_shown()

		self.assertEqual(
			'Copied 1 file and 1 folder in 0.0 s', summary.finish()
		)

	def test_skipped_selection_suppresses_success(self):
		with TemporaryDirectory() as root:
			source = os.path.join(root, 'source.txt')
			destination = os.path.join(root, 'destination')
			os.mkdir(destination)
			with open(source, 'w') as stream:
				stream.write('source')
			with open(os.path.join(destination, 'source.txt'), 'w') as stream:
				stream.write('existing')
			fs = StubFS()
			summary = TransferSummary(TransferVerb.COPY, clock=lambda: 0.0)
			operation = CopyFiles(
				[as_url(source)], as_url(destination), fs=fs, summary=summary,
			)
			operation._dialog = MockProgressDialog(self)
			operation._dialog.expect_overwrite(
				'source.txt exists. Do you want to overwrite it?',
				OverwriteChoice.SKIP,
			)
			operation()
			operation._dialog.verify_expected_dialogs_were_shown()

		self.assertIsNone(summary.finish())

