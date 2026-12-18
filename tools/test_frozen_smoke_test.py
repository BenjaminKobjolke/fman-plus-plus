"""Exercise the frozen smoke test's polling on slow CI runners."""
import json
import subprocess
import unittest
from unittest.mock import patch

import frozen_smoke_test as smoke


class FrozenSmokeTest(unittest.TestCase):
	def test_poll_retries_a_transient_driver_read_timeout(self):
		responses = [
			subprocess.CompletedProcess([], 1, json.dumps({'error': 'timed out'})),
			subprocess.CompletedProcess([], 0, json.dumps({'files': ['file:///fixture']})),
		]
		with patch.object(smoke.subprocess, 'run', side_effect=responses), \
				patch.object(smoke.time, 'sleep'):
			self.assertEqual({'fixture'}, smoke.wait_for(lambda: smoke.pane_names('session')))

	def test_poll_does_not_retry_other_driver_errors(self):
		response = subprocess.CompletedProcess([], 1, json.dumps({'error': 'unauthorized'}))
		with patch.object(smoke.subprocess, 'run', return_value=response) as run:
			with self.assertRaisesRegex(smoke.SmokeTestFailure, 'unauthorized'):
				smoke.wait_for(lambda: smoke.pane_names('session'))
			run.assert_called_once()

	def test_persistent_read_timeout_fails_the_smoke_check(self):
		response = subprocess.CompletedProcess([], 1, json.dumps({'error': 'timed out'}))
		with patch.object(smoke.subprocess, 'run', return_value=response), \
				patch.object(smoke.time, 'monotonic', side_effect=[0, 0, 2]), \
				patch.object(smoke.time, 'sleep'):
			with self.assertRaisesRegex(smoke.SmokeTestFailure, 'timed out'):
				smoke.wait_for(lambda: smoke.pane_names('session'), timeout=1)


if __name__ == '__main__':
	unittest.main()
