"""Compatibility and dispatch for the Windows helper's configured menus."""

from dataclasses import replace
from fbs_runtime.platform import is_windows
from fman.impl.context_menu_entries import MAX_MENU_DEPTH, MAX_MENU_ENTRIES, \
	Submenu
from fman.impl.system_context_menu import protocol
from fman.impl.system_context_menu.models import ActionSelected, FailureStage, \
	MenuCancelled, MenuEntry, MenuFailed
from fman.impl.system_context_menu.presentation import create_presentation
from fman.impl.view import Menu
from fman_unittest.impl.system_context_menu.test_protocol import REQUEST, payload
from fman_unittest.impl.system_context_menu.test_targets import make_source
from fman_unittest.impl.system_context_menu.view_case import LOCATION, ViewCase
from functools import partial
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

import json


class SubmenuProtocolTest(TestCase):
	def test_flat_wire_entries_stay_triples(self):
		frame = payload(protocol.encode_request(REQUEST))
		self.assertEqual(
			[['Cut', 'Ctrl+X', 1], ['-', '', None]], json.loads(frame)['entries']
		)
		self.assertEqual(REQUEST, protocol.decode_request(frame))

	def test_round_trip_nested_entries_and_separators(self):
		cut, separator = REQUEST.entries
		request = replace(REQUEST, entries=(
			cut, Submenu('&Colour', (
				MenuEntry('Green', 'Alt+G', 7), separator,
				Submenu('More', (MenuEntry('Blå', '', 9),))
			))
		))
		frame = payload(protocol.encode_request(request))
		self.assertEqual(request, protocol.decode_request(frame))

	def test_rejects_malformed_branches_and_duplicate_ids_across_levels(self):
		message = json.loads(payload(protocol.encode_request(REQUEST)))
		for branch in (
			{'caption': '', 'children': [['Green', '', 7]]},
			{'caption': '-', 'children': [['Green', '', 7]]},
			{'caption': 'Colour', 'children': []},
			{'caption': 'Colour', 'children': [['-', '', None]]},
			{'caption': 'Colour', 'children': 'Green'},
			{'caption': 'Colour', 'children': [['Green', '', True]]},
			{'caption': 'Colour', 'children': [['Green', '', 1]]},
			{'caption': 'Colour', 'children': [['Green', '', 7]], 'action_id': 7}
		):
			with self.subTest(branch=branch), \
					self.assertRaises(protocol.ProtocolError):
				protocol.decode_request(json.dumps({
					**message, 'entries': [*message['entries'], branch]
				}))

	def test_enforces_shared_depth_and_entry_limits_on_both_sides(self):
		entries = (MenuEntry('Green', '', 1),)
		wire = [['Green', '', 1]]
		message = json.loads(payload(protocol.encode_request(REQUEST)))
		for _ in range(MAX_MENU_DEPTH):
			entries = (Submenu('Colour', entries),)
			wire = [{'caption': 'Colour', 'children': wire}]
		at_limit = replace(REQUEST, entries=entries)
		self.assertEqual(at_limit, protocol.decode_request(
			payload(protocol.encode_request(at_limit))
		))
		for model, serialized in (
			((Submenu('Extra', entries),), [
				{'caption': 'Extra', 'children': wire}
			]),
			((MenuEntry('-', '', None),) * (MAX_MENU_ENTRIES + 1),
			 [['-', '', None]] * (MAX_MENU_ENTRIES + 1))
		):
			with self.assertRaises(protocol.ProtocolError):
				protocol.encode_request(replace(REQUEST, entries=model))
			with self.assertRaises(protocol.ProtocolError):
				protocol.decode_request(json.dumps({
					**message, 'entries': serialized
				}))


@skipUnless(is_windows(), 'Windows shell targets')
class SubmenuPresentationTest(TestCase):
	def test_unique_action_ids_reach_callbacks_in_different_branches(self):
		copy, green, blue, paste = (Mock() for _ in range(4))
		entries = (
			('Copy', 'Ctrl+C', copy),
			Submenu('Colour', (
				('Green', 'Alt+G', green), ('-', '', None),
				Submenu('More', (('Blue', '', blue),))
			)),
			('Paste', '', paste)
		)
		presentation = create_presentation(iter(entries), make_source())
		self.assertEqual(entries, presentation.entries)
		request = presentation.request
		self.assertIsNotNone(request)
		native_copy, colours, native_paste = request.entries
		native_green, separator, more = colours.children
		native_blue, = more.children
		leaves = native_copy, native_green, native_blue, native_paste
		ids = [leaf.action_id for leaf in leaves]
		self.assertEqual(4, len(set(ids)))
		self.assertEqual('Alt+G', native_green.shortcut)
		self.assertIsNone(separator.action_id)
		for action_id, expected in zip(ids, (copy, green, blue, paste)):
			self.assertIs(expected, presentation.callback_for(action_id))


@skipUnless(is_windows(), 'Windows shell targets')
class SubmenuViewTest(ViewCase):
	def setUp(self):
		super().setUp()
		self.ordinary_menus = []
		patcher = patch.object(
			Menu, 'exec', lambda menu, _: self.ordinary_menus.append(menu)
		)
		patcher.start()
		self.addCleanup(patcher.stop)

	def _get_context_menu(self, event, clicked, view, y_offset):
		entries = (Submenu('Colour', (Submenu('More', (
			('Green', 'Alt+G', partial(self._call, 'green', view)),
		)),)),)
		return self.presenter.present(entries, view, event, clicked, y_offset)

	def _choose_green(self):
		colour, = self.supervisor.requests[-1].entries
		more, = colour.children
		green, = more.children
		self.supervisor.result = ActionSelected(green.action_id)

	def test_nested_action_runs_on_the_original_clicked_item(self):
		self.supervisor.while_open = self._choose_green
		self._open_menu(self.view, 1)
		self.assertEqual([('green', [LOCATION + '/b'])], self.calls)
		self.assertEqual([], self.ordinary_menus)

	def test_nested_action_is_discarded_after_selection_changes(self):
		def choose_then_change_selection():
			self._choose_green()
			self.view.clearSelection()
		self.supervisor.while_open = choose_then_change_selection
		self._open_menu(self.view, 1)
		self.assertEqual([], self.calls)
		self.assertEqual([], self.ordinary_menus)

	def test_helper_cancellation_does_not_open_the_ordinary_menu(self):
		self.supervisor.result = MenuCancelled()
		self._open_menu(self.view, 1)
		self.assertEqual(1, len(self.supervisor.requests))
		self.assertEqual([], self.calls)
		self.assertEqual([], self.ordinary_menus)

	def test_helper_failure_preserves_the_qt_hierarchy_and_target(self):
		def choose_in_qt(menu, _):
			self.ordinary_menus.append(menu)
			colour, = menu.actions()
			more, = colour.menu().actions()
			green, = more.menu().actions()
			self.assertEqual(('Colour', 'More', 'Green'), (
				colour.text(), more.text(), green.text()
			))
			self.assertEqual('Alt+G', green.shortcut().toString())
			green.trigger()
		self.supervisor.result = MenuFailed(FailureStage.MENU)
		with patch.object(Menu, 'exec', choose_in_qt):
			self._open_menu(self.view, 1)
		self.assertEqual(1, len(self.supervisor.requests))
		self.assertEqual(1, len(self.ordinary_menus))
		self.assertEqual([('green', [LOCATION + '/b'])], self.calls)
