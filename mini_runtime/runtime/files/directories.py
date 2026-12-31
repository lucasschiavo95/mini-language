"""Directory operations using pinned handles when a policy is active."""
from contextlib import contextmanager
import os
from pathlib import Path
import stat


def _absolute_path(path):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Acesso restrito exige caminho absoluto sem ..")
    return path


@contextmanager
def posix_directory(path, create=False, roots=()):
    """Open a directory one component at a time, refusing links."""
    path = _absolute_path(path)
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        raise ValueError("Acesso restrito a diretórios indisponível")
    fd = os.open(path.anchor, os.O_RDONLY | os.O_DIRECTORY)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    current = Path(path.anchor)
    try:
        for part in path.parts[1:]:
            current /= part
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if not create or not any(current.is_relative_to(Path(root)) for root in roots):
                    raise
                try:
                    os.mkdir(part, dir_fd=fd)
                except FileExistsError:
                    pass
                child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def list_scoped(path):
    path = _absolute_path(path)
    if os.name == "nt":
        from mini_runtime.runtime.files.windows_directories import list_directory
        return list_directory(path)
    if os.name == "posix":
        with posix_directory(path) as fd:
            return os.listdir(fd)
    raise ValueError("Acesso restrito a diretórios indisponível")


def make_scoped(path, roots):
    path = _absolute_path(path)
    roots = tuple(_absolute_path(root) for root in roots)
    if not any(path.is_relative_to(root) for root in roots):
        raise ValueError("Diretório fora das raízes de escrita")
    if os.name == "nt":
        from mini_runtime.runtime.files.windows_directories import make_directory
        make_directory(path, roots)
    elif os.name == "posix":
        with posix_directory(path, create=True, roots=roots):
            pass
    else:
        raise ValueError("Acesso restrito a diretórios indisponível")


def kind_scoped(path):
    """Return a file mode without following a substituted final link."""
    path = _absolute_path(path)
    if os.name == "nt":
        from mini_runtime.runtime.files.windows_directories import file_mode
        return file_mode(path)
    if os.name == "posix":
        if path == Path(path.anchor):
            with posix_directory(path) as fd:
                return os.fstat(fd).st_mode
        with posix_directory(path.parent) as fd:
            info = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISLNK(info.st_mode):
                raise ValueError("O caminho é um link, que a política não permite")
            return info.st_mode
    raise ValueError("Acesso restrito a diretórios indisponível")


def exists_scoped(path, regular=False):
    try:
        mode = kind_scoped(path)
        return stat.S_ISREG(mode) if regular else True
    except (FileNotFoundError, NotADirectoryError):
        return False
