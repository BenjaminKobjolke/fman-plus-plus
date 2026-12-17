"""Shared identity and screenshot names for the focused network Go To demo."""

from dataclasses import dataclass


DEMO_ID = 64
DEMO_NAME = 'visual-goto-network'

CAPTURE_SERVERS = 'goto-network-servers'
CAPTURE_OVERVIEW_BACKSLASHES = 'goto-network-overview-backslashes'
CAPTURE_OVERVIEW_SLASHES = 'goto-network-overview-slashes'
CAPTURE_SELECTED_SERVER = 'goto-network-selected-server'
CAPTURE_SELECTED_SERVER_SHARES = 'goto-network-selected-server-shares'
CAPTURE_REMEMBERED_SHARE = 'goto-network-remembered-share'
CAPTURE_UNREACHABLE_ALERT = 'goto-network-unreachable-alert'
CAPTURE_HISTORY_RETAINED = 'goto-network-history-retained'

CAPTURE_NAMES = (
	CAPTURE_SERVERS,
	CAPTURE_OVERVIEW_BACKSLASHES,
	CAPTURE_OVERVIEW_SLASHES,
	CAPTURE_SELECTED_SERVER,
	CAPTURE_SELECTED_SERVER_SHARES,
	CAPTURE_REMEMBERED_SHARE,
	CAPTURE_UNREACHABLE_ALERT,
	CAPTURE_HISTORY_RETAINED,
)


@dataclass(frozen=True)
class PrepareNetworkDemo:
	demo_id: int = DEMO_ID


@dataclass(frozen=True)
class ObserveNetworkDemo:
	name: str
	state: str
	timeout_s: float = 15.0


@dataclass(frozen=True)
class CleanupNetworkDemo:
	pass


NETWORK_DEMO_STEPS = (PrepareNetworkDemo, ObserveNetworkDemo, CleanupNetworkDemo)
