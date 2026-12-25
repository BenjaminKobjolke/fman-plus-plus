"""Whose native menus the recording of the Windows context menu may touch."""

from collections import deque
from dataclasses import replace
from fman.impl.demo_system_context_menu_windows import MenuItem, \
	MenuObservation, MenuObservationError, MenuOwner, MenuPopup, \
	RecordedMenus
from unittest import TestCase

FMAN, LAUNCHER, HELPER, OTHER_FMAN, OTHER_HELPER = 10, 11, 12, 20, 21
OWNER = MenuOwner(HELPER, 120, 1200)
FOREIGN = MenuOwner(OTHER_HELPER, 210, 2100)
ROOT, CHILD, NOTE, NESTED = 1, 2, 3, 4
LEAF = MenuItem()
SEPARATOR = MenuItem(is_separator=True)
GRAYED = MenuItem(is_enabled=False)


class FakeWindows:
	"""Menus that react to keys like those of Windows: later, step by step."""
	def __init__(self):
		self.identities = {}
		self.process_tree = {FMAN, LAUNCHER, HELPER}
		self.menus = {
			ROOT: [LEAF, SEPARATOR, MenuItem(submenu=CHILD)],
			CHILD: [
				LEAF, MenuItem(submenu=NOTE, is_enabled=False),
				MenuItem(submenu=NOTE), SEPARATOR, MenuItem(submenu=NESTED)
			],
			NOTE: [GRAYED], NESTED: [LEAF, LEAF]
		}
		self.highlights = {}
		self.open = []
		self.unrelated = []
		self.is_busy = False
		self.keys = []
		self._events = deque()

	def show(self, owner=OWNER):
		self.identities[owner.window] = owner
		self.open = [ROOT]

	def owners(self):
		return tuple(self.identities.values())

	def identify(self, window):
		return self.identities.get(window)

	def process_ids(self, root_pid):
		return self.process_tree if root_pid == FMAN else {root_pid}

	def popups(self, thread_id):
		if self._events:
			self._events.popleft()()
		if self.is_busy:
			return None
		own = [
			MenuPopup(menu, 500 + menu, HELPER, thread_id)
			for menu in self.open
		]
		return tuple(self.unrelated + own)

	def items(self, menu):
		return tuple(
			replace(item, is_highlighted=self.highlights.get(menu) == i)
			for i, item in enumerate(self.menus[menu])
		)

	def press(self, thread_id, key):
		self.keys.append((thread_id, key))
		if not self.open:
			return
		getattr(self, '_on_' + key.name.lower())(self.open[-1])

	def _on_down(self, menu):
		items = self.menus[menu]
		position = self.highlights.pop(menu, -1)
		while True:
			position = (position + 1) % len(items)
			if not items[position].is_separator:
				break
		self._events.append(lambda: None)
		self._events.append(
			lambda: self.highlights.__setitem__(menu, position)
		)

	def _on_right(self, menu):
		item = self.menus[menu][self.highlights[menu]]
		if item.submenu and item.is_enabled:
			self._events.append(lambda: self.open.append(item.submenu))
			self._events.append(
				lambda: self.highlights.__setitem__(item.submenu, 0)
			)

	def _on_escape(self, menu):
		def close():
			self.open.remove(menu)
			self.highlights.pop(menu, None)
			if not self.open:
				self.identities.pop(OWNER.window)
		self._events.append(close)


class RecordedMenusCase(TestCase):
	def setUp(self):
		self.windows = FakeWindows()
		self.now = 0

	def create(self):
		return RecordedMenus(self.windows, FMAN, 100, lambda: self.now)

	def run_steps(self, steps, on_step=lambda: None):
		while True:
			try:
				next(steps)
			except StopIteration as stop:
				return stop.value
			self.now += 1
			on_step()

	def assert_fails(self, observation, steps, on_step=lambda: None):
		with self.assertRaises(MenuObservationError) as context:
			self.run_steps(steps, on_step)
		self.assertEqual(observation, context.exception.observation)

	def show_root(self):
		menus = self.create()
		self.windows.show()
		return menus, self.run_steps(menus.wait_for_root())


