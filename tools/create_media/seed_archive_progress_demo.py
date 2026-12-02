"""Seed demo 39 with a repeatable, long-running archive extraction fixture."""

import sys
import zipfile
from pathlib import Path


ARCHIVE_NAME = '0-archive-progress.zip'
ARCHIVE_DIRECTORY = 'progress-fixture'
SAMPLE_ENTRY = f'{ARCHIVE_DIRECTORY}/dummy.mp4'
FILE_COUNT = 4000
FILE_SIZE = 64 * 1024


def seed(left: Path) -> None:
	left.mkdir(parents=True, exist_ok=True)
	project_root = Path(__file__).resolve().parents[2]
	sample = project_root / 'examples' / 'left_pane' / 'dummy.mp4'
	with zipfile.ZipFile(left / ARCHIVE_NAME, 'w', zipfile.ZIP_STORED) as archive:
		archive.writestr(f'{ARCHIVE_DIRECTORY}/', b'')
		# Keep extraction visible past ProgressDialog's one-second threshold.
		payload = b'x' * FILE_SIZE
		for index in range(FILE_COUNT):
			archive.writestr(
				f'{ARCHIVE_DIRECTORY}/file_{index:05d}.bin', payload,
			)
		archive.write(sample, SAMPLE_ENTRY)


if __name__ == '__main__':
	if len(sys.argv) != 2:
		sys.exit('usage: seed_archive_progress_demo.py <left-folder>')
	seed(Path(sys.argv[1]))
