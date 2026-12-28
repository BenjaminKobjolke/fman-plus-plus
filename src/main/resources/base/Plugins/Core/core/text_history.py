"""Store recent user-entered text in Core settings."""
from collections.abc import Sequence
from threading import Lock

from core.settings import SETTINGS_FILE, get_setting, save_setting


_HISTORY_LIMIT = 20
_HISTORY_LOCK = Lock()


def get_history(key: str) -> list[str]:
	history = get_setting(SETTINGS_FILE, key, [])
	if isinstance(history, list) and all(isinstance(item, str) for item in history):
		return history.copy()
	return []


def remember_text(key: str, text: str) -> None:
	text = text.strip()
	if not text:
		return
	with _HISTORY_LOCK:
		history = list(dict.fromkeys([text, *get_history(key)]))
		save_setting(SETTINGS_FILE, key, history[:_HISTORY_LIMIT])


def matching_history(history: Sequence[str], query: str) -> list[str]:
	terms = query.casefold().split()
	matches = []
	for text in history:
		searchable = text.casefold()
		if all(term in searchable for term in terms):
			matches.append(text)
	return matches
