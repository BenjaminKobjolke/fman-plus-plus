from fman.impl.overwrite_dialog import OverwriteChoice


class MockProgressDialog:
	def __init__(self, test_case):
		self._test_case = test_case
		self._progress = 0
		self.task_size = 0
		self.final_size_calls = 0
		self._expected_alerts = []
		self._expected_overwrites = []
		self._expected_prompts = []
		self.workers = None
		self.canceled = False
	def set_task_size(self, size):
		self.task_size = size
	def mark_size_final(self):
		self.final_size_calls += 1
	def expect_alert(self, args, answer, kwargs=None):
		self._expected_alerts.append((args, answer, kwargs))
	def verify_expected_dialogs_were_shown(self):
		self._test_case.assertEqual(
			[], self._expected_alerts, 'Did not receive all expected alerts.'
		)
		self._test_case.assertEqual(
			[], self._expected_overwrites,
			'Did not receive all expected overwrite dialogs.'
		)
		self._test_case.assertEqual(
			[], self._expected_prompts, 'Did not receive all expected prompts.'
		)
	def expect_overwrite(self, text, answer):
		self._expected_overwrites.append((text, answer))
	def expect_prompt(self, args, answer):
		self._expected_prompts.append((args, answer))
	def show_overwrite_dialog(self, text, details):
		if not self._expected_overwrites:
			self._test_case.fail('Unexpected overwrite dialog: %r' % text)
			return OverwriteChoice.ABORT
		expected_text, answer = self._expected_overwrites.pop(0)
		self._test_case.assertEqual(expected_text, text, 'Wrong overwrite text')
		return answer
	def show_input(self, *args, **_):
		if not self._expected_prompts:
			self._test_case.fail('Unexpected prompt: %r' % args[0])
			return None
		expected_args, answer = self._expected_prompts.pop(0)
		self._test_case.assertEqual(expected_args, args, 'Wrong prompt')
		return answer
	def show_alert(self, *args, **kwargs):
		if not self._expected_alerts:
			self._test_case.fail('Unexpected alert: %r' % args[0])
			return
		expected_args, answer, expected_kwargs = self._expected_alerts.pop(0)
		self._test_case.assertEqual(expected_args, args, "Wrong alert")
		if expected_kwargs is not None:
			self._test_case.assertEqual(
				expected_kwargs, kwargs, "Wrong alert options"
			)
		return answer
	def set_text(self, text):
		pass
	def was_canceled(self):
		return self.canceled
	def get_progress(self):
		return self._progress
	def set_progress(self, progress):
		self._progress = progress
	def show_workers(self, workers):
		self.workers = workers
