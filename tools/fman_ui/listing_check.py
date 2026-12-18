"""Poll compact pane listing snapshots until an expected folder is ready."""

from dataclasses import asdict, dataclass
import ntpath
import posixpath
import time
from typing import Callable
from urllib.error import URLError
from urllib.parse import unquote, urlsplit

from session_api import DEFAULT_REQUEST_TIMEOUT


LISTING_PATH = '/v1/listing'
POLL_INTERVAL_MS = 250
MAX_SAMPLES = 5
MAX_REQUEST_ERROR_LENGTH = 200


@dataclass(frozen=True)
class ListingSnapshot:
	path: str
	row_count: int
	samples: tuple[str, ...]

	@classmethod
	def from_response(cls, response: object) -> 'ListingSnapshot':
		if not isinstance(response, dict):
			raise ValueError('The listing endpoint returned a malformed snapshot.')
		path = response.get('path')
		row_count = response.get('row_count')
		samples = response.get('samples')
		if not isinstance(path, str) or not path or \
			not _is_int(row_count) or row_count < 0 or \
			not isinstance(samples, list) or len(samples) > MAX_SAMPLES or \
			any(not isinstance(sample, str) for sample in samples):
			raise ValueError('The listing endpoint returned a malformed snapshot.')
		return cls(path, row_count, tuple(samples))


@dataclass(frozen=True)
class ListingCheckResult:
	ready: bool
	expected_path: str
	expected_count: int
	path: str | None
	row_count: int | None
	samples: tuple[str, ...]
	elapsed_ms: int
	timeout_reason: str | None
	last_request_error: str | None

	def to_dict(self) -> dict:
		return {
			**asdict(self), 'samples': list(self.samples),
		}


def run_listing_check(*, pane: int, expected_path: str, expected_count: int,
		wait_ms: int, api: Callable, monotonic: Callable[[], float] | None = None,
		sleep: Callable[[float], None] | None = None,
		session: dict | None = None) -> ListingCheckResult:
	if not _is_int(pane) or pane < 0:
		raise ValueError('--pane must be nonnegative.')
	if not isinstance(expected_path, str) or not expected_path.strip():
		raise ValueError('--path must not be empty.')
	if not _is_int(expected_count) or expected_count < 0:
		raise ValueError('--count must be nonnegative.')
	if not _is_int(wait_ms) or not 0 <= wait_ms <= 600000:
		raise ValueError('--wait must be between 0 and 600000 ms.')
	monotonic = monotonic or time.monotonic
	sleep = sleep or time.sleep
	started = monotonic()
	deadline = started + wait_ms / 1000
	observed = None
	last_request_error = None
	first_attempt = True
	while True:
		remaining = deadline - monotonic()
		if not first_attempt and remaining <= 0:
			return _timed_out_result(
				expected_path, expected_count, started, monotonic,
				observed, last_request_error)
		request_timeout = DEFAULT_REQUEST_TIMEOUT
		if wait_ms > 0:
			request_timeout = min(request_timeout, max(remaining, 0.000001))
		first_attempt = False
		try:
			response = api(
				session, 'GET', '%s?pane=%d' % (LISTING_PATH, pane),
				timeout=request_timeout)
		except (TimeoutError, URLError) as error:
			if not _is_request_timeout(error):
				raise
			last_request_error = _timeout_message(error)
			if wait_ms == 0 or deadline - monotonic() <= 0:
				return _timed_out_result(
					expected_path, expected_count, started, monotonic,
					observed, last_request_error)
			remaining = deadline - monotonic()
			sleep(min(POLL_INTERVAL_MS / 1000, remaining))
			continue
		observed = ListingSnapshot.from_response(response)
		last_request_error = None
		elapsed_ms = max(0, round((monotonic() - started) * 1000))
		ready = _same_path(observed.path, expected_path) and \
			observed.row_count == expected_count
		if wait_ms == 0 or monotonic() <= deadline:
			if ready:
				return ListingCheckResult(
					True, expected_path, expected_count, observed.path,
					observed.row_count, observed.samples, elapsed_ms, None, None)
		remaining = deadline - monotonic()
		if remaining <= 0:
			return _timed_out_result(
				expected_path, expected_count, started, monotonic,
				observed, last_request_error)
		sleep(min(POLL_INTERVAL_MS / 1000, remaining))


def _timed_out_result(expected_path, expected_count, started, monotonic,
		observed, last_request_error):
	return ListingCheckResult(
		False, expected_path, expected_count,
		observed.path if observed else None,
		observed.row_count if observed else None,
		observed.samples if observed else (),
		max(0, round((monotonic() - started) * 1000)), 'timed_out',
		last_request_error)


def _is_request_timeout(error):
	return isinstance(error, TimeoutError) or (
		isinstance(error, URLError) and isinstance(error.reason, TimeoutError))


def _timeout_message(error):
	if isinstance(error, URLError):
		error = error.reason
	message = str(error).strip() or type(error).__name__
	return message[:MAX_REQUEST_ERROR_LENGTH]


def _same_path(observed: str, expected: str) -> bool:
	return _canonical_path(observed) == _canonical_path(expected)


def _canonical_path(value: str) -> tuple[str, str]:
	if ntpath.splitdrive(value)[0]:
		return 'file', ntpath.normcase(ntpath.normpath(value))
	parsed = urlsplit(value)
	if parsed.scheme.casefold() == 'file':
		# Decoded by hand, not with url2pathname: that one depends on the OS
		# the driver runs on, and the panes' URLs are compared the same way
		# on every OS as the plain paths below.
		path = unquote(parsed.path)
		netloc = '' if parsed.netloc.casefold() == 'localhost' \
			else parsed.netloc
		if len(netloc) == 2 and netloc[1] == ':':
			path = netloc + path
		elif netloc:
			return 'file', ntpath.normcase('\\\\' + netloc + ntpath.normpath(path))
		if len(path) > 2 and path[0] == '/' and path[2] == ':':
			path = path[1:]
		return _canonical_path(path)
	if parsed.scheme:
		return parsed.scheme.casefold(), posixpath.normpath(
			'//' + parsed.netloc.casefold() + '/' + unquote(parsed.path))
	return 'file', posixpath.normpath(value).casefold()


def _is_int(value: object) -> bool:
	return isinstance(value, int) and not isinstance(value, bool)
