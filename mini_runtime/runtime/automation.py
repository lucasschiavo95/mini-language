"""Operating-system helpers for Mini automation scripts."""
import errno
import glob
import os
import stat
import sys
import threading
from pathlib import Path

from mini_runtime.frontend.diagnostics import counted
from mini_runtime.lazy import LazyModule
from mini_runtime.runtime.builtin_runtime import CallContext
from mini_runtime.runtime.files.atomic import write_atomic
from mini_runtime.runtime.files.directories import exists_scoped, list_scoped, make_scoped
from mini_runtime.runtime.files import moving
from mini_runtime.runtime.io_runtime import copy_file_scoped, process
from mini_runtime.runtime.policy.denial import PermissionDenied
from mini_runtime.runtime.stdlib.data import lexical_path
from mini_runtime.runtime.system_errors import explain, explain_program
from mini_runtime.semantics.builtin_catalog import AUTOMATION_SIGNATURES
from mini_runtime.semantics.type_algebra import Variant, matches

shutil = LazyModule("shutil")
subprocess = LazyModule("subprocess")

READING = threading.Lock()  # Two tasks cannot read the input at the same time.


def exit_program(context, code):
    if not 0 <= code <= 255:
        raise ValueError("Código de saída deve estar entre 0 e 255")
    raise SystemExit(code)


def eprint(context, text):
    print(text, file=sys.stderr)
    return True


def read_line(context):
    """Return the next line of the input without its end, or Nothing after the last one."""
    sys.stdout.flush()
    with READING:
        line = sys.stdin.readline(context.max_string + 3) if sys.stdin else ""
    if not line:
        return Variant("Nothing", None)
    line = line.removesuffix("\n").removesuffix("\r")
    if len(line) > context.max_string:
        raise ValueError("Limite de tamanho de string atingido")
    if any("\ud800" <= character <= "\udfff" for character in line):
        raise ValueError("read_line exige texto UTF-8")
    return Variant("Some", line)


def env(context, name):
    value = os.environ.get(name)
    if value is None:
        return Variant("Nothing", None)
    try:
        value.encode()
    except UnicodeEncodeError:
        raise ValueError("env exige texto UTF-8") from None
    return Variant("Some", value)


def file_is_file(context, path):
    return exists_scoped(context.path, regular=True) if context.policy else os.path.isfile(Path(path))


def file_exists(context, path):
    return exists_scoped(context.path) if context.policy else os.path.exists(Path(path))


def glob_files(context, pattern):
    return context.policy.glob(pattern) if context.policy else sorted(glob.glob(pattern, recursive=True))


def write_text_atomic(context, path, text):
    if not context.policy and os.path.isdir(path or "."):
        raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), path)
    try:
        write_atomic(context.path if context.policy else path, text, restricted=bool(context.policy))
    except OSError as error:
        if error.errno is None:
            raise
        # The error names the temporary file, which the program does not know.
        code = getattr(error, "winerror", None)
        raise OSError(error.errno, error.strerror, path, *([] if code is None else [code])) from None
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


def copy_unrestricted(source, target):
    """Copy a file with its times and permissions, and the same errors in every system and version of Python."""
    if os.path.isdir(target):
        target = os.path.join(target, os.path.basename(source))
    if any(os.path.exists(path) and stat.S_ISFIFO(os.stat(path).st_mode) for path in (source, target)):
        raise ValueError("copy_file não copia pipes")
    with open(source, "rb"):
        if target.endswith(("/", os.sep)):
            raise ValueError(f"A pasta de destino não existe: {target}")
        if os.path.exists(target) and os.path.samefile(source, target):
            raise ValueError("Origem e destino são o mesmo arquivo")
    with open(target, "ab"):
        pass
    shutil.copy2(source, target)


def copy_file(context, source, target):
    if context.policy:
        copy_file_scoped(*context.path, context.policy, resolved=True)
    else:
        copy_unrestricted(source, target)
    return True


def move_file(context, source, target):
    if context.policy:
        moving.move_scoped(*context.path, context.policy)
    else:
        moving.move_file(source, target)
    return True


def delete_file(context, path):
    if context.policy:
        moving.delete_scoped(context.path)
    else:
        moving.delete_file(path)
    return True


def run_process(context, command):
    if not command or not command[0]:
        raise ValueError("Comando vazio")
    try:
        code, stdout, stderr = process(command, cancel=context.cancel, policy=context.policy)
    except OSError as error:
        raise ValueError(explain_program(error, command[0])) from None
    if code:
        raise ValueError(f"Código {code}: {stderr.strip()}")
    return stdout


DIRECT = {
    "exit": exit_program,
    "eprint": eprint,
    "args": lambda context: list(context.argv),
    "cwd": lambda context: str(Path.cwd()),
    "path_name": lambda context, path: lexical_path(path).name,
    "path_parent": lambda context, path: str(lexical_path(path).parent),
    "join_path": lambda context, left, right: str(Path(left) / right),
    "env": env,
    "read_line": read_line,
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
    "move_file": move_file,
    "delete_file": delete_file,
    "run_process": run_process,
}


def call(name, values, context):
    params, _ = AUTOMATION_SIGNATURES[name]
    if len(values) != len(params):
        raise ValueError(f"{name} espera {counted(len(params), 'argumento')}")
    if not all(map(matches, values, params)):
        raise ValueError(f"Argumentos inválidos para {name}")
    context = CallContext(name, values, context)
    if name in DIRECT:
        try:
            return DIRECT[name](context, *values)
        except OSError as error:
            raise ValueError(explain(error)) from None
    try:
        return Variant("Ok", FALLIBLE[name](context, *values))
    except PermissionDenied:
        raise
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        # With a policy, the system only sees the last name of the path.
        return Variant("Err", explain(error, values[0] if context.policy and name not in ("copy_file", "move_file", "run_process") else None))
