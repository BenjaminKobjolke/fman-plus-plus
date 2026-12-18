"""Atomic text and JSON file publication helpers."""

import json
import os
from pathlib import Path
import tempfile


def write_text_atomic(path: Path, text: str) -> None:
	path = Path(path)
	path.parent.mkdir(parents=True, exist_ok=True)
	temporary_path = None
	try:
		with tempfile.NamedTemporaryFile(
			mode='w', encoding='utf-8', newline='\n', dir=path.parent,
			prefix='.%s.' % path.name, delete=False,
		) as temporary:
			temporary_path = Path(temporary.name)
			temporary.write(text)
		os.replace(temporary_path, path)
	finally:
		if temporary_path is not None:
			try:
				temporary_path.unlink(missing_ok=True)
			except OSError:
				pass


def write_json_atomic(path: Path, data: object) -> None:
	write_text_atomic(path, json.dumps(data, indent=2) + '\n')
