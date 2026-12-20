"""Optional capability checks for Mini runtime operations."""
import glob
import fnmatch
import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


@dataclass(frozen=True)
class Policy:
    read: tuple = ()
    write: tuple = ()
    hosts: tuple = ()
    commands: tuple = ()
    libraries: tuple = ()
    env: tuple = ()
    timeout: float = 30.0

    def __post_init__(self):
        # Pin allowed roots when the policy is created.
        for name in ("read", "write"):
            object.__setattr__(self, name, tuple(str(Path(root).resolve()) for root in getattr(self, name)))

    @classmethod
    def load(cls, filename):
        path = Path(filename).resolve()
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        names = ("read", "write", "hosts", "commands", "libraries", "env")
        if not isinstance(data, dict) or set(data) - set(names) - {"timeout"}:
            raise ValueError("Política inválida")
        values = {}
        for name in names:
            items = data.get(name, [])
            if not isinstance(items, list) or any(type(x) is not str or not x for x in items):
                raise ValueError(f"Lista inválida na política: {name}")
            if name in ("read", "write"):
                items = [str((path.parent / x).resolve()) for x in items]
            if name == "commands":
                items = [str((path.parent / x).resolve()) if "/" in x or "\\" in x else x for x in items]
            if name == "hosts":
                items = [x.lower() for x in items]
            values[name] = tuple(items)
        timeout = data.get("timeout", 30)
        if type(timeout) not in (int, float) or not 0 < timeout <= 3600:
            raise ValueError("Timeout deve estar entre 0 e 3600 segundos")
        return cls(**values, timeout=timeout)

    def path(self, value, mode):
        target = Path(value).resolve()
        roots = getattr(self, mode)
        if not any(target.is_relative_to(Path(root)) for root in roots):
            raise ValueError(f"Permissão de {mode} negada: {value}")
        return target

    def glob(self, pattern):
        path = Path(pattern)
        if any(char in str(path.parent) for char in "*?[]") or "**" in path.name:
            raise ValueError("Glob com diretórios ou recursão exige acesso irrestrito")
        parent = self.path(path.parent, "read")
        result = []
        for entry in parent.iterdir():
            if fnmatch.fnmatchcase(entry.name, path.name):
                self.path(entry, "read")
                result.append(str(path.parent / entry.name))
        return sorted(result)

    def url(self, url):
        parsed = urlsplit(url)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username
                or parsed.password or parsed.hostname.lower() not in self.hosts):
            raise ValueError("Permissão de rede negada")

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


class CheckedRedirect(HTTPRedirectHandler):
    def __init__(self, policy):
        self.policy = policy

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.policy.url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(url, policy=None, timeout=5):
    from urllib.request import urlopen
    if not policy:
        return urlopen(url, timeout=timeout)
    policy.url(url)
    return build_opener(CheckedRedirect(policy)).open(url, timeout=min(timeout, policy.timeout))


def check_builtin(name, args, policy):
    if not policy:
        return
    if name in ("read_text", "try_read_text", "file_exists", "file_is_file", "list_dir", "write_text", "make_dir", "copy_file", "http_get", "env") and (not args or type(args[0]) is not str):
        raise ValueError(f"{name} exige string")
    if name in ("read_text", "try_read_text", "file_exists", "file_is_file", "list_dir"):
        return policy.path(args[0], "read")
    elif name in ("write_text", "make_dir"):
        return policy.path(args[0], "write")
    elif name == "copy_file":
        return policy.path(args[0], "read"), policy.path(args[1], "write")
    elif name == "glob_files":
        return  # The automation implementation performs the bounded directory scan.
    elif name == "http_get":
        policy.url(args[0])
    elif name == "env":
        policy.environment(args[0])

