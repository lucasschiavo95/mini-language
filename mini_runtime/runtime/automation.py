"""Operating-system helpers for Mini automation scripts."""
import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

from mini_runtime.runtime.atomic_files import write_atomic
from mini_runtime.runtime.builtin_runtime import CallContext
from mini_runtime.runtime.io_runtime import copy_file_scoped, process
from mini_runtime.runtime.scoped_directories import exists_scoped, list_scoped, make_scoped
from mini_runtime.runtime.stdlib.data import lexical_path
from mini_runtime.semantics.builtin_catalog import AUTOMATION_SIGNATURES
from mini_runtime.semantics.type_algebra import Variant, matches


def exit_program(context, code):
    if not 0 <= code <= 255:
        raise ValueError("Código de saída deve estar entre 0 e 255")
    raise SystemExit(code)


def eprint(context, text):
    print(text, file=sys.stderr)
    return True


def env(context, name):
    value = os.environ.get(name)
    return Variant("Nothing", None) if value is None else Variant("Some", value)


def file_is_file(context, path):
    return exists_scoped(context.path, regular=True) if context.policy else Path(path).is_file()


def file_exists(context, path):
    return exists_scoped(context.path) if context.policy else Path(path).exists()


def glob_files(context, pattern):
    return context.policy.glob(pattern) if context.policy else sorted(glob.glob(pattern, recursive=True))


def write_text_atomic(context, path, text):
    write_atomic(context.path if context.policy else path, text, restricted=bool(context.policy))
    return True


def list_dir(context, path):
    entries = list_scoped(context.path) if context.policy else os.listdir(path or ".")
    return sorted(str(Path(path) / entry) for entry in entries)


def make_dir(context, path):
    if context.policy:
        make_scoped(context.path, context.policy.write)
    else:
        Path(path).mkdir(parents=True, exist_ok=True)
    return True


def copy_file(context, source, target):
    if context.policy:
        copy_file_scoped(*context.path, context.policy, resolved=True)
    else:
        shutil.copy2(source, target)
    return True


def run_process(context, command):
    if not command:
        raise ValueError("Comando vazio")
    code, stdout, stderr = process(command, cancel=context.cancel, policy=context.policy)
    if code:
        raise ValueError(f"Código {code}: {stderr.strip()}")
    return stdout


DIRECT = {
    "exit": exit_program,
    "eprint": eprint,
    "args": lambda context: list(context.argv),
    "cwd": lambda context: str(Path.cwd()),
    "path_name": lambda context, path: lexical_path(path).name,
    "path_parent": lambda context, path: str(Path(path).parent),
    "join_path": lambda context, left, right: str(Path(left) / right),
    "env": env,
    "file_is_file": file_is_file,
    "file_exists": file_exists,
    "glob_files": glob_files,
}
# Failures of these operations become Err instead of stopping the program.
FALLIBLE = {
    "write_text_atomic": write_text_atomic,
    "list_dir": list_dir,
    "make_dir": make_dir,
    "copy_file": copy_file,
    "run_process": run_process,
}


def call(name, values, context):
    params, _ = AUTOMATION_SIGNATURES[name]
    if len(values) != len(params):
        raise ValueError(f"{name} espera {len(params)} argumentos")
    if not all(map(matches, values, params)):
        raise ValueError(f"Argumentos inválidos para {name}")
    context = CallContext(name, values, context)
    if name in DIRECT:
        return DIRECT[name](context, *values)
    try:
        return Variant("Ok", FALLIBLE[name](context, *values))
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        return Variant("Err", str(error))
