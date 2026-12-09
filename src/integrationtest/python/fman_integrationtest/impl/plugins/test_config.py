from fman import PLATFORM
from fman.impl.plugins.config import load_json, write_differential_json, Config
from fman_integrationtest import get_resource
from os.path import join, exists
from shutil import rmtree, copy
from tempfile import mkdtemp
from unittest import TestCase
from unittest.mock import patch

import json

class ConfigTest(TestCase):
	def test_malformed_visited_paths_is_backed_up_and_other_layers_load(self):
		json_name = 'Visited Paths.json'
		corrupt = '{ broken json'
		self._write(json_name, corrupt, self._dir_1)
		self._write(json_name, '{"paths": ["valid"]}', self._dir_2)
		config = Config(PLATFORM)
		config.add_dir(self._dir_1)
		config.add_dir(self._dir_2)
		self.assertEqual({'paths': ['valid']}, config.load_json(json_name))
		with open(join(self._dir_1, json_name + '.bak')) as f:
			self.assertEqual(corrupt, f.read())
		self.assertFalse(exists(join(self._dir_1, json_name)))
	def test_malformed_visited_paths_uses_and_caches_default(self):
		json_name = 'Visited Paths.json'
		corrupt = 'not json'
		self._write(json_name, corrupt, self._dir_1)
		config = Config(PLATFORM)
		config.add_dir(self._dir_1)
		default = []
		self.assertIs(default, config.load_json(json_name, default))
		self.assertIs(default, config.load_json(json_name, []))
		with open(join(self._dir_1, json_name + '.bak')) as f:
			self.assertEqual(corrupt, f.read())
	def test_malformed_visited_paths_does_not_overwrite_backup(self):
		json_name = 'Visited Paths.json'
		corrupt = 'new corrupt data'
		backup = join(self._dir_1, json_name + '.bak')
		with open(backup, 'w') as f:
			f.write('previous backup')
		self._write(json_name, corrupt, self._dir_1)
		config = Config(PLATFORM)
		config.add_dir(self._dir_1)
		self.assertEqual([], config.load_json(json_name, []))
		with open(backup) as f:
			self.assertEqual('previous backup', f.read())
		with open(backup + '.1') as f:
			self.assertEqual(corrupt, f.read())
	def test_visited_paths_backup_failure_keeps_original_and_raises(self):
		json_name = 'Visited Paths.json'
		corrupt = 'unrecoverable'
		path = self._write(json_name, corrupt, self._dir_1)
		config = Config(PLATFORM)
		config.add_dir(self._dir_1)
		with patch(
			'fman.impl.plugins.config.link',
			side_effect=OSError('backup failed'),
		):
			with self.assertRaisesRegex(OSError, 'backup failed'):
				config.load_json(json_name, [])
		with open(path) as f:
			self.assertEqual(corrupt, f.read())
	def test_malformed_other_setting_still_raises(self):
		json_name = 'Settings.json'
		corrupt = 'not json'
		path = self._write(json_name, corrupt, self._dir_1)
		config = Config(PLATFORM)
		config.add_dir(self._dir_1)
		with self.assertRaises(json.JSONDecodeError):
			config.load_json(json_name, {})
		with open(path) as f:
			self.assertEqual(corrupt, f.read())
	def test_add_dir(self):
		self._config.add_dir(self._dir_1)
		self.assertEqual([1], self._config.load_json('Test.json'))
	def test_add_dir_updates_existing(self):
		self._config.add_dir(self._dir_1)
		value = self._config.load_json('Test.json')
		self.assertEqual([1], value)
		self._config.add_dir(self._dir_2)
		self.assertIs(value, self._config.load_json('Test.json'))
		self.assertEqual([2, 1], value)
	def test_remove_add_dir(self):
		self._config.add_dir(self._dir_1)
		self.assertEqual([1], self._config.load_json('Test.json'))
		self._config.remove_dir(self._dir_1)
		self.assertIsNone(self._config.load_json('Test.json'))
		self._config.add_dir(self._dir_2)
		self.assertEqual([2], self._config.load_json('Test.json'))
	def test_save_on_quit_nonexistent(self):
		value = self._config.load_json(
			'Nonexistent.json', default=[], save_on_quit=True
		)
		value.append(3)
		self._config.add_dir(self._dir_1)
		self._config.on_quit()
		config = Config(PLATFORM)
		config.add_dir(self._dir_1)
		self.assertEqual(value, config.load_json('Nonexistent.json'))
	def test_save_json_with_new_base_keys(self):
		json_name = 'Settings.json'
		with open(join(self._dir_1, json_name), 'w') as f:
			json.dump({'terminal': {'args': ['cmd']}}, f)
		self._config.add_dir(self._dir_1)
		self._config.add_dir(self._dir_2)
		value = self._config.load_json(json_name)
		with open(join(self._dir_1, json_name), 'w') as f:
			json.dump({'terminal': {'args': ['cmd'], 'new_console': True}}, f)
		value['pane_font_size'] = 16
		self._config.save_json(json_name, value)
		self.assertEqual(
			{'terminal': {'args': ['cmd'], 'new_console': True}, 'pane_font_size': 16},
			value
		)
		self.assertIs(value, self._config.load_json(json_name))
		with open(self._config.locate(json_name)[-1], 'r') as f:
			self.assertEqual({'pane_font_size': 16}, json.load(f))
	def setUp(self):
		super().setUp()
		self._dir_1 = mkdtemp()
		copy(get_resource('ConfigTest/1/Test.json'), self._dir_1)
		self._dir_2 = mkdtemp()
		copy(get_resource('ConfigTest/2/Test.json'), self._dir_2)
		self._config = Config(PLATFORM)
	def _write(self, name, contents, directory):
		path = join(directory, name)
		with open(path, 'w') as f:
			f.write(contents)
		return path
	def tearDown(self):
		rmtree(self._dir_1)
		rmtree(self._dir_2)
		super().tearDown()

