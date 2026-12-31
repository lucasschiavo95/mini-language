"""Moving and deleting files. A move never replaces a file, and a deletion never follows a link."""
import errno
import os
import stat
from pathlib import Path

from mini_runtime.lazy import LazyModule
from mini_runtime.runtime.files.directories import exists_scoped, kind_scoped, posix_directory

shutil = LazyModule("shutil")


def folder_error(path):
    return ValueError(f"É uma pasta, e não um arquivo: {path}")


def taken_error(path):
    return ValueError(f"O destino já existe: {path}")


def delete_file(path):
    if os.path.isdir(path) and stat.S_ISDIR(os.lstat(path).st_mode):
        raise folder_error(path)
    os.unlink(path)


def move_file(source, target):
    mode = os.lstat(source).st_mode
    if stat.S_ISDIR(mode):
        raise folder_error(source)
    if os.path.isdir(target):
        target = os.path.join(target, os.path.basename(source))
    elif target.endswith(("/", os.sep)):
        raise ValueError(f"A pasta de destino não existe: {target}")
    if os.path.lexists(target):
        if os.path.exists(source) and os.path.exists(target) and os.path.samefile(source, target):
            raise ValueError("Origem e destino são o mesmo arquivo")
        raise taken_error(target)
    try:
        os.rename(source, target)
    except OSError as error:
        if error.errno != errno.EXDEV or not (stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
            raise
        _move_to_other_disk(lambda: shutil.copy2(source, target, follow_symlinks=False), lambda: os.unlink(source), lambda: os.unlink(target))


def _move_to_other_disk(copy, delete_source, delete_target):
    """Copy a file and delete the original. A failure leaves only the original."""
    try:
        copy()
        delete_source()
    except BaseException:
        try:
            delete_target()
        except OSError:
            pass
        raise


def delete_scoped(path):
    """Delete a regular file through its pinned directory."""
    path = Path(path)
    _require_file(path)
    if os.name == "nt":
        from mini_runtime.runtime.files.windows_directories import delete_entry
        delete_entry(path)
        return
    with posix_directory(path.parent) as directory:
        os.unlink(path.name, dir_fd=directory)


def move_scoped(source, target, policy):
    """Move a regular file between pinned directories. The policy already allowed both paths."""
    source, target = Path(source), Path(target)
    _require_file(source)
    if exists_scoped(target) and stat.S_ISDIR(kind_scoped(target)):
        target /= source.name
    if exists_scoped(target):
        raise taken_error(target)
    try:
        if os.name == "nt":
            from mini_runtime.runtime.files.windows_directories import move_entry
            move_entry(source, target)
        else:
            with posix_directory(source.parent) as origin, posix_directory(target.parent) as destination:
                os.rename(source.name, target.name, src_dir_fd=origin, dst_dir_fd=destination)
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        from mini_runtime.runtime.io_runtime import copy_file_scoped
        _move_to_other_disk(lambda: copy_file_scoped(source, target, policy, resolved=True), lambda: delete_scoped(source), lambda: delete_scoped(target))


def _require_file(path):
    mode = kind_scoped(path)
    if stat.S_ISDIR(mode):
        raise folder_error(path)
    if not stat.S_ISREG(mode):
        raise ValueError("Acesso exige arquivo regular")
