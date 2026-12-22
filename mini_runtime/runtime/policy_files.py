"""File permissions of a policy."""
import fnmatch
import os
from pathlib import Path


def real_path(path):
    """Resolve links. Before Python 3.13, Path.resolve fails on links in a cycle."""
    return Path(os.path.realpath(path))


class FilePermissions:
    def path(self, value, mode):
        target = real_path(Path(value))
        roots = getattr(self, mode)
        if not any(target.is_relative_to(Path(root)) for root in roots):
            raise ValueError(f"Permissão de {mode} negada: {value}")
        return target

    def glob(self, pattern):
        path = Path(pattern)
        if any(char in str(path.parent) for char in "*?[]") or "**" in path.name:
            raise ValueError("Glob com diretórios ou recursão exige acesso irrestrito")
        parent = self.path(path.parent, "read")
        from mini_runtime.runtime.scoped_directories import list_scoped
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
