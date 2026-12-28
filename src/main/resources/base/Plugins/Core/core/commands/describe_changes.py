"""Request, preview and apply file changes from a signed-in fman account."""

from core.change_planner import ChangePlan, PlanContext, plan_changes
from core.change_runner import ApplyChangesResult, apply_changes
from core.change_runner import _exists as _local_exists
from core.commands.util import get_opposite_pane, is_file_url
from core.describe_changes_dialog import (
	ApplyDescribedChanges, RefineDescribedChanges, format_change_operation,
	show_describe_changes_dialog,
)
from core.described_changes import (
	DescribeChangesRequest, DescribedChanges, DescribedItem,
)
from core.fman_account import clear_token, is_signed_in, signed_in_client
from core.fman_api import FmanApiAuthError, FmanApiClient, FmanApiError
from core.text_history import get_history, matching_history, remember_text
from datetime import datetime
from fman import (
	DirectoryPaneCommand, NO, PLATFORM, Task, YES, is_incognito, show_alert,
	show_input, show_status_message, submit_task,
)
from fman.fs import is_dir, query
from fman.url import basename
from html import escape
from time import monotonic, sleep
from typing import Any


__all__ = ['DescribeChanges']

DESCRIBE_CHANGES_HISTORY_SETTING = 'describe_changes_history'
_USE_ALL_FILES = 'No files selected. Use all files in this folder?'
_SIGNED_OUT = 'Signed out of fman account'
_TIME_FORMAT = '%Y-%m-%d %H:%M:%S'
_POLL_INTERVAL_SECONDS = 2
_POLL_TIMEOUT_SECONDS = 120
_POLL_TIMEOUT_MESSAGE = 'The AI service did not answer in time.'


class DescribeChanges(DirectoryPaneCommand):
	"""Turn a description into confirmed local file operations."""

	aliases = ('Describe changes',)

	def is_visible(self) -> bool:
		return is_signed_in()

	def __call__(self) -> None:
		folder_url = self.pane.get_path()
		if not is_file_url(folder_url):
			show_alert('Describe changes works in local folders only.')
			return
		files = self._select_files()
		if not files:
			return
		label = 'file' if len(files) == 1 else 'files'
		history = get_history(DESCRIBE_CHANGES_HISTORY_SETTING)
		message = (show_input(
			f'Describe changes for {len(files)} {label}. Your description, file names, '
			'sizes, dates and pane folder names go to the fman AI service.',
			get_completions=lambda query: matching_history(history, query),
		) or '').strip()
		if not message:
			return
		if not is_incognito():
			remember_text(DESCRIBE_CHANGES_HISTORY_SETTING, message)
		try:
			self._describe(folder_url, files, message)
		except FmanApiAuthError:
			clear_token()
			show_status_message(_SIGNED_OUT)
		except FmanApiError as error:
			_show_error_status(f'Could not describe changes: {error}')

	def _select_files(self) -> list[str]:
		files = self.pane.get_selected_files()
		if files:
			return files
		if show_alert(_USE_ALL_FILES, YES | NO, NO) != YES:
			return []
		self.pane.select_all()
		files = self.pane.get_selected_files()
		if not files:
			show_alert('No files to describe in this folder.')
		return files

	def _describe(self, folder_url: str, files: list[str], message: str) -> None:
		other_folder = self._other_folder()
		try:
			items = tuple(_describe_item(url) for url in files)
		except OSError as error:
			_show_error_status(f'Could not read the file selection: {error}')
			return
		request = DescribeChangesRequest(
			message=message, current_time=datetime.now().strftime(_TIME_FORMAT),
			folder_name=_folder_name(folder_url),
			other_folder_name=_folder_name(other_folder) if other_folder else None,
			items=items,
		)
		client = signed_in_client()
		if client is None:
			show_status_message(_SIGNED_OUT)
			return
		request_id = client.start_describe_changes(request)
		context = PlanContext(
			sent_names=frozenset(item.name for item in request.items),
			folder_url=folder_url, other_folder_url=other_folder,
			windows_rules=PLATFORM == 'Windows', exists=_local_exists,
		)
		self._preview_and_apply(client, request_id, context)

	def _preview_and_apply(
		self, client: FmanApiClient, request_id: int, context: PlanContext
	) -> None:
		while (answer := _wait_for_changes(client, request_id)) is not None:
			plan = plan_changes(answer.operations, context)
			decision = show_describe_changes_dialog(plan, answer.message)
			if decision is None:
				return
			if isinstance(decision, RefineDescribedChanges):
				client.refine_described_changes(request_id, decision.message)
				continue
			self._apply_selected(decision, context)
			return

	def _apply_selected(
		self, decision: ApplyDescribedChanges, context: PlanContext
	) -> None:
		# An unchecked change can leave another checked change's target occupied.
		plan = plan_changes((step.operation for step in decision.steps), context)
		result = apply_changes(self.pane, plan) if plan.steps else ApplyChangesResult()
		_show_apply_issues(plan, result)

	def _other_folder(self) -> str | None:
		pane = get_opposite_pane(self.pane)
		if pane is self.pane:
			return None
		url = pane.get_path()
		return url if is_file_url(url) else None


