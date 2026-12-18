from core.mac_architecture import mac_architecture
from unittest import TestCase
from unittest.mock import patch


class MacArchitectureTest(TestCase):
	def test_native_machines_name_themselves(self):
		for machine in ('arm64', 'x86_64'):
			with self.subTest(machine=machine), \
					patch('core.mac_architecture.machine', return_value=machine), \
					patch('core.mac_architecture._is_translated', return_value=False):
				self.assertEqual(machine, mac_architecture())

	def test_intel_build_under_rosetta_asks_for_the_native_build(self):
		with patch('core.mac_architecture.machine', return_value='x86_64'), \
				patch('core.mac_architecture._is_translated', return_value=True):
			self.assertEqual('arm64', mac_architecture())

	def test_failed_rosetta_probe_counts_as_native(self):
		with patch('core.mac_architecture.check_output', side_effect=OSError):
			from core.mac_architecture import _is_translated
			self.assertFalse(_is_translated())
