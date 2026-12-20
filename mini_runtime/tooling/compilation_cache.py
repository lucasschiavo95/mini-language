"""Content-addressed, verified bytecode cache for incremental builds."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

from mini_runtime.tooling.bytecode import load, save

CACHE_VERSION = 5


def cache_key(source, directory, dependencies, typed, optimize):
    from mini_runtime import __version__
    payload = [CACHE_VERSION, __version__, sys.version_info[:2], str(Path(directory).resolve()),
               source, sorted(dependencies.items()), typed, optimize]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def read_cached(directory, key):
    path = Path(directory) / (key + ".mbc")
    try:
        return load(path)
    except (OSError, ValueError):
        return None


def write_cached(directory, key, code, typed, optimize):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=key + "-", suffix=".tmp", dir=directory)
    os.close(fd)
    try:
        save(temporary, code, typed=typed, optimized=optimize)
        os.replace(temporary, directory / (key + ".mbc"))
    finally:
        Path(temporary).unlink(missing_ok=True)
