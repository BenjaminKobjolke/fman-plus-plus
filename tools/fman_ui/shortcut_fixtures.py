"""Folder shortcut fixtures for the fman UI driver (Windows only).

`launch --shortcuts` writes a normal and an unreachable-network `.lnk` into the
generated left fixture before fman starts, so fman lists them on first load.
`fixture_files/shortcut_offline.lnk` was written once with
`_write_shortcut(..., OFFLINE_TARGET)`; regenerate it the same way if the target
changes.
"""

from dataclasses import dataclass
from pathlib import Path
import shutil

from fixtures import FIXTURE_FOLDER

LOCAL_SHORTCUT = 'shortcut_local.lnk'
OFFLINE_SHORTCUT = 'shortcut_offline.lnk'
# 192.0.2.0/24 is the RFC 5737 documentation range, never routed, so the share
# never answers.
OFFLINE_TARGET = r'\\192.0.2.1\offline\folder'
# Windows contacts a never-routed target for about 42 s while saving a shortcut,
# so the offline one is copied from a prebuilt file.
OFFLINE_TEMPLATE = Path(__file__).resolve().parent / 'fixture_files' / OFFLINE_SHORTCUT


@dataclass(frozen=True)
class ShortcutFixtures:
	local: Path
	offline: Path
	offline_target: str

	def to_dict(self) -> dict:
		return {
			'local': str(self.local), 'offline': str(self.offline),
			'offline_target': self.offline_target,
		}


def _write_shortcut(path: Path, target: 'str | Path') -> None:
	# Imported here so the driver still imports on macOS, which has no pywin32.
	from win32com.client import Dispatch
	shortcut = Dispatch('WScript.Shell').CreateShortcut(str(path))
	shortcut.TargetPath = str(target)
	shortcut.Save()


def make_shortcut_fixtures(left: Path) -> ShortcutFixtures:
	fixtures = ShortcutFixtures(
		left / LOCAL_SHORTCUT, left / OFFLINE_SHORTCUT, OFFLINE_TARGET)
	_write_shortcut(fixtures.local, left / FIXTURE_FOLDER)
	shutil.copyfile(OFFLINE_TEMPLATE, fixtures.offline)
	return fixtures
