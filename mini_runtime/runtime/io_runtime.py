"""Cooperative process and HTTP helpers."""
import os
import subprocess
import tempfile
from time import monotonic

from mini_runtime.runtime.policy import open_url

MAX_OUTPUT = 1_000_000


def read_text_limited(path, limit, policy=None, *, resolved=False):
    from io import TextIOWrapper
    from mini_runtime.runtime.secure_files import open_scoped
    stream = TextIOWrapper(open_scoped(path, "read", policy, resolved=resolved), encoding="utf-8") if policy else open(path, encoding="utf-8")
    with stream:
        text = stream.read(limit + 1)
    if len(text) > limit:
        raise ValueError("Limite de tamanho de string atingido")
    return text


def write_text_scoped(path, text, policy, *, resolved=False):
    from mini_runtime.runtime.secure_files import open_scoped
    with open_scoped(path, "write", policy, resolved=resolved) as stream:
        stream.write(text.encode("utf-8"))


def copy_file_scoped(source, target, policy, *, resolved=False):
    import shutil
    from mini_runtime.runtime.secure_files import open_scoped
    with open_scoped(source, "read", policy, resolved=resolved) as src:
        with open_scoped(target, "write", policy, truncate=False, resolved=resolved) as dst:
            if os.path.samestat(os.fstat(src.fileno()), os.fstat(dst.fileno())):
                raise ValueError("Origem e destino são o mesmo arquivo")
            os.ftruncate(dst.fileno(), 0)
            shutil.copyfileobj(src, dst)


def process(argv, timeout=30, cancel=None, policy=None):
    if policy:
        argv = [policy.command(argv[0]), *argv[1:]]
        timeout = min(timeout, policy.timeout)
    deadline = monotonic() + timeout
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        child = subprocess.Popen(argv, stdout=out, stderr=err, shell=False)
        try:
            while True:
                if cancel and cancel.is_set():
                    raise ValueError("Processo cancelado")
                if max(os.fstat(out.fileno()).st_size, os.fstat(err.fileno()).st_size) > MAX_OUTPUT:
                    raise ValueError("Saída do processo excede 1 MB")
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise ValueError("Tempo limite do processo excedido")
                try:
                    code = child.wait(timeout=min(0.1, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue
            out.seek(0)
            err.seek(0)
            stdout, stderr = out.read(MAX_OUTPUT + 1), err.read(MAX_OUTPUT + 1)
            if max(len(stdout), len(stderr)) > MAX_OUTPUT:
                raise ValueError("Saída do processo excede 1 MB")
            return code, stdout.decode("utf-8", "replace"), stderr.decode("utf-8", "replace")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=2)


def fetch(url, policy=None, cancel=None):
    timeout = policy.timeout if policy else 5
    deadline = monotonic() + timeout
    with open_url(url, policy, timeout) as response:
        chunks, size = [], 0
        while True:
            if cancel and cancel.is_set():
                raise ValueError("Requisição cancelada")
            if monotonic() >= deadline:
                raise ValueError("Tempo limite da requisição excedido")
            chunk = response.read1(65536)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_OUTPUT:
                raise ValueError("Resposta excede 1 MB")
            chunks.append(chunk)
        return b"".join(chunks).decode("utf-8")

