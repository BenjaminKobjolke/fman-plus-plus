"""Wait for fman's status message after a theme file was saved.

fman's theme watcher shows `Theme '<name>' reloaded.` or
`Theme '<name>' not reloaded: <error>` in the status bar. The automation
API's `/v1/links` readout returns that status history, so `editor-file` can
wait for the message instead of sleeping for a fixed time.
"""

from dataclasses import dataclass
import re
import time

THEME_RELOAD_PATTERN = re.compile(r"^Theme '.*' (reloaded\.|not reloaded: )")
_POLL_SECONDS = 0.1


@dataclass(frozen=True)
class ThemeReload:
	ok: bool
	text: str
	elapsed_ms: int


def status_texts(session: dict, api) -> list[str]:
	links = api(session, 'GET', '/v1/links')
	return [message['text'] for message in links['status_messages']]


def wait_for_theme_reload(
	session: dict, api, before: list[str], wait_ms: int,
) -> ThemeReload | None:
	# shortcut: the status history keeps 20 entries, so 20 identical
	# reload messages in a row look unchanged; switch to a reload counter
	# in the automation API if a check ever saves that often.
	start = time.monotonic()
	deadline = start + wait_ms / 1000
	while True:
		texts = status_texts(session, api)
		if texts != before and texts:
			match = THEME_RELOAD_PATTERN.match(texts[-1])
			if match:
				return ThemeReload(
					ok=match.group(1) == 'reloaded.', text=texts[-1],
					elapsed_ms=round((time.monotonic() - start) * 1000))
		if time.monotonic() >= deadline:
			return None
		time.sleep(_POLL_SECONDS)
