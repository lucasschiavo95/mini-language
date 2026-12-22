"""Open Windows files relative to pinned, non-reparse directory handles."""
import ctypes
from ctypes import wintypes
import io
import os
from pathlib import Path
from functools import lru_cache


class _UnicodeString(ctypes.Structure):
    _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT),
                ("Buffer", wintypes.LPWSTR)]


class _ObjectAttributes(ctypes.Structure):
    _fields_ = [("Length", wintypes.ULONG), ("RootDirectory", wintypes.HANDLE),
                ("ObjectName", ctypes.POINTER(_UnicodeString)), ("Attributes", wintypes.ULONG),
                ("SecurityDescriptor", ctypes.c_void_p), ("SecurityQualityOfService", ctypes.c_void_p)]


class _IoStatus(ctypes.Structure):
    _fields_ = [("Status", ctypes.c_void_p), ("Information", ctypes.c_size_t)]


class _AttributeTag(ctypes.Structure):
    _fields_ = [("FileAttributes", wintypes.DWORD), ("ReparseTag", wintypes.DWORD)]


@lru_cache(maxsize=1)
def _api():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    nt = ctypes.WinDLL("ntdll")
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                   ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.GetFileInformationByHandleEx.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel.GetFileInformationByHandleEx.restype = wintypes.BOOL
    kernel.GetFinalPathNameByHandleW.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    kernel.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    nt.NtCreateFile.argtypes = (ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD,
                                ctypes.POINTER(_ObjectAttributes), ctypes.POINTER(_IoStatus),
                                ctypes.c_void_p, wintypes.ULONG, wintypes.ULONG, wintypes.ULONG,
                                wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG)
    nt.NtCreateFile.restype = ctypes.c_long
    nt.RtlNtStatusToDosError.argtypes = (ctypes.c_long,)
    nt.RtlNtStatusToDosError.restype = wintypes.ULONG
    return kernel, nt


def final_path(kernel, handle):
    function = kernel.GetFinalPathNameByHandleW
    size = function(handle, None, 0, 0)
    if not size:
        raise ctypes.WinError(ctypes.get_last_error())
    buffer = ctypes.create_unicode_buffer(size + 1)
    length = function(handle, buffer, len(buffer), 0)
    if not length or length >= len(buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    value = buffer.value
    if value.startswith("\\\\?\\UNC\\"):
        value = "\\\\" + value[8:]
    elif value.startswith("\\\\?\\"):
        value = value[4:]
    return Path(value)


def _check_reparse(kernel, handle):
    info = _AttributeTag()
    if not kernel.GetFileInformationByHandleEx(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    if info.FileAttributes & 0x400:
        raise ValueError("Links e pontos de nova análise não são permitidos nesta abertura")


def _relative(kernel, nt, parent, name, directory, write, create=False):
    if not name or name in (".", "..") or any(c in name for c in "\\/:\0") or name.endswith((" ", ".")):
        raise ValueError("Componente de caminho inválido")
    buffer = ctypes.create_unicode_buffer(name)
    size = len(name.encode("utf-16-le"))
    if size > 65532:
        raise ValueError("Componente de caminho muito longo")
    string = _UnicodeString(size, size + 2, ctypes.cast(buffer, wintypes.LPWSTR))
    attrs = _ObjectAttributes(ctypes.sizeof(_ObjectAttributes), parent, ctypes.pointer(string), 0x40, None, None)
    status = _IoStatus()
    handle = wintypes.HANDLE()
    # SYNCHRONIZE, READ_ATTRIBUTES and directory traversal or file data access.
    access = 0x1000A1 if directory is True else (0x100080 if directory is None else
                                                 (0x100082 if write else 0x100081))
    options = 0x200000 | 0x20 | (0x1 if directory is True else 0 if directory is None else 0x40)
    disposition = 3 if create or (write and directory is False) else 1
    result = nt.NtCreateFile(ctypes.byref(handle), access, ctypes.byref(attrs), ctypes.byref(status),
                             None, 0x80, 3, disposition, options, None, 0)
    if result < 0:
        raise ctypes.WinError(nt.RtlNtStatusToDosError(result))
    try:
        _check_reparse(kernel, handle)
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    return handle


class _Pinned:
    def close(self):
        try:
            super().close()
        finally:
            handles = getattr(self, "_handles", [])
            self._handles = []
            for kernel, handle in reversed(handles):
                kernel.CloseHandle(handle)


class _Reader(_Pinned, io.BufferedReader):
    pass


class _Writer(_Pinned, io.BufferedWriter):
    pass


def open_windows(path, mode):
    import msvcrt

    if len(path.anchor) != 3 or path.anchor[1:] != ":\\" or len(path.parts) < 2:
        raise ValueError("Acesso restrito exige um caminho local com unidade")
    kernel, nt = _api()
    handles = []
    fd = None
    try:
        root = kernel.CreateFileW(path.anchor, 0x1000A1, 3, None, 3, 0x02200000, None)
        if root == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        handles.append((kernel, root))
        _check_reparse(kernel, root)
        expected = Path(path.anchor)
        if final_path(kernel, root) != expected:
            raise ValueError("A unidade não corresponde ao caminho esperado")
        for part in path.parts[1:-1]:
            handle = _relative(kernel, nt, handles[-1][1], part, True, False)
            handles.append((kernel, handle))
            expected /= part
        if final_path(kernel, handles[-1][1]) != expected:
            raise ValueError("O diretório não corresponde ao caminho esperado")
        handle = _relative(kernel, nt, handles[-1][1], path.name, False, mode == "write")
        try:
            fd = msvcrt.open_osfhandle(handle.value, os.O_BINARY | (os.O_WRONLY if mode == "write" else os.O_RDONLY))
        except BaseException:
            kernel.CloseHandle(handle)
            raise
        raw = os.fdopen(fd, "wb" if mode == "write" else "rb", buffering=0)
        fd = None
        stream = (_Writer if mode == "write" else _Reader)(raw)
        stream._handles = handles
        handles = []
        return stream
    finally:
        if fd is not None:
            os.close(fd)
        for library, handle in reversed(handles):
            library.CloseHandle(handle)
