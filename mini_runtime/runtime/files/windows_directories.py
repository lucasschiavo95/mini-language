"""Handle-relative directory operations for Windows capability policies."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from pathlib import Path
import stat
import struct

from mini_runtime.runtime.files.windows import (
    _api, _relative, _check_reparse, _IoStatus, _AttributeTag, final_path,
)


@contextmanager
def _directory(path, roots=()):
    if len(path.anchor) != 3 or path.anchor[1:] != ":\\":
        raise ValueError("Acesso restrito exige um caminho local com unidade")
    kernel, nt = _api()
    handles = []
    try:
        handle = kernel.CreateFileW(path.anchor, 0x1000A1, 3, None, 3, 0x02200000, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        handles.append(handle)
        _check_reparse(kernel, handle)
        current = Path(path.anchor)
        if final_path(kernel, handle) != current:
            raise ValueError("A unidade não corresponde ao caminho esperado")
        for part in path.parts[1:]:
            current /= part
            # OPEN_IF is used only for directories inside an allowed write root.
            create = any(current.is_relative_to(Path(root)) for root in roots)
            handle = _relative(kernel, nt, handle, part, True, False, create=create)
            handles.append(handle)
            if final_path(kernel, handle) != current:
                raise ValueError("O diretório não corresponde ao caminho esperado")
        yield kernel, nt, handle
    finally:
        for handle in reversed(handles):
            kernel.CloseHandle(handle)


def make_directory(path, roots):
    with _directory(path, roots):
        pass


def file_mode(path):
    if path == Path(path.anchor):
        with _directory(path):
            return stat.S_IFDIR
    with _directory(path.parent) as (kernel, nt, parent):
        handle = _relative(kernel, nt, parent, path.name, None, False)
        try:
            info = _AttributeTag()
            if not kernel.GetFileInformationByHandleEx(handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            return stat.S_IFDIR if info.FileAttributes & 0x10 else stat.S_IFREG
        finally:
            kernel.CloseHandle(handle)


def list_directory(path):
    with _directory(path) as (_, nt, handle):
        query = nt.NtQueryDirectoryFile
        query.argtypes = (wintypes.HANDLE, wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                          ctypes.POINTER(_IoStatus), ctypes.c_void_p, wintypes.ULONG,
                          ctypes.c_int, ctypes.c_ubyte, ctypes.c_void_p, ctypes.c_ubyte)
        query.restype = ctypes.c_long
        buffer = ctypes.create_string_buffer(65536)
        status = _IoStatus()
        names = []
        first = True
        while True:
            result = query(handle, None, None, None, ctypes.byref(status), buffer, len(buffer),
                           12, False, None, first)
            first = False
            if result & 0xffffffff == 0x80000006:  # STATUS_NO_MORE_FILES
                return names
            if result < 0:
                raise ctypes.WinError(nt.RtlNtStatusToDosError(result))
            data = buffer.raw[:status.Information]
            offset = 0
            while offset < len(data):
                if len(data) - offset < 12:
                    raise ValueError("Resposta inválida ao listar diretório")
                next_offset, _, size = struct.unpack_from("<III", data, offset)
                if size % 2 or offset + 12 + size > len(data):
                    raise ValueError("Nome inválido ao listar diretório")
                name = data[offset + 12:offset + 12 + size].decode("utf-16-le")
                if name not in (".", ".."):
                    names.append(name)
                if not next_offset:
                    break
                if next_offset < 12 + size:
                    raise ValueError("Resposta inválida ao listar diretório")
                offset += next_offset


def set_information(nt, handle, data, size, kind):
    function = nt.NtSetInformationFile
    function.argtypes = (wintypes.HANDLE, ctypes.POINTER(_IoStatus), ctypes.c_void_p, wintypes.ULONG, ctypes.c_int)
    function.restype = ctypes.c_long
    return function(handle, ctypes.byref(_IoStatus()), ctypes.byref(data), size, kind)


def rename_handle(nt, handle, target, replace):
    """Rename an open file to an absolute path."""
    # The NT rename API requires an absolute NT name when RootDirectory
    # is not a directory opened for rename traversal.
    encoded = f"\\??\\{target}".encode("utf-16-le")

    class Rename(ctypes.Structure):
        _fields_ = [("Replace", ctypes.c_ubyte), ("Root", wintypes.HANDLE),
                    ("Length", wintypes.ULONG), ("Name", ctypes.c_ubyte * len(encoded))]
    info = Rename()
    info.Replace, info.Root, info.Length = replace, None, len(encoded)
    info.Name[:] = encoded
    result = set_information(nt, handle, info, Rename.Name.offset + len(encoded), 10)
    if result < 0:
        raise ctypes.WinError(nt.RtlNtStatusToDosError(result))


def delete_handle(nt, handle):
    """Delete an open file when its handles close."""
    return set_information(nt, handle, ctypes.c_ubyte(1), 1, 13)


@contextmanager
def _removable(path):
    """Open a file that is not a link to rename or delete it."""
    with _directory(path.parent) as (kernel, nt, parent):
        handle = _relative(kernel, nt, parent, path.name, False, False, access=0x110080)
        try:
            yield kernel, nt, handle
        finally:
            kernel.CloseHandle(handle)


def delete_entry(path):
    with _removable(path) as (_, nt, handle):
        result = delete_handle(nt, handle)
        if result < 0:
            raise ctypes.WinError(nt.RtlNtStatusToDosError(result))


def move_entry(source, target):
    if any(c in target.name for c in "\\/:\0") or target.name.endswith((" ", ".")):
        raise ValueError("Nome de arquivo inválido")
    with _removable(source) as (kernel, nt, handle), _directory(target.parent) as (_, _, parent):
        rename_handle(nt, handle, final_path(kernel, parent) / target.name, replace=False)
