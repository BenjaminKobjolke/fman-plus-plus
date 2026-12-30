"""The title of the command a thread runs, for dialogs that set none."""

from collections.abc import Iterator
from contextlib import contextmanager
from threading import local

_thread = local()

@contextmanager
def running_command(title: str) -> Iterator[None]:
	# Commands run other commands on the same thread, e.g. the palette does.
	previous = get_running_command_title()
	_thread.title = title
	try:
		yield
	finally:
		_thread.title = previous

def get_running_command_title() -> str:
	return getattr(_thread, 'title', '')