class _WaitForDescribedChanges(Task):
	"""Poll one answer while allowing the user to cancel."""

	def __init__(self, client: FmanApiClient, request_id: int) -> None:
		super().__init__('Asking the AI')
		self._client = client
		self._request_id = request_id
		self.result: DescribedChanges | None = None
		self.error: FmanApiError | None = None

	def __call__(self) -> None:
		deadline = monotonic() + _POLL_TIMEOUT_SECONDS
		try:
			while monotonic() < deadline:
				self.check_canceled()
				answer = self._client.get_described_changes(self._request_id)
				self.check_canceled()
				remaining = deadline - monotonic()
				if remaining <= 0:
					break
				if answer is not None:
					self.result = answer
					return
				sleep(min(_POLL_INTERVAL_SECONDS, remaining))
			self.check_canceled()
			self.error = FmanApiError(_POLL_TIMEOUT_MESSAGE)
		except Task.Canceled:
			return
		except FmanApiError as error:
			self.error = error


def _wait_for_changes(
	client: FmanApiClient, request_id: int
) -> DescribedChanges | None:
	task = _WaitForDescribedChanges(client, request_id)
	submit_task(task)
	if task.error is not None:
		raise task.error
	return task.result


def _folder_name(url: str) -> str:
	return basename(url) or 'Filesystem root'


def _describe_item(url: str) -> DescribedItem:
	directory = is_dir(url)
	size = None if directory else _query_optional(url, 'size_bytes')
	modified = _query_optional(url, 'modified_datetime')
	return DescribedItem(
		basename(url), directory, size,
		modified.strftime(_TIME_FORMAT) if modified is not None else None,
	)


def _query_optional(url: str, field: str) -> Any:
	try:
		return query(url, field)
	except (OSError, OverflowError, ValueError):
		return None


def _show_error_status(message: str) -> None:
	# The status label auto-detects rich text and opens external links.
	if '<' in message:
		message = '<span>' + escape(message) + '</span>'
	show_status_message(message)


def _show_apply_issues(plan: ChangePlan, result: ApplyChangesResult) -> None:
	lines = [
		f'Skipped {format_change_operation(step.operation)} ({step.reason})'
		for step in plan.skipped
	]
	if result.canceled:
		lines.append('Applying file changes was canceled.')
	if result.error is not None:
		if result.failed_step is not None:
			operation = format_change_operation(result.failed_step.operation)
			lines.append(f'Failed {operation} ({result.error})')
		else:
			lines.append(f'Could not finish applying file changes ({result.error})')
	lines.extend(
		f'Did not run {format_change_operation(step.operation)}'
		for step in result.unrun_steps
	)
	lines.extend(result.rollback_failures)
	if warning := result.temporary_name_warning:
		lines.append(warning)
	if lines:
		# QMessageBox detects rich text by default. Only our line breaks are markup.
		show_alert('<p>' + '<br>\n'.join(escape(line) for line in lines) + '</p>')
