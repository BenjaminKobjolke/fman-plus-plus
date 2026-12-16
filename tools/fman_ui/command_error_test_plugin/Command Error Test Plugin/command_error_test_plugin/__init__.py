"""Deliberately raise a synthetic error only in the opted-in UI test profile."""

import os
from pathlib import Path

from fman import ApplicationCommand, DATA_DIRECTORY
from fman.impl.ui_command_error_names import (
	FIXTURE_MARKER, RECORDING_ERROR_MARKER,
)


class UiCommandErrorFixture(ApplicationCommand):
	def __call__(self):
		marker = os.environ.get(FIXTURE_MARKER)
		if marker is None or Path(marker).resolve() != Path(DATA_DIRECTORY).resolve():
			raise RuntimeError('Command-error fixture is not enabled for this profile.')
		raise RuntimeError(
			RECORDING_ERROR_MARKER + ' synthetic failure; '
			'token=fake_fixture_token_20503; '
			'email=fixture-report@example.invalid')
