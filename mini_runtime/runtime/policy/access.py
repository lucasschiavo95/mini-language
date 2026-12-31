"""Process, library and environment permissions of a policy."""
import os
from pathlib import Path

from mini_runtime.lazy import LazyModule
from mini_runtime.runtime.policy.denial import PermissionDenied

shutil = LazyModule("shutil")


class AccessPermissions:
    def command(self, command):
        if not self.commands:
            raise PermissionDenied("processo", command)
        if os.path.isabs(command) and command in self.commands:
            actual = Path(command).resolve()
            if not actual.is_file() or not os.access(actual, os.X_OK):
                raise ValueError(f"Programa não encontrado: {command}")
            return str(actual)
        actual = shutil.which(command)
        if not actual:
            raise ValueError(f"Programa não encontrado: {command}")
        actual = Path(actual).resolve()
        allowed = [shutil.which(x) for x in self.commands]
        if not any(x and Path(x).resolve() == actual for x in allowed):
            raise PermissionDenied("processo", command)
        return str(actual)

    def library(self, name):
        if name not in self.libraries:
            raise PermissionDenied("FFI", name)

    def environment(self, name):
        if name not in self.env:
            raise PermissionDenied("ambiente", name)
