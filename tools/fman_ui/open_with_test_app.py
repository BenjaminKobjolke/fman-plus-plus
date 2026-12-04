"""Read only the driver's mapped fixture and leave a receipt in its session."""

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

from fixtures import (
	MAPPED_DRIVE_CONTENT, MAPPED_DRIVE_FILE, MAPPED_DRIVE_RECEIPT,
)
from session_reaper import SESSION_FILE


def _same_path(left, right):
	return os.path.normcase(os.path.abspath(os.fspath(left))) == \
		os.path.normcase(os.path.abspath(os.fspath(right)))


def read_fixture(requested_file, expected_file, session_root):
	requested = Path(requested_file)
	expected = Path(expected_file)
	root = Path(session_root)
	if requested.name.casefold() != MAPPED_DRIVE_FILE.casefold() or \
			not _same_path(requested, expected):
		raise ValueError('The test app accepts only the expected fixture file.')
	if not root.is_dir():
		raise ValueError('The test app requires an existing session root.')
	root = root.resolve(strict=True)
	try:
		session = json.loads((root / SESSION_FILE).read_text(encoding='utf-8'))
		profile_root = Path(session['profile']).resolve(strict=True).parent
		fixture_root = Path(session['mapped_drive']['path']).resolve(strict=True)
		session_file = session['mapped_drive_file']
	except (KeyError, OSError, TypeError, ValueError) as error:
		raise ValueError(
			'The test app requires its session mapped fixture.') from error
	if profile_root != root or not fixture_root.is_relative_to(root) or \
			not _same_path(session_file, expected):
		raise ValueError('The test app requires its session mapped fixture.')
	try:
		resolved_requested = requested.resolve(strict=True)
		fixture_file = (fixture_root / MAPPED_DRIVE_FILE).resolve(strict=True)
	except OSError as error:
		raise ValueError(
			'The test app requires its session mapped fixture.') from error
	if resolved_requested != fixture_file:
		raise ValueError('The test app requires its session mapped fixture.')
	file_stat = resolved_requested.lstat()
	if resolved_requested.is_symlink() or \
			getattr(file_stat, 'st_file_attributes', 0) & 0x400:
		raise ValueError('The test app refuses linked fixture files.')
	content = resolved_requested.read_text(encoding='utf-8')
	if content != MAPPED_DRIVE_CONTENT:
		raise ValueError('The mapped-drive fixture content did not match.')
	receipt = {
		'file': requested.name,
		'path': os.path.abspath(os.fspath(resolved_requested)),
		'content': content,
	}
	with tempfile.NamedTemporaryFile(
		mode='w', encoding='utf-8', dir=root, prefix='.open_with_receipt.',
		delete=False,
	) as temporary:
		json.dump(receipt, temporary, indent=2)
		temporary_path = Path(temporary.name)
	try:
		os.replace(temporary_path, root / MAPPED_DRIVE_RECEIPT)
	finally:
		temporary_path.unlink(missing_ok=True)
	return receipt


def main(argv=None):
	parser = argparse.ArgumentParser()
	parser.add_argument('--expected-file', required=True)
	parser.add_argument('--session-root', required=True)
	parser.add_argument('requested_file')
	args = parser.parse_args(argv)
	try:
		read_fixture(args.requested_file, args.expected_file, args.session_root)
		return 0
	except (OSError, ValueError) as error:
		print(str(error), file=sys.stderr)
		return 1


if __name__ == '__main__':
	sys.exit(main())
