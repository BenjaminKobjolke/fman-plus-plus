"""Run a validated Robocopy plan while reporting progress and partial results."""

import ntpath
import os
import fman
from fman.url import as_url
from fman.impl.transfer_summary import STATUS_TIMEOUT, TransferSummary, TransferVerb

from . import logs, planner, windows
from .color_labels import MoveLabels
from .jobs import Plan, exit_description
from .paths import native_path


TRANSFER_TIMEOUT = 24 * 60 * 60


class Transfer(fman.Task):
	def __init__(self, title: str, plan: Plan, log_path: str | None,
			executable: str, summary: TransferSummary | None = None) -> None:
		super().__init__(title, size=max(1, len(plan.jobs)), fn=self._perform)
		self.plan = plan
		self.log_path = log_path
		self.executable = executable
		self._summary = summary
		self._add_selected_sources()
		self.summary = ''
		self.colors_changed = False
		self._last_text = -1.0
		self._result_codes: list[int] = []

	def _add_selected_sources(self) -> None:
		if self._summary is None:
			return
		seen = set()
		for job in self.plan.jobs:
			for entry in job.entries:
				if entry.path not in seen:
					self._summary.add_selection(entry.path, entry.is_dir)
					seen.add(entry.path)

	def _sync_comments(self) -> None:
		pairs = []
		for job in self.plan.jobs:
			for entry in job.entries:
				destination = ntpath.join(self.plan.destination, entry.name)
				if not os.path.lexists(native_path(destination)):
					continue
				if self.plan.move and os.path.lexists(native_path(entry.path)):
					continue
				pairs.append((as_url(entry.path), as_url(destination)))
		if not pairs:
			return
		# Import lazily because the Robocopy tests run without Core on sys.path.
		from core.descript_ion import copy_comments, move_comments
		try:
			if self.plan.move:
				move_comments(pairs)
			else:
				copy_comments(pairs)
		except OSError as error:
			self.show_alert('Could not update file comments: %s' % error)

	def _check(self) -> None:
		self.check_canceled()
		elapsed = self._summary.elapsed_seconds
		if elapsed - self._last_text >= 1:
			verb = 'Moving' if self.plan.move else 'Copying'
			seconds = int(elapsed)
			self.set_text('%s with Robocopy — %02d:%02d:%02d elapsed' % (
				verb, seconds // 3600, seconds // 60 % 60, seconds % 60))
			self._last_text = elapsed

	def _perform(self) -> None:
		if self._summary is None:
			self._summary = TransferSummary(
				TransferVerb.MOVE if self.plan.move else TransferVerb.COPY
			)
			self._add_selected_sources()
		self._last_text = -1.0
		transfer_log = None
		results: list[str] = []
		failed = False
		move_labels = MoveLabels(self.plan.move)
		try:
			transfer_log = (
				logs.TransferLog(self.log_path, str(self))
				if self.log_path else None
			)
			for index, job in enumerate(self.plan.jobs, 1):
				self._check()
				planner.recheck(self.plan, job, self._check)
				arguments = job.arguments(
					self.executable, self.plan.settings, self.plan.move, self.log_path
				)
				with move_labels.track(job, self._check):
					code, output = windows.run(
						arguments, check=self._check, timeout=TRANSFER_TIMEOUT,
					)
				results.append(exit_description(code))
				self._result_codes.append(code)
				self.set_progress(index)
				if code >= 8:
					failed = True
					details = output[-1500:].strip()
					message = '%s failed. %s' % (str(self), exit_description(code))
					if details:
						message += '\n\n' + details
					self.show_alert(message)
					break
			present = unknown = 0
			if self.plan.move:
				present, unknown, _examples = planner.remaining(
					(entry for job in self.plan.jobs for entry in job.entries),
					self.check_canceled,
				)
			self._summary.freeze()
			self.summary = '%s: %s' % (
				'Robocopy move' if self.plan.move else 'Robocopy copy',
				'; '.join(results) if results else 'No work was needed',
			)
			self._sync_comments()
			fman.show_status_message(
				self._status_message(failed, present, unknown),
				timeout_secs=STATUS_TIMEOUT,
			)
		except fman.Task.Canceled:
			self._summary.freeze()
			self._sync_comments()
			present, unknown, examples = planner.remaining(
				(entry for job in self.plan.jobs for entry in job.entries), lambda: None
			)
			self.summary = 'Canceled; partial changes may have been kept.'
			if present or unknown:
				self.summary += ' %d source item(s) remain%s.' % (
					present, ' or could not be checked' if unknown else '')
			if examples:
				self.summary += '\n' + '\n'.join(examples[:3])
			self.show_alert(self.summary)
		finally:
			self.colors_changed = move_labels.apply()
			if transfer_log:
				try:
					transfer_log.finish(
						self.summary or 'Transfer stopped before completion.'
					)
				except OSError as error:
					self.show_alert('Could not finish the Robocopy log: %s' % error)
				else:
					if self.plan.settings.open_log_on_finish:
						try:
							os.startfile(str(transfer_log.path))
						except OSError as error:
							self.show_alert(
								'Could not open the Robocopy log: %s' % error
							)
					try:
						transfer_log.prune(self.plan.settings.log_retention_count)
					except OSError as error:
						self.show_alert('Could not prune Robocopy logs: %s' % error)

	def _status_message(self, failed: bool, present: int, unknown: int) -> str:
		verb = 'move' if self.plan.move else 'copy'
		elapsed = self._summary.elapsed_seconds
		if failed:
			return 'Robocopy %s stopped with errors for %s in %.1f s' % (
				verb, self._summary.selection_text, elapsed
			)
		if any(code & 4 for code in self._result_codes):
			return 'Robocopy %s finished with mismatches for %s in %.1f s' % (
				verb, self._summary.selection_text, elapsed
			)
		if present or unknown:
			return (
				'Robocopy move finished with %d selected source items '
				'still present%s in %.1f s'
			) % (
				present,
				' or unchecked' if unknown else '',
				elapsed,
			)
		if not any(code & 1 for code in self._result_codes):
			gerund = 'moving' if self.plan.move else 'copying'
			return 'No files needed %s in %.1f s' % (gerund, elapsed)
		return 'Robocopy %s completed for %s in %.1f s' % (
			verb, self._summary.selection_text, elapsed
		)

