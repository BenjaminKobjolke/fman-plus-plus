"""Deep fixture options and file generation for the desktop UI driver."""

from argparse import ArgumentParser
from pathlib import Path


MAX_DEEP_FILES_PER_PARENT = 40000
_FILE_NAME = 'file_{index:05d}.txt'


def add_deep_fixture_args(launch: ArgumentParser) -> None:
	launch.add_argument('--deep', type=int, default=0,
		help=("number of sibling folders per level in the left fixture's "
			"deep folder tree"))
	launch.add_argument('--deep-files', type=int, default=0, metavar='N',
		help=(f"empty files per parent in the --deep fixture "
			f"(max {MAX_DEEP_FILES_PER_PARENT}, default 0)"))


def validate_deep_file_count(files_per_parent: int, sibling_count: int) -> None:
	if type(files_per_parent) is not int or not (
		0 <= files_per_parent <= MAX_DEEP_FILES_PER_PARENT
	):
		raise ValueError(
			'--deep-files must be an integer between 0 and '
			f'{MAX_DEEP_FILES_PER_PARENT}.')
	if files_per_parent and sibling_count <= 0:
		raise ValueError('--deep-files requires a positive --deep count.')


def populate_deep_parent(parent: Path, files_per_parent: int) -> None:
	"""Write the requested files after the deep fixture has been validated."""
	for index in range(files_per_parent):
		(parent / _FILE_NAME.format(index=index)).write_bytes(b'')
