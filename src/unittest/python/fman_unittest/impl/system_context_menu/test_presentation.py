from dataclasses import FrozenInstanceError
from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.models import MenuEntry, Modifiers, \
	ShellTarget, TargetKind
from fman.impl.system_context_menu.presentation import create_presentation
from fman_unittest.impl.system_context_menu.test_targets import make_source
from unittest import TestCase, skipUnless
from unittest.mock import Mock


@skipUnless(is_windows(), 'Windows shell targets')
class CreatePresentationTest(TestCase):
	def setUp(self):
		self.copy, self.paste = Mock(), Mock()
		self.entries = [
			('&Copy', 'Ctrl+C', self.copy), ('-', '', None),
			('Paste', '', self.paste)
		]

	def test_entries_keep_order_captions_and_shortcuts(self):
		request = create_presentation(self.entries, make_source()).request
		self.assertEqual((
			MenuEntry('&Copy', 'Ctrl+C', 1), MenuEntry('-', '', None),
			MenuEntry('Paste', '', 3)
		), request.entries)

	def test_request_carries_target_position_and_modifiers(self):
		request = create_presentation(self.entries, make_source()).request
		self.assertEqual(
			ShellTarget(TargetKind.BACKGROUND, (r'C:\dir',)), request.target
		)
		self.assertEqual((10, 20), request.position)
		self.assertEqual(Modifiers.NONE, request.modifiers)

	def test_action_ids_map_to_the_original_callbacks(self):
		presentation = create_presentation(self.entries, make_source())
		self.assertIs(self.copy, presentation.callback_for(1))
		self.assertIs(self.paste, presentation.callback_for(3))
		self.copy.assert_not_called()

	def test_unknown_and_separator_ids_are_rejected(self):
		presentation = create_presentation(self.entries, make_source())
		for action_id in (-1, 0, 2, 4):
			with self.subTest(action_id=action_id), self.assertRaises(KeyError):
				presentation.callback_for(action_id)

	def test_provider_generator_is_consumed_once_and_kept(self):
		presentation = create_presentation(iter(self.entries), make_source())
		self.assertEqual(tuple(self.entries), presentation.entries)

	def test_unsupported_target_keeps_entries_without_request(self):
		presentation = \
			create_presentation(iter(self.entries), make_source('zip://a.zip'))
		self.assertIsNone(presentation.request)
		self.assertEqual(tuple(self.entries), presentation.entries)

	def test_suppressed_menu_has_no_request(self):
		self.assertIsNone(create_presentation([], make_source()).request)

	def test_request_is_immutable(self):
		request = create_presentation(self.entries, make_source()).request
		with self.assertRaises(FrozenInstanceError):
			request.position = (0, 0)