class LoadJsonTest(TestCase):
	def test_nonexistent_file(self):
		self.assertIsNone(load_json(['non-existent']))
	def test_dict(self):
		d = {'a': 1, 'b': 1}
		json_path = self._save_to_json(d)
		self.assertEqual(d, load_json([json_path]))
	def test_dict_multiple_files(self):
		d1 = {'a': 1, 'b': 1}
		d2 = {'b': 2, 'c': 2}
		json1 = self._save_to_json(d1)
		json2 = self._save_to_json(d2)
		self.assertEqual({'a': 1, 'b': 2, 'c': 2}, load_json([json1, json2]))
	def test_nested_dict_multiple_files(self):
		d1 = {'archive_handlers': {'.zip': 'zip://', '.tar': 'tar://'}}
		d2 = {'archive_handlers': {'.crx': 'crx://', '.tar': 'tar2://'}}
		json1 = self._save_to_json(d1)
		json2 = self._save_to_json(d2)
		self.assertEqual(
			{
				'archive_handlers': {
					'.zip': 'zip://', '.tar': 'tar2://', '.crx': 'crx://'
				}
			},
			load_json([json1, json2])
		)
	def test_nested_list_multiple_files(self):
		d1 = {'editor': {'args': ['vim', '{file}']}}
		d2 = {'editor': {'args': ['emacs', '{file}']}}
		json1 = self._save_to_json(d1)
		json2 = self._save_to_json(d2)
		self.assertEqual(d2, load_json([json1, json2]))
	def test_list(self):
		values = [1, 2]
		json_path = self._save_to_json(values)
		self.assertEqual(values, load_json([json_path]))
	def test_list_multiple_files(self):
		l1 = [1, 2]
		l2 = [3]
		json1 = self._save_to_json(l1)
		json2 = self._save_to_json(l2)
		self.assertEqual(l2 + l1, load_json([json1, json2]))
	def test_string(self):
		string = 'test'
		json_path = self._save_to_json(string)
		self.assertEqual(string, load_json([json_path]))
	def test_string_multiple_files(self):
		s1 = 'test1'
		s2 = 'test2'
		json1 = self._save_to_json(s1)
		json2 = self._save_to_json(s2)
		self.assertEqual(s2, load_json([json2, json1]))
	def test_multiple_files_first_does_not_exist(self):
		value = {'a': 1}
		json_path = self._save_to_json(value)
		self.assertEqual(value, load_json(['non-existent', json_path]))
	def setUp(self):
		self.temp_dir = mkdtemp()
		self.num_files = 0
	def tearDown(self):
		rmtree(self.temp_dir)
	def _save_to_json(self, value):
		json_path = join(self.temp_dir, '%d.json' % self.num_files)
		with open(json_path, 'w') as f:
			json.dump(value, f)
		self.num_files += 1
		return json_path

