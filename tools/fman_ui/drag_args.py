"""Arguments for the driver's drag and drop commands."""

import argparse
from collections.abc import Callable


def add_drag_parsers(add_parser: Callable[..., argparse.ArgumentParser]) -> None:
	drag = add_parser('drag')
	drag.add_argument('--x', type=int, required=True)
	drag.add_argument('--y', type=int, required=True)
	drag.add_argument('--to-x', type=int, required=True)
	drag.add_argument('--to-y', type=int, required=True)
	drag.add_argument('--settle', type=int, default=500)
	drop = add_parser('drop')
	drop.add_argument('--file', action='append', required=True,
		help="session-owned file to drop; may be repeated")
	drop.add_argument('--pane', type=int, default=0)
	drop.add_argument('--onto')
	action = drop.add_mutually_exclusive_group()
	action.add_argument('--copy', action='store_true')
	action.add_argument('--move', action='store_true')
	drop.add_argument('--settle', type=int, default=500)
	drag_file = add_parser('drag-file')
	drag_file.add_argument('--file', action='append', required=True,
		help="file-list row to drag; may be repeated")
	drag_file.add_argument('--pane', type=int, default=0,
		help='source pane')
	drag_file.add_argument('--to-pane', type=int, default=1,
		help='target pane')
	drag_file.add_argument('--onto')
	action = drag_file.add_mutually_exclusive_group()
	action.add_argument('--copy', action='store_true')
	action.add_argument('--move', action='store_true')
	drag_file.add_argument('--settle', type=int, default=500)
