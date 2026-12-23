"""Content-addressed, verified bytecode cache for incremental builds."""
import hashlib
import json
from pathlib import Path
import sys

from mini_runtime.bytecode.format import dump, load
from mini_runtime.runtime.files.atomic import replace_file

CACHE_VERSION = 10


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
    replace_file(directory / (key + ".mbc"), dump(code, typed, optimize))
