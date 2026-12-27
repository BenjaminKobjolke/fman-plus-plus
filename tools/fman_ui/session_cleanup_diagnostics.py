"""Publish safe cleanup diagnostics and keep retryable session metadata."""

import os
from pathlib import Path

from atomic_files import write_json_atomic
from cleanup_stages import CleanupResult, CleanupStage, CleanupStageError
from session_folder import is_linked_session_folder


CLEANUP_WINERROR = 'cleanup_winerror'


def _stage_fields(result: CleanupResult) -> dict[str, object]:
	fields: dict[str, object] = {'cleanup_stage': result.stage,
		'cleanup_elapsed_seconds': result.elapsed_seconds}
	if result.winerror is not None:
		fields[CLEANUP_WINERROR] = result.winerror
	return fields


def cleanup_error_response(error: CleanupStageError) -> dict:
	result = error.result
	return {'error': str(error), **_stage_fields(result),
		'recycle_bin_entries_removed': result.removed_entries}


def cleanup_session_fields(session_id: str, result: CleanupResult) -> dict[str, object]:
	"""Public diagnostics for a validated session ID, without machine-local paths."""
	driver = r'tools\fman_ui.bat' if os.name == 'nt' else 'tools/fman_ui.sh'
	return {**_stage_fields(result),
		'recycle_bin_entries_removed': result.removed_entries,
		'retry_command': f'{driver} close --session {session_id}'}


def save_cleanup_failure(session_file: Path, session: dict,
		error: CleanupStageError) -> None:
	# A directory worker may already have deleted the metadata or the entire root.
	result = error.result
	root = session_file.parent
	metadata = dict(session)
	metadata.setdefault('session_id', root.name)
	metadata.setdefault('profile', str(root / 'profile'))
	metadata.pop(CLEANUP_WINERROR, None)
	metadata.update({
		'cleanup_error': str(error), **_stage_fields(result),
		'cleanup_recycle_bin_entries_removed': result.removed_entries,
	})
	if result.stage is CleanupStage.VIRTUAL_PHONE:
		metadata['virtual_phone_cleanup_error'] = str(error)
	try:
		if is_linked_session_folder(root):
			raise OSError('Session directory became a link during cleanup.')
		write_json_atomic(session_file, metadata)
	except OSError:
		raise CleanupStageError(result,
			f'{error.detail} and could not save retry metadata',
			worker_stopped=error.worker_stopped) from error
	error.retry_record_saved = True
