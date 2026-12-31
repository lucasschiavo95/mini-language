"""File permissions of a policy."""
import fnmatch
import os
from pathlib import Path

from mini_runtime.runtime.policy.denial import PermissionDenied
from mini_runtime.runtime.system_errors import explain


def real_path(path):
    """Resolve links. Before Python 3.13, Path.resolve fails on links in a cycle."""
    try:
        return Path(os.path.realpath(path))
    except ValueError as error:
        raise ValueError(explain(error)) from None


class FilePermissions:
    def path(self, value, mode):
        target = real_path(Path(value))
        roots = getattr(self, mode)
        if not any(target.is_relative_to(Path(root)) for root in roots):
            raise PermissionDenied(mode, value)
        return target

    def entry(self, value, *modes):
        """Return the allowed path of a file to move or delete, without following it when it is a link."""
        path = Path(value)
        target = real_path(path) if path.name in ("", "..") else real_path(path.parent) / path.name
        for mode in modes:
            if not any(target.is_relative_to(Path(root)) for root in getattr(self, mode)):
                raise PermissionDenied(mode, value)
        return target

    def glob(self, pattern):
        path = Path(pattern)
        if any(char in str(path.parent) for char in "*?[]") or "**" in path.name:
            raise ValueError("Glob com diretórios ou recursão exige acesso irrestrito")
        parent = self.path(path.parent, "read")
        from mini_runtime.runtime.files.directories import list_scoped
        try:
            names = list_scoped(parent)
        except (FileNotFoundError, NotADirectoryError):
            return []  # Same result as an unrestricted search.
        result = []
        for name in names:
            if fnmatch.fnmatchcase(name, path.name):
                entry = parent / name
                self.path(entry, "read")
                result.append(str(path.parent / name))
        return sorted(result)
