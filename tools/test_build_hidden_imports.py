"""Check that the freeze bundles every library the shipped plugins import.

PyInstaller follows the app's own imports, but plugins are loaded from
Plugins/ at runtime, so a library only a plugin imports has to be listed in
hidden_imports. fbs concatenates base.json's list with the platform file's,
so a library listed only in windows.json is missing from the Mac app: pyte
was, and Core failed to load in the frozen macOS build.
"""

import ast
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / "src" / "build" / "settings"
PLUGINS = ROOT / "src" / "main" / "resources" / "base" / "Plugins"
APP = ROOT / "src" / "main" / "python"
PLATFORMS = ("windows", "mac")
FIRST_PARTY = {"core", "fman", "robocopy_plugin"}
# Imported only on the platform named, and bundled another way there.
PLATFORM_ONLY = {
	"adodbapi", "pythoncom", "pywintypes", "win32api", "win32com", "win32con",
	"win32gui", "win32netcon", "win32security", "win32wnet", "winerror",
	# Copied into the freeze by build_impl/windows.py and mac.py:
	"send2trash", "osxtrash",
	# Linux: the system's PyGObject.
	"gi",
}


def third_party_imports(root: Path) -> set[str]:
	names = set()
	for source in root.rglob("*.py"):
		if "tests" in source.parts or source.name.startswith("test"):
			continue
		for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
			if isinstance(node, ast.Import):
				names.update(alias.name.split(".")[0] for alias in node.names)
			elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
				names.add(node.module.split(".")[0])
	return names - set(sys.stdlib_module_names) - FIRST_PARTY


def hidden_imports(platform: str) -> set[str]:
	names = set()
	for name in ("base", platform):
		settings = json.loads((SETTINGS / (name + ".json")).read_text("utf-8"))
		names.update(item.split(".")[0] for item in settings.get("hidden_imports", []))
	return names


class PluginLibrariesAreFrozenTest(unittest.TestCase):
	def test_every_plugin_library_is_frozen_on_every_platform(self):
		needed = third_party_imports(PLUGINS) - third_party_imports(APP) - PLATFORM_ONLY
		self.assertIn("pyte", needed, "the plugin scan found no imports")
		for platform in PLATFORMS:
			with self.subTest(platform=platform):
				self.assertEqual(set(), needed - hidden_imports(platform))


if __name__ == "__main__":
	unittest.main()
