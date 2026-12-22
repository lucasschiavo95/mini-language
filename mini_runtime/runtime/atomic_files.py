"""Atomic UTF-8 replacement, using pinned directories in restricted mode."""
import os
import tempfile
from pathlib import Path
from uuid import uuid4


def write_atomic(path, text, *, restricted):
    path = Path(path)
    data = text.encode("utf-8")
    if not restricted:
        fd, name = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, path)
        finally:
            try:
                os.unlink(name)
            except FileNotFoundError:
                pass
        return
    if not path.is_absolute() or not path.name or ".." in path.parts:
        raise ValueError("Caminho de escrita inválido")
    if os.name == "nt":
        _windows_write(path, data)
        return
    from mini_runtime.runtime.scoped_directories import _posix_directory
    with _posix_directory(path.parent) as directory:
        name = ".mini-" + uuid4().hex
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, path.name, src_dir_fd=directory, dst_dir_fd=directory)
        finally:
            try:
                os.unlink(name, dir_fd=directory)
            except FileNotFoundError:
                pass


def _windows_write(path, data):
    import ctypes
    import msvcrt
    from ctypes import wintypes
    from mini_runtime.runtime.windows_directories import _directory
    from mini_runtime.runtime.windows_files import _IoStatus, _ObjectAttributes, _UnicodeString, final_path

    name = ".mini-" + uuid4().hex
    if any(c in path.name for c in "\\/:\0") or path.name.endswith((" ", ".")):
        raise ValueError("Nome de arquivo inválido")
    with _directory(path.parent) as (kernel, nt, parent):
        buffer = ctypes.create_unicode_buffer(name)
        size = len(name.encode("utf-16-le"))
        string = _UnicodeString(size, size + 2, ctypes.cast(buffer, wintypes.LPWSTR))
        attrs = _ObjectAttributes(ctypes.sizeof(_ObjectAttributes), parent, ctypes.pointer(string), 0x40, None, None)
        status, handle = _IoStatus(), wintypes.HANDLE()
        result = nt.NtCreateFile(ctypes.byref(handle), 0x110082, ctypes.byref(attrs), ctypes.byref(status),
                                 None, 0x80, 3, 2, 0x200060, None, 0)
        if result < 0:
            raise ctypes.WinError(nt.RtlNtStatusToDosError(result))
        set_info = nt.NtSetInformationFile
        set_info.argtypes = (wintypes.HANDLE, ctypes.POINTER(_IoStatus), ctypes.c_void_p, wintypes.ULONG, ctypes.c_int)
        set_info.restype = ctypes.c_long
        fd = None
        renamed = False
        try:
            fd = msvcrt.open_osfhandle(handle.value, os.O_BINARY | os.O_WRONLY)
            with os.fdopen(fd, "wb", closefd=False) as stream:
                stream.write(data)
                stream.flush()
                os.fsync(fd)
            # The NT rename API requires an absolute NT name when RootDirectory
            # is not a directory opened for rename traversal.
            target = "\\??\\" + str(final_path(kernel, parent) / path.name)
            encoded = target.encode("utf-16-le")

            class Rename(ctypes.Structure):
                _fields_ = [("Replace", ctypes.c_ubyte), ("Root", wintypes.HANDLE),
                            ("Length", wintypes.ULONG), ("Name", ctypes.c_ubyte * len(encoded))]
            info = Rename()
            info.Replace, info.Root, info.Length = 1, None, len(encoded)
            info.Name[:] = encoded
            result = set_info(handle, ctypes.byref(status), ctypes.byref(info), Rename.Name.offset + len(encoded), 10)
            if result < 0:
                raise ctypes.WinError(nt.RtlNtStatusToDosError(result))
            renamed = True
        finally:
            if not renamed:
                delete = ctypes.c_ubyte(1)
                set_info(handle, ctypes.byref(status), ctypes.byref(delete), ctypes.sizeof(delete), 13)
            if fd is None:
                kernel.CloseHandle(handle)
            else:
                os.close(fd)
