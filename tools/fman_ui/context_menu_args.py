"""Arguments and local API routes for the driver's context-menu commands."""

import argparse
from collections.abc import Callable, Sequence
import sys
from typing import Never


INSPECT_MENU = 'context-menu'
CHOOSE_MENU = 'choose-context-menu'
CONTEXT_MENU_PATH = '/v1/context-menu'
CONTEXT_MENU_CHOOSE_PATH = CONTEXT_MENU_PATH + '/choose'


class DriverArgumentParser(argparse.ArgumentParser):
	"""Use the driver's JSON error output for menu requests."""

	json_errors = False

	def parse_args(
		self, args: Sequence[str] | None = None,
		namespace: argparse.Namespace | None = None,
	) -> argparse.Namespace:
		argv = sys.argv[1:] if args is None else list(args)
		# The top-level parser reports unrecognized arguments from subcommands.
		self.json_errors = bool(argv and argv[0] in (INSPECT_MENU, CHOOSE_MENU))
		return super().parse_args(argv, namespace)

	def error(self, message: str) -> Never:
		if self.json_errors:
			raise ValueError(message)
		super().error(message)


def add_context_menu_parsers(
	add_parser: Callable[..., DriverArgumentParser],
	nonempty_text: Callable[[str], str],
) -> None:
	inspect = add_parser(INSPECT_MENU, help='inspect the open fman file-view menu')
	inspect.json_errors = True
	choose = add_parser(CHOOSE_MENU, help='choose a leaf from the last menu read')
	choose.json_errors = True
	choose.add_argument('--menu-id', required=True, type=nonempty_text)
	choose.add_argument('--action-id', required=True, type=nonempty_text)
