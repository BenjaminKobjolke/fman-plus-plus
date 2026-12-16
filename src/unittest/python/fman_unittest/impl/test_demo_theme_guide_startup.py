import inspect
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from fman.impl.application_context import DevelopmentApplicationContext


class ThemeGuideDemoStartupTest(unittest.TestCase):
	def test_demo_startup_writes_guides_before_loading_plugins(self):
		source = inspect.getsource(DevelopmentApplicationContext._run_demo)
		guide_import = source.index('from fman import _write_theme_guide')
		guide_write = source.index('_write_theme_guide(self)', guide_import)
		plugin_load = source.index('self._load_plugins()', guide_write)
		self.assertLess(guide_import, guide_write)
		self.assertLess(guide_write, plugin_load)

	def test_invalid_demo_id_returns_before_writing_guides(self):
		with TemporaryDirectory() as directory:
			context = object.__new__(DevelopmentApplicationContext)
			context.__dict__['bundled_theme_dirs'] = []
			options = SimpleNamespace(demo=999, demo_texts={})
			with (
				patch('fman.impl.application_context.DATA_DIRECTORY', directory),
				patch('fman.impl.application_context.sys.argv', ['fman', '--automation-demo']),
				patch('automated_screenshot_connector.parse_demo_args', return_value=(
					options, [])),
				patch('fman.impl.application_context.list_themes', return_value=[]),
				patch('fman.impl.demo_scripts.get_script', return_value=None),
				patch.object(DevelopmentApplicationContext, '_load_plugins') as load_plugins,
			):
				self.assertEqual(DevelopmentApplicationContext._run_demo(context), 2)
			load_plugins.assert_not_called()
			self.assertFalse((Path(directory) / 'Themes').exists())


if __name__ == '__main__':
	unittest.main()
