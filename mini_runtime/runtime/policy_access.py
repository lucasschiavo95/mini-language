"""Process, library and environment permissions of a policy."""
import os
import shutil
from pathlib import Path


class AccessPermissions:
    def command(self, command):
        if os.path.isabs(command) and command in self.commands:
            actual = Path(command).resolve()
            if not actual.is_file() or not os.access(actual, os.X_OK):
                raise ValueError("Executável não encontrado")
            return str(actual)
        actual = shutil.which(command)
        if not actual:
            raise ValueError("Executável não encontrado")
        actual = Path(actual).resolve()
        allowed = [shutil.which(x) for x in self.commands]
        if not any(x and Path(x).resolve() == actual for x in allowed):
            raise ValueError("Permissão de processo negada")
        return str(actual)

    def library(self, name):
        if name not in self.libraries:
            raise ValueError("Permissão de FFI negada")

    def environment(self, name):
        if name not in self.env:
            raise ValueError("Permissão de ambiente negada")
