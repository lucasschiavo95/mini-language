"""Cooperative process and HTTP helpers."""
import os
from io import TextIOWrapper
from time import monotonic

from mini_runtime.lazy import LazyModule
from mini_runtime.runtime.files.secure import open_scoped
from mini_runtime.runtime.processes.tree import managed_process

shutil = LazyModule("shutil")
subprocess = LazyModule("subprocess")
tempfile = LazyModule("tempfile")

MAX_OUTPUT = 1_000_000


def read_text_limited(path, limit, policy=None, *, resolved=False):
    if policy:
        stream = TextIOWrapper(open_scoped(path, "read", policy, resolved=resolved), encoding="utf-8")
    else:
        stream = open(path, encoding="utf-8")
    with stream:
        try:
            text = stream.read(limit + 1)
        except UnicodeDecodeError:
            raise ValueError("O arquivo não está em UTF-8") from None
    if len(text) > limit:
        raise ValueError("Limite de tamanho de string atingido")
    return text


def write_text_scoped(path, text, policy, *, resolved=False):
    with open_scoped(path, "write", policy, resolved=resolved) as stream:
        stream.write(text.encode("utf-8"))


def copy_file_scoped(source, target, policy, *, resolved=False):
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
        with managed_process(argv, out, err) as child:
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


def fetch(url, policy=None, cancel=None):
    # Loading HTTP support is slow and most programs do not use it.
    from http.client import HTTPException
    from mini_runtime.runtime.policy.http import open_url
    timeout = policy.timeout if policy else 5
    deadline = monotonic() + timeout
    data = bytearray()
    try:
        with open_url(url, policy, timeout) as response:
            while True:
                if cancel and cancel.is_set():
                    raise ValueError("Requisição cancelada")
                if monotonic() >= deadline:
                    raise ValueError("Tempo limite da requisição excedido")
                chunk = response.read1(65536)
                if not chunk:
                    break
                data += chunk
                if len(data) > MAX_OUTPUT:
                    raise ValueError("Resposta excede 1 MB")
    except HTTPException as error:
        raise ValueError(f"Resposta HTTP inválida: {error}") from None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("A resposta não está em UTF-8") from None