class OwnershipTest(RecordedMenusCase):
	def test_finds_the_child_of_the_launcher(self):
		menus, root = self.show_root()
		self.assertEqual(OWNER, menus.owner)
		self.assertEqual(ROOT, root.menu)

	def test_ignores_the_menu_of_another_fman(self):
		menus = self.create()
		self.windows.identities[FOREIGN.window] = FOREIGN
		self.assert_fails(
			MenuObservation.OWNER_MISSING, menus.wait_for_root()
		)
		self.windows.show()
		self.assertEqual(ROOT, self.run_steps(menus.wait_for_root()).menu)
		self.assertEqual(OWNER, menus.owner)

	def test_ignores_an_owner_from_before(self):
		self.windows.show()
		menus = self.create()
		self.assert_fails(
			MenuObservation.OWNER_MISSING, menus.wait_for_root()
		)

	def test_a_recycled_handle_from_before_is_a_new_owner(self):
		self.windows.show(replace(OWNER, thread_id=119))
		menus = self.create()
		self.windows.show()
		self.run_steps(menus.wait_for_root())
		self.assertEqual(OWNER, menus.owner)

	def test_two_new_owners_are_ambiguous(self):
		menus = self.create()
		self.windows.show()
		other = MenuOwner(LAUNCHER, 110, 1100)
		self.windows.identities[other.window] = other
		self.assert_fails(
			MenuObservation.OWNER_AMBIGUOUS, menus.wait_for_root()
		)
		self.assertEqual([], self.windows.keys)

	def test_owner_that_disappears_gets_no_keys(self):
		menus, root = self.show_root()
		self.windows.identities.clear()
		self.assert_fails(
			MenuObservation.OWNER_GONE, menus.open_windows_menu(root)
		)
		self.assertEqual([], self.windows.keys)

	def test_recycled_handle_gets_no_keys(self):
		for foreign in (
			replace(OWNER, process_id=OTHER_HELPER),
			replace(OWNER, thread_id=FOREIGN.thread_id)
		):
			with self.subTest(foreign):
				self.setUp()
				menus, root = self.show_root()
				self.windows.identities[OWNER.window] = foreign
				self.assert_fails(
					MenuObservation.OWNER_REPLACED,
					menus.open_windows_menu(root)
				)
				self.assert_fails(
					MenuObservation.OWNER_REPLACED, menus.dismiss()
				)
				self.assertEqual([], self.windows.keys)

	def test_process_outside_the_tree_gets_no_keys(self):
		menus, root = self.show_root()
		self.windows.process_tree = {FMAN}
		self.assert_fails(
			MenuObservation.OWNER_FOREIGN, menus.open_windows_menu(root)
		)
		self.assert_fails(MenuObservation.OWNER_FOREIGN, menus.dismiss())
		self.assertEqual([], self.windows.keys)

	def test_ignores_popups_of_other_threads_and_processes(self):
		self.windows.unrelated = [
			MenuPopup(ROOT, 900, OTHER_HELPER, OWNER.thread_id),
			MenuPopup(ROOT, 901, HELPER, 121)
		]
		menus, root = self.show_root()
		self.assertEqual(501, root.window)
		self.run_steps(menus.dismiss())
		self.assertEqual(1, len(self.windows.keys))


class NavigationTest(RecordedMenusCase):
	def test_expands_and_dismisses(self):
		menus, root = self.show_root()
		child = self.run_steps(menus.open_windows_menu(root))
		self.assertEqual(CHILD, child.menu)
		# Skips the disabled entry and the one that only shows a note.
		nested = self.run_steps(menus.open_nested_menu(child))
		self.assertEqual(NESTED, nested.menu)
		self.assertEqual([ROOT, CHILD, NESTED], self.windows.open)
		self.run_steps(menus.dismiss())
		self.assertEqual([], self.windows.open)
		self.assertEqual({OWNER.thread_id}, {t for t, _ in self.windows.keys})

	def test_no_nested_menu(self):
		self.windows.menus[CHILD] = [LEAF, MenuItem(submenu=NOTE)]
		menus, root = self.show_root()
		child = self.run_steps(menus.open_windows_menu(root))
		self.assert_fails(
			MenuObservation.NESTED_MENU_MISSING, menus.open_nested_menu(child)
		)
		self.assertEqual([ROOT, CHILD], self.windows.open)

	def test_windows_menu_with_only_a_note(self):
		self.windows.menus[CHILD] = [GRAYED]
		menus, root = self.show_root()
		self.assert_fails(
			MenuObservation.WINDOWS_MENU_EMPTY, menus.open_windows_menu(root)
		)

	def test_root_without_windows_entry(self):
		self.windows.menus[ROOT] = [LEAF]
		menus, root = self.show_root()
		self.assert_fails(
			MenuObservation.WINDOWS_ENTRY_MISSING,
			menus.open_windows_menu(root)
		)
		self.assertEqual([], self.windows.keys)

	def test_waits_for_a_slow_extension(self):
		menus, root = self.show_root()
		open_submenu = self.windows._on_right
		def open_slowly(menu):
			open_submenu(menu)
			self.windows.is_busy = True
		self.windows._on_right = open_slowly
		def on_step():
			self.windows.is_busy &= self.now < 50
		child = self.run_steps(menus.open_windows_menu(root), on_step)
		self.assertEqual(CHILD, child.menu)
		self.assertGreaterEqual(self.now, 50)

	def test_times_out_without_further_keys(self):
		menus, root = self.show_root()
		self.windows.is_busy = True
		self.assert_fails(
			MenuObservation.MENU_UNRESPONSIVE, menus.open_windows_menu(root)
		)
		self.assert_fails(MenuObservation.MENU_UNRESPONSIVE, menus.dismiss())
		self.assertEqual([], self.windows.keys)

	def test_menu_closed_by_the_user(self):
		menus, root = self.show_root()
		child = self.run_steps(menus.open_windows_menu(root))
		self.windows.keys.clear()
		self.windows.open = [ROOT]
		self.assert_fails(
			MenuObservation.MENU_MISSING, menus.open_nested_menu(child)
		)
		self.assertEqual([], self.windows.keys)


class DismissTest(RecordedMenusCase):
	def test_without_a_menu(self):
		self.run_steps(self.create().dismiss())
		self.assertEqual([], self.windows.keys)

	def test_menu_that_was_not_found_yet(self):
		menus = self.create()
		self.windows.show()
		self.run_steps(menus.dismiss())
		self.assertEqual([], self.windows.open)

	def test_helper_that_already_exited(self):
		menus, _ = self.show_root()
		self.windows.identities.clear()
		self.run_steps(menus.dismiss())
		self.assertEqual([], self.windows.keys)

	def test_menu_that_stays_open(self):
		menus, _ = self.show_root()
		self.windows._on_escape = lambda menu: None
		self.assert_fails(MenuObservation.MENU_STILL_OPEN, menus.dismiss())
		self.assertEqual(1, len(self.windows.keys))
