"""Windows ConPTY wrapper.

Use the pseudo console built into Windows 10 1809+ instead of pywinpty, so
there is no conpty.dll or OpenConsole.exe to bundle (see docs/ARCHIVES.md).
"""
import ctypes
import os
import subprocess
import threading
from ctypes import wintypes
from typing import Optional


_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
_STARTF_USESTDHANDLES = 0x00000100
_PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 258
_ERROR_BROKEN_PIPE = 109
_ERROR_HANDLE_EOF = 38
_ERROR_INVALID_HANDLE = 6
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class _COORD(ctypes.Structure):
	_fields_ = [('X', wintypes.SHORT), ('Y', wintypes.SHORT)]


class _STARTUPINFOW(ctypes.Structure):
	_fields_ = [
		('cb', wintypes.DWORD), ('lpReserved', wintypes.LPWSTR),
		('lpDesktop', wintypes.LPWSTR), ('lpTitle', wintypes.LPWSTR),
		('dwX', wintypes.DWORD), ('dwY', wintypes.DWORD),
		('dwXSize', wintypes.DWORD), ('dwYSize', wintypes.DWORD),
		('dwXCountChars', wintypes.DWORD), ('dwYCountChars', wintypes.DWORD),
		('dwFillAttribute', wintypes.DWORD), ('dwFlags', wintypes.DWORD),
		('wShowWindow', wintypes.WORD), ('cbReserved2', wintypes.WORD),
		('lpReserved2', ctypes.POINTER(ctypes.c_ubyte)),
		('hStdInput', wintypes.HANDLE), ('hStdOutput', wintypes.HANDLE),
		('hStdError', wintypes.HANDLE),
	]


class _STARTUPINFOEXW(ctypes.Structure):
	_fields_ = [
		('StartupInfo', _STARTUPINFOW),
		('lpAttributeList', ctypes.c_void_p),
	]


def _windows_api():
	if os.name != 'nt':
		raise OSError('ConPTY is available only on Windows 10 1809 and later.')
	kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
	kernel32.CreatePipe.argtypes = [
		ctypes.POINTER(wintypes.HANDLE), ctypes.POINTER(wintypes.HANDLE),
		ctypes.c_void_p, wintypes.DWORD,
	]
	kernel32.CreatePipe.restype = wintypes.BOOL
	kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
	kernel32.CloseHandle.restype = wintypes.BOOL
	kernel32.CreatePseudoConsole.argtypes = [
		_COORD, wintypes.HANDLE, wintypes.HANDLE, wintypes.DWORD,
		ctypes.POINTER(wintypes.HANDLE),
	]
	kernel32.CreatePseudoConsole.restype = ctypes.c_long
	kernel32.ResizePseudoConsole.argtypes = [wintypes.HANDLE, _COORD]
	kernel32.ResizePseudoConsole.restype = ctypes.c_long
	kernel32.ClosePseudoConsole.argtypes = [wintypes.HANDLE]
	kernel32.ClosePseudoConsole.restype = None
	kernel32.InitializeProcThreadAttributeList.argtypes = [
		ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
		ctypes.POINTER(ctypes.c_size_t),
	]
	kernel32.InitializeProcThreadAttributeList.restype = wintypes.BOOL
	kernel32.UpdateProcThreadAttribute.argtypes = [
		ctypes.c_void_p, wintypes.DWORD, ctypes.c_size_t, ctypes.c_void_p,
		ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p,
	]
	kernel32.UpdateProcThreadAttribute.restype = wintypes.BOOL
	kernel32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
	kernel32.DeleteProcThreadAttributeList.restype = None
	kernel32.CreateProcessW.argtypes = [
		wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
		wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
		ctypes.POINTER(_STARTUPINFOEXW), ctypes.c_void_p,
	]
	kernel32.CreateProcessW.restype = wintypes.BOOL
	kernel32.ReadFile.argtypes = [
		wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
		ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
	]
	kernel32.ReadFile.restype = wintypes.BOOL
	kernel32.WriteFile.argtypes = [
		wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
		ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
	]
	kernel32.WriteFile.restype = wintypes.BOOL
	kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
	kernel32.WaitForSingleObject.restype = wintypes.DWORD
	kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
	kernel32.TerminateProcess.restype = wintypes.BOOL
	return kernel32


