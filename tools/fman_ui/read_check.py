"""The driver's `read-check`: open the mapped-drive fixture and confirm the receipt."""

import json
import ntpath
from pathlib import Path
import time

from guards import fence_roots, is_inside
from fixtures import (
	MAPPED_DRIVE_APP_NAME, MAPPED_DRIVE_CONTENT, MAPPED_DRIVE_FILE,
	MAPPED_DRIVE_RECEIPT,
)


def run_read_check(session, state, api):
	file_path = session.get('mapped_drive_file')
	if not isinstance(file_path, str):
		raise RuntimeError('Launch with --mapped-drive before running read-check.')
	file_url = Path(file_path).as_uri()
	if not is_inside(file_url, fence_roots(session)):
		raise RuntimeError('Mapped fixture file is outside the session fixture.')
	if not state['panes'] or not is_inside(
			state['panes'][0].get('path'), [session.get('mapped_drive_root')]):
		raise RuntimeError('The left pane must remain in the mapped fixture folder.')
	root = Path(session['profile']).parent.resolve()
	receipt_path = root / MAPPED_DRIVE_RECEIPT
	if receipt_path.parent != root:
		raise RuntimeError('The test app receipt must stay inside the session.')
	receipt_path.unlink(missing_ok=True)
	api(session, 'POST', '/v1/click', {
		'pane': 0, 'file': file_url, 'button': 'left', 'double': False,
	})
	api(session, 'POST', '/v1/command', {
		'name': 'OpenWith', 'args': {'app': MAPPED_DRIVE_APP_NAME}, 'pane': 0,
	})
	deadline = time.monotonic() + 8
	while time.monotonic() < deadline:
		if receipt_path.is_file():
			try:
				receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
			except (OSError, ValueError):
				receipt = None
			if isinstance(receipt, dict) and \
					isinstance(receipt.get('path'), str) and \
					receipt.get('file') == MAPPED_DRIVE_FILE and \
					receipt.get('content') == MAPPED_DRIVE_CONTENT and \
					ntpath.normcase(receipt.get('path', '')) == \
					ntpath.normcase(ntpath.abspath(file_path)):
				return {'ok': True, 'file': receipt['file'],
					'content': receipt['content']}
		time.sleep(.1)
	raise RuntimeError('The Open with test app did not confirm the mapped fixture.')
