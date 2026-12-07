"""Regression tests for running the fman UI harness outside fman."""

import subprocess
import sys
from pathlib import Path
from unittest import TestCase


class StandaloneCoreImportTest(TestCase):
	def test_fman_api_can_be_imported_without_fman_runtime(self):
		tools_dir = Path(__file__).resolve().parent
		result = subprocess.run(
			[
				sys.executable,
				'-c',
				'import sys; sys.path.insert(0, r"%s"); '
				'import test_fman_ui_fixtures' % tools_dir,
			],
			capture_output=True,
			check=False,
			text=True,
		)
		self.assertEqual(0, result.returncode, result.stderr)


if __name__ == '__main__':
	from unittest import main
	main()
