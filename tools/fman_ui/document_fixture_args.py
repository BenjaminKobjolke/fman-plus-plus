"""Arguments for the desktop driver's disposable document fixtures."""

from argparse import Action, ArgumentError, ArgumentParser, Namespace
from collections.abc import Callable

from document_fixture_models import MAX_DOCUMENT_PDFS

_FIXTURE_FLAG = '--document-fixtures'
_PDF_COUNT_FLAG = '--document-pdfs'
DOCUMENT_OPEN_RECEIPTS = 'document-open-receipts'


class _ExplicitSession(Action):
	def __call__(
		self, parser: ArgumentParser, namespace: Namespace,
		values: str, option_string: str | None = None,
	) -> None:
		if getattr(namespace, self.dest) is not None:
			raise ArgumentError(self, '--session may only be specified once')
		setattr(namespace, self.dest, values)


def add_document_fixture_args(
	launch: ArgumentParser,
	bounded_int_range: Callable[[int, int], Callable[[str], int]],
	add_parser: Callable[..., ArgumentParser],
) -> None:
	launch.add_argument(_FIXTURE_FLAG, action='store_true',
		help='create Office and PDF samples and a private document receiver')
	launch.add_argument(_PDF_COUNT_FLAG, metavar='N', default=0,
		type=bounded_int_range(0, MAX_DOCUMENT_PDFS),
		help=f'number of additional sample PDFs (max {MAX_DOCUMENT_PDFS})')
	receipts = add_parser(DOCUMENT_OPEN_RECEIPTS,
		help='read the saved document opening receipts for one session')
	receipts.add_argument('--session', required=True, action=_ExplicitSession,
		help='session_id from the document fixture launch result')


def validate_document_fixture_args(args: Namespace) -> None:
	if not getattr(args, 'document_fixtures', False):
		if getattr(args, 'document_pdfs', 0) > 0:
			raise ValueError(f'{_PDF_COUNT_FLAG} requires {_FIXTURE_FLAG}.')
		return
	conflicts = {
		'--left': args.left is not None,
		'--mapped-drive': getattr(args, 'mapped_drive', False),
		'--first-start': getattr(args, 'first_start', False),
		'--demo': getattr(args, 'demo', None) is not None,
	}
	for flag, enabled in conflicts.items():
		if enabled:
			raise ValueError(f'{_FIXTURE_FLAG} cannot be combined with {flag}.')
