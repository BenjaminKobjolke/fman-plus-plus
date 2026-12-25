"""Call the Windows shell's COM interfaces. Only for the helper process."""

from typing import Any, Optional
from uuid import UUID

import ctypes

Iid = ctypes.c_ubyte * 16

_ACCESS_VIOLATION = 0xC0000005
# The top four bits of the codes of Windows and of C++ exceptions. The code of
# a call that merely failed starts differently: 0x8 or, from a driver, 0xD.
_CRASH_SEVERITIES = 0xC, 0xE

def parse_iid(text: str) -> ctypes.Array:
	return Iid.from_buffer_copy(UUID(text).bytes_le)

def com_method(index: int, *argtypes: Any) -> Any:
	"""The method at this vtable index, which needs the object as c_void_p."""
	return ctypes.WINFUNCTYPE(ctypes.HRESULT, *argtypes)(index, 'method')

def call(function: Any, *args: Any) -> int:
	"""Raise OSError when a native call fails, and end the process on a crash.

	ctypes turns a crash in native code into an OSError. Carrying on would run
	extensions in a damaged process, and hide the crash from fman.
	"""
	try:
		return function(*args)
	except OSError as error:
		code = _get_crash_code(error)
		if code is None:
			raise
		_kernel32.TerminateProcess(_CURRENT_PROCESS, code)
		raise

def query_interface(
	com_object: ctypes.c_void_p, interface: ctypes.Array
) -> Optional[ctypes.c_void_p]:
	result = ctypes.c_void_p()
	try:
		call(
			_query_interface, com_object, ctypes.byref(interface),
			ctypes.byref(result)
		)
	except OSError:
		return None
	return result

def release(com_object: ctypes.c_void_p) -> None:
	call(_release, com_object)

def _get_crash_code(error: OSError) -> Optional[int]:
	if error.winerror is None:
		return _ACCESS_VIOLATION
	code = error.winerror & 0xFFFFFFFF
	return code if code >> 28 in _CRASH_SEVERITIES else None

_query_interface = com_method(0, ctypes.c_void_p, ctypes.c_void_p)
_release = ctypes.WINFUNCTYPE(ctypes.c_ulong)(2, 'Release')
_kernel32 = ctypes.windll.kernel32
_kernel32.TerminateProcess.argtypes = ctypes.c_void_p, ctypes.c_uint
_CURRENT_PROCESS = -1
