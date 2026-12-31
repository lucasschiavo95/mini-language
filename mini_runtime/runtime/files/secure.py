"""Open policy-controlled files without following substituted path components."""
import os
import stat
from pathlib import Path

from mini_runtime.runtime.files.directories import posix_directory
from mini_runtime.runtime.policy.denial import PermissionDenied


def _windows_final_path(fd):
    import msvcrt
    from mini_runtime.runtime.files.windows import _api, final_path
    return final_path(_api()[0], msvcrt.get_osfhandle(fd))


def _allowed(path, roots):
    return any(path.is_relative_to(Path(root)) for root in roots)


def open_scoped(value, mode, policy, *, truncate=True, resolved=False):
    """Return a binary stream. Validate before reading or truncating its handle."""
    if mode not in ("read", "write"):
        raise ValueError("Modo de arquivo inválido")
    roots = getattr(policy, mode)
    if resolved:
        path = Path(value)
        if not path.is_absolute() or ".." in path.parts or not _allowed(path, roots):
            raise PermissionDenied(mode, value)
    else:
        path = policy.path(value, mode)
    if os.name == "nt":
        from mini_runtime.runtime.files.windows import open_windows
        stream = open_windows(path, mode)
    else:
        stream = _open_posix(path, mode)
    try:
        if os.name == "nt" and not _allowed(_windows_final_path(stream.fileno()), roots):
            raise PermissionDenied(mode, value)
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Acesso exige arquivo regular")
        if mode == "write" and truncate:
            os.ftruncate(stream.fileno(), 0)
        return stream
    except BaseException:
        stream.close()
        raise


def _open_posix(path, mode):
    access = os.O_RDONLY if mode == "read" else os.O_WRONLY | os.O_CREAT
    with posix_directory(path.parent) as directory:
        # Do not wait for the other end of a named pipe.
        fd = os.open(path.name, access | os.O_NONBLOCK | os.O_NOFOLLOW, 0o666, dir_fd=directory)
    # Python refuses to wrap a directory, so check it before creating the stream.
    if stat.S_ISDIR(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError("Acesso exige arquivo regular")
    return os.fdopen(fd, "rb" if mode == "read" else "wb")