class PseudoConsole:
	"""A child process connected to a Windows pseudo console."""

	def __init__(
		self, argv: list[str], cwd: Optional[str], cols: int, rows: int,
	) -> None:
		self._api = _windows_api()
		self._hpc = wintypes.HANDLE()
		self._process = wintypes.HANDLE()
		self._thread = wintypes.HANDLE()
		self._input_write = wintypes.HANDLE()
		self._output_read = wintypes.HANDLE()
		self._closed = False
		self._close_lock = threading.Lock()
		input_read = wintypes.HANDLE()
		output_write = wintypes.HANDLE()
		attribute_list = None
		attribute_list_initialized = False
		try:
			self._create_pipe(ctypes.byref(input_read), ctypes.byref(self._input_write))
			self._create_pipe(
				ctypes.byref(self._output_read), ctypes.byref(output_write)
			)
			self._check_hr(self._api.CreatePseudoConsole(
				_COORD(cols, rows), input_read, output_write, 0,
				ctypes.byref(self._hpc),
			))

			attribute_size = ctypes.c_size_t()
			self._api.InitializeProcThreadAttributeList(
				None, 1, 0, ctypes.byref(attribute_size))
			attribute_list = ctypes.create_string_buffer(attribute_size.value)
			attribute_pointer = ctypes.cast(attribute_list, ctypes.c_void_p)
			self._check_bool(self._api.InitializeProcThreadAttributeList(
				attribute_pointer, 1, 0, ctypes.byref(attribute_size)))
			attribute_list_initialized = True
			self._check_bool(self._api.UpdateProcThreadAttribute(
				attribute_pointer, 0, _PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE,
				self._hpc.value, ctypes.sizeof(self._hpc), None, None,
			))
			startup = _STARTUPINFOEXW()
			startup.StartupInfo.cb = ctypes.sizeof(startup)
			# Without this, the child inherits fman's std handles and
			# bypasses the pseudo console.
			startup.StartupInfo.dwFlags = _STARTF_USESTDHANDLES
			startup.lpAttributeList = attribute_pointer
			# PROCESS_INFORMATION uses pointer-sized handles and a DWORD pid/tid.
			class _PROCESS_INFORMATION(ctypes.Structure):
				_fields_ = [
					('hProcess', wintypes.HANDLE), ('hThread', wintypes.HANDLE),
					('dwProcessId', wintypes.DWORD), ('dwThreadId', wintypes.DWORD),
				]
			process_info = _PROCESS_INFORMATION()
			command_line = ctypes.create_unicode_buffer(
				subprocess.list2cmdline(argv))
			self._check_bool(self._api.CreateProcessW(
				None, command_line, None, None, False,
				_EXTENDED_STARTUPINFO_PRESENT, None, cwd,
				ctypes.byref(startup), ctypes.byref(process_info),
			))
			self._process = wintypes.HANDLE(process_info.hProcess)
			self._thread = wintypes.HANDLE(process_info.hThread)
			self._pid = process_info.dwProcessId
			# Keep the original channel handles until the child is attached. Closing
			# them earlier can break the pseudoconsole's output pipe.
			self._api.CloseHandle(input_read)
			self._api.CloseHandle(output_write)
			input_read = output_write = wintypes.HANDLE()
		except BaseException:
			if self._hpc:
				self._api.ClosePseudoConsole(self._hpc)
			for handle in (
				self._thread, self._process, self._input_write, self._output_read,
			):
				if handle and handle.value not in (None, 0, _INVALID_HANDLE_VALUE):
					self._api.CloseHandle(handle)
			self._closed = True
			raise
		finally:
			if attribute_list_initialized:
				self._api.DeleteProcThreadAttributeList(
					ctypes.cast(attribute_list, ctypes.c_void_p))
			for handle in (input_read, output_write):
				if handle and handle.value not in (None, 0, _INVALID_HANDLE_VALUE):
					self._api.CloseHandle(handle)

	@property
	def pid(self) -> int:
		return self._pid

	def read(self, n: int) -> bytes:
		buffer = ctypes.create_string_buffer(n)
		read_count = wintypes.DWORD()
		if not self._api.ReadFile(
			self._output_read, buffer, n, ctypes.byref(read_count), None):
			error = ctypes.get_last_error()
			if error in (
				_ERROR_BROKEN_PIPE, _ERROR_HANDLE_EOF, _ERROR_INVALID_HANDLE,
			):
				return b''
			raise ctypes.WinError(error)
		return buffer.raw[:read_count.value]

	def write(self, data: bytes) -> None:
		buffer = ctypes.create_string_buffer(data)
		written = wintypes.DWORD()
		self._check_bool(self._api.WriteFile(
			self._input_write, buffer, len(data), ctypes.byref(written), None))

	def resize(self, cols: int, rows: int) -> None:
		self._check_hr(self._api.ResizePseudoConsole(self._hpc, _COORD(cols, rows)))

	def wait(self, timeout_ms: int) -> bool:
		result = self._api.WaitForSingleObject(self._process, timeout_ms)
		if result == _WAIT_TIMEOUT:
			return False
		if result != _WAIT_OBJECT_0:
			raise ctypes.WinError(ctypes.get_last_error())
		return True

	def terminate_process(self) -> None:
		if self._process and not self.wait(0):
			self._check_bool(self._api.TerminateProcess(self._process, 1))

	def close(self) -> None:
		with self._close_lock:
			if self._closed:
				return
			self._closed = True
			# ClosePseudoConsole may wait for output to drain; close it off the GUI
			# thread while the session's reader thread is still consuming output.
			if self._hpc:
				self._api.ClosePseudoConsole(self._hpc)
				self._hpc = wintypes.HANDLE()
			for handle in (
				self._thread, self._process, self._input_write, self._output_read,
			):
				self._close_handle(handle)
			self._thread = self._process = self._input_write = self._output_read = \
				wintypes.HANDLE()

	def _create_pipe(self, read_handle, write_handle) -> None:
		self._check_bool(self._api.CreatePipe(read_handle, write_handle, None, 0))

	def _close_handle(self, handle) -> None:
		value = getattr(handle, 'value', handle)
		if value not in (None, 0, _INVALID_HANDLE_VALUE):
			self._api.CloseHandle(wintypes.HANDLE(value))

	@staticmethod
	def _check_bool(result) -> None:
		if not result:
			raise ctypes.WinError(ctypes.get_last_error())

	@staticmethod
	def _check_hr(result) -> None:
		if result < 0:
			raise OSError('ConPTY call failed with HRESULT 0x%08x' % result)
