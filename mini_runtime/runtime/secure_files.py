"""Open policy-controlled files without following substituted path components."""
import os
from pathlib import Path


def _windows_final_path(fd):
    import msvcrt
    from mini_runtime.runtime.windows_files import _api, final_path
    return final_path(_api()[0], msvcrt.get_osfhandle(fd))


def _allowed(path, roots):
    return any(path.is_relative_to(Path(root)) for root in roots)


def open_scoped(value, mode, policy, *, truncate=True, resolved=False):
    """Return a binary stream. Validate before reading or truncating its handle."""
    if mode not in ("read", "write"):
        raise ValueError("Modo de arquivo inválido")
    if resolved:
        path = Path(value)
        if not path.is_absolute() or ".." in path.parts or not _allowed(path, getattr(policy, mode)):
            raise ValueError(f"Permissão de {mode} negada: {value}")
    else:
        path = policy.path(value, mode)
    if os.name == "nt":
        import stat
        from mini_runtime.runtime.windows_files import open_windows
        stream = open_windows(path, mode)
        try:
            if not _allowed(_windows_final_path(stream.fileno()), getattr(policy, mode)):
                raise ValueError(f"Permissão de {mode} negada: {value}")
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("Acesso exige arquivo regular")
            if mode == "write" and truncate:
                os.ftruncate(stream.fileno(), 0)
            return stream
        except BaseException:
            stream.close()
            raise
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
