"""Track when each gathered top-level item has fully transferred."""
from threading import Lock


class TransferCompletion:
	def __init__(self, on_items_done):
		# Called with a list: one batch task can finish thousands of items, and
		# each call may wait for the GUI thread.
		self._on_items_done = on_items_done
		self._lock = Lock()
		self._current = None
		self._tasks = {}

	def begin_item(self, url):
		with self._lock:
			item = {
				'url': url, 'pending': 0, 'incomplete': False, 'gathered': False
			}
			self._current = item
			return item

	def add_task(self, task):
		self.add_task_for_items(task, [self._current])

	def add_task_for_items(self, task, items):
		with self._lock:
			self._tasks[task] = items
			for item in items:
				item['pending'] += 1

	def mark_incomplete(self, item=None):
		with self._lock:
			(item or self._current)['incomplete'] = True

	def end_item(self):
		self.end_item_record(self._current)

	def end_item_record(self, item):
		with self._lock:
			item['gathered'] = True
			if self._current is item:
				self._current = None
			url = self._take_ready(item)
		if url is not None:
			self._on_items_done([url])

	def task_finished(self, task, succeeded):
		with self._lock:
			items = self._tasks.pop(task)
			urls = []
			for item in items:
				item['pending'] -= 1
				if not succeeded:
					item['incomplete'] = True
				url = self._take_ready(item)
				if url is not None:
					urls.append(url)
		if urls:
			self._on_items_done(urls)

	@staticmethod
	def _take_ready(item):
		if not item['gathered'] or item['pending']:
			return None
		return None if item['incomplete'] else item['url']
