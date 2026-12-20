"""Open policy-controlled files without following substituted path components."""
import os
from pathlib import Path


def _windows_final_path(fd):
    import ctypes
    import msvcrt
    from ctypes import wintypes

    function = ctypes.WinDLL("kernel32", use_last_error=True).GetFinalPathNameByHandleW
    function.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    function.restype = wintypes.DWORD
    handle = msvcrt.get_osfhandle(fd)
    size = function(handle, None, 0, 0)
    if not size:
        raise OSError(ctypes.get_last_error(), "Não foi possível verificar o arquivo")
    buffer = ctypes.create_unicode_buffer(size + 1)
    length = function(handle, buffer, len(buffer), 0)
    if not length or length >= len(buffer):
        raise OSError(ctypes.get_last_error(), "Não foi possível verificar o arquivo")
    value = buffer.value
    if value.startswith("\\\\?\\UNC\\"):
        value = "\\\\" + value[8:]
    elif value.startswith("\\\\?\\"):
        value = value[4:]
    return Path(value)


def _allowed(path, roots):
    return any(path.is_relative_to(Path(root)) for root in roots)


def open_scoped(value, mode, policy, *, truncate=True):
    """Return a binary stream. Validate before reading or truncating its handle."""
    if mode not in ("read", "write"):
        raise ValueError("Modo de arquivo inválido")
    path = policy.path(value, mode)
    flags = os.O_RDONLY if mode == "read" else os.O_WRONLY | os.O_CREAT
    flags |= getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    fd = None
    try:
        if os.name == "posix" and hasattr(os, "O_NOFOLLOW") and os.open in os.supports_dir_fd:
            directory = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
            try:
                for part in path.parts[1:-1]:
                    next_directory = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                             dir_fd=directory)
                    os.close(directory)
                    directory = next_directory
                fd = os.open(path.name, flags | os.O_NOFOLLOW, 0o666, dir_fd=directory)
            finally:
                os.close(directory)
        elif os.name == "nt":
            fd = os.open(path, flags, 0o666)
            if not _allowed(_windows_final_path(fd), getattr(policy, mode)):
                raise ValueError(f"Permissão de {mode} negada: {value}")
        else:
            raise ValueError("Acesso restrito a arquivos indisponível nesta plataforma")
        import stat
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Acesso exige arquivo regular")
        if mode == "write" and truncate:
            os.ftruncate(fd, 0)
        stream = os.fdopen(fd, "rb" if mode == "read" else "wb")
        fd = None
        return stream
    finally:
        if fd is not None:
            os.close(fd)
