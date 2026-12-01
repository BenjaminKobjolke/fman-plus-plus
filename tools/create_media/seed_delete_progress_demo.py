"""Seed demo 36 with separate, disposable trash and delete selections."""

import sys
from pathlib import Path

FOLDER_NAME = 'delete-progress'
FILE_COUNT = 4000
FILE_CONTENT = b'x' * 1024
ACTIONS = ('01-trash', '02-permanent')


def seed(left: Path) -> None:
	for action in ACTIONS:
		folder = left / FOLDER_NAME / action
		folder.mkdir(parents=True, exist_ok=True)
		for index in range(FILE_COUNT):
			path = folder / f'{action}_{index:05d}.txt'
			path.write_bytes(FILE_CONTENT)


if __name__ == '__main__':
	if len(sys.argv) != 2:
		sys.exit('usage: seed_delete_progress_demo.py <left-folder>')
	seed(Path(sys.argv[1]))