class WriteDifferentialJsonTest(TestCase):
	def test_dict(self):
		self._check_write({'a': 1})
	def test_pretty_nested_values_and_unicode(self):
		self._check_write({
			'title': 'caf\u00e9',
			'items': [{'enabled': True, 'values': [1, None]}, {}]
		})
	def test_list(self):
		self._check_write([1, 2])
	def test_string(self):
		self._check_write("hello!")
	def test_int(self):
		self._check_write(3)
	def test_bool(self):
		self._check_write(True)
	def test_float(self):
		self._check_write(4.5)
	def test_overwrite_dict_value(self):
		d = {'a': 1, 'b': 1}
		with open(self._json_file(), 'w') as f:
			json.dump(d, f)
		d['b'] = 2
		d['c'] = 3
		self._check_write(d)
	def test_dict_incremental_update(self):
		d = {'a': 1, 'b': 1}
		with open(self._json_file(0), 'w') as f:
			json.dump(d, f)
		d['b'] = 2
		d['c'] = 3
		write_differential_json(d, [self._json_file(0)], self._json_file(1))
		with open(self._json_file(1), 'r') as f:
			self.assertEqual({'b': 2, 'c': 3}, json.load(f))
		with open(self._json_file(1), 'r') as f:
			self.assertEqual(json.dumps({'b': 2, 'c': 3}, indent=2) + '\n', f.read())
	def test_extend_list(self):
		write_differential_json([1, 2], [], self._json_file())
		self._check_write([1, 2, 3])
	def test_update_list(self):
		json1 = self._json_file(0)
		json2 = self._json_file(1)
		with open(json1, 'w') as f:
			json.dump([2, 3], f)
		with open(json2, 'w') as f:
			json.dump([1], f)
		write_differential_json([0, 1, 2, 3], [json1], json2)
		with open(json2, 'r') as f:
			self.assertEqual([0, 1], json.load(f))
		with open(json2, 'r') as f:
			self.assertEqual(json.dumps([0, 1], indent=2) + '\n', f.read())
	def test_type_change_raises(self):
		write_differential_json(1, [], self._json_file())
		with self.assertRaises(ValueError):
			write_differential_json({'x': 1}, [], self._json_file())
	def test_update_unmodifiable_list_parts_raises(self):
		json1 = self._json_file(0)
		json2 = self._json_file(1)
		with open(json1, 'w') as f:
			json.dump([1], f)
		with open(json2, 'w') as f:
			json.dump([2], f)
		with self.assertRaises(ValueError):
			write_differential_json(json1, [], json2)
	def test_no_change(self):
		json1 = self._json_file(0)
		values = [0, 1]
		with open(json1, 'w') as f:
			json.dump(values, f)
		json2 = self._json_file(1)
		write_differential_json(values, [json1], json2)
		self.assertFalse(exists(json2))
	def test_unchanged_compact_file_is_not_reformatted(self):
		value = {'items': [1, 2]}
		compact = json.dumps(value)
		with open(self._json_file(), 'w') as f:
			f.write(compact)
		with patch('fman.impl.plugins.config.replace') as replace:
			write_differential_json(value, [], self._json_file())
		replace.assert_not_called()
		with open(self._json_file(), 'r') as f:
			self.assertEqual(compact, f.read())
	def test_delete_dict_key_same_file_ok(self):
		json1 = self._json_file(0)
		json2 = self._json_file(1)
		write_differential_json({'a': 1}, [], json1)
		write_differential_json({'a': 1, 'b': 2}, [json1], json2)
		write_differential_json({'a': 1}, [json1], json2)
	def test_delete_dict_key_different_file_raises(self):
		json1 = self._json_file(0)
		json2 = self._json_file(1)
		write_differential_json({'a': 1}, [], json1)
		write_differential_json({'a': 1, 'b': 2}, [json1], json2)
		with self.assertRaises(ValueError):
			write_differential_json({'b': 2}, [json1], json2)
	def test_nested_dict_incremental_update(self):
		json1 = self._json_file(0)
		json2 = self._json_file(1)
		with open(json1, 'w') as f:
			json.dump({'a': {'x': 1, 'y': 1}}, f)
		write_differential_json({'a': {'x': 1, 'y': 2, 'z': 3}}, [json1], json2)
		with open(json2, 'r') as f:
			self.assertEqual({'a': {'y': 2, 'z': 3}}, json.load(f))
		with open(json2, 'r') as f:
			self.assertEqual(
				json.dumps({'a': {'y': 2, 'z': 3}}, indent=2) + '\n', f.read()
			)
		self.assertEqual(
			{'a': {'x': 1, 'y': 2, 'z': 3}}, load_json([json1, json2])
		)
	def test_delete_nested_dict_key_same_file_ok(self):
		json1 = self._json_file(0)
		json2 = self._json_file(1)
		write_differential_json({'a': {'x': 1}}, [], json1)
		write_differential_json({'a': {'x': 1, 'y': 2}}, [json1], json2)
		write_differential_json({'a': {'x': 1}}, [json1], json2)
		self.assertEqual({'a': {'x': 1}}, load_json([json1, json2]))
	def test_delete_nested_dict_key_different_file_raises(self):
		json1 = self._json_file(0)
		json2 = self._json_file(1)
		write_differential_json({'a': {'x': 1}}, [], json1)
		write_differential_json({'a': {'x': 1, 'y': 2}}, [json1], json2)
		with self.assertRaises(ValueError):
			write_differential_json({'a': {'y': 2}}, [json1], json2)
	def setUp(self):
		self.temp_dir = mkdtemp()
	def tearDown(self):
		rmtree(self.temp_dir)
	def _check_write(self, obj):
		write_differential_json(obj, [], self._json_file())
		self.assertEqual(obj, load_json([self._json_file()]))
		with open(self._json_file(), 'r') as f:
			self.assertEqual(json.dumps(obj, indent=2) + '\n', f.read())
	def _json_file(self, i=0):
		return join(self.temp_dir, '%d.json' % i)
