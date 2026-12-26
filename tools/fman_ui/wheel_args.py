"""Arguments for sending vertical notches to an isolated fman window."""

import argparse
from typing import Callable

from fman_impl_loader import load_impl_module


ACTION = 'wheel'
_contract = load_impl_module('scripting/config')
WHEEL_PATH = _contract.WHEEL_PATH
_MAX_SETTLE_MS = 10000


def add_wheel_parser(
	add_parser: Callable[..., argparse.ArgumentParser],
	bounded_int: Callable[[int, int], Callable[[str], int]],
) -> None:
	"""Register wheel coordinates and bounded input options."""
	max_steps = _contract.WHEEL_MAX_STEPS
	parse_bounded_steps = bounded_int(-max_steps, max_steps)

	def parse_steps(text: str) -> int:
		steps = parse_bounded_steps(text)
		if steps == 0:
			raise argparse.ArgumentTypeError('must be nonzero')
		return steps

	command = add_parser(ACTION, help='turn the wheel at a window screenshot point')
	command.add_argument('--x', type=int, required=True)
	command.add_argument('--y', type=int, required=True)
	command.add_argument('--steps', type=parse_steps,
		default=_contract.WHEEL_DEFAULT_STEPS,
		help='signed wheel notches, positive up and negative down')
	command.add_argument('--settle', type=bounded_int(0, _MAX_SETTLE_MS),
		default=500, metavar='MS')
