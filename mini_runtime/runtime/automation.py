"""Operating-system helpers for Mini automation scripts."""
import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

from mini_runtime.semantics.typesystem import Variant


SIGNATURES = {
    "args": ([], "list[string]"),
    "exit": (["int"], "bool"),
    "eprint": (["string"], "bool"),
    "cwd": ([], "string"),
    "path_name": (["string"], "string"),
    "path_parent": (["string"], "string"),
    "file_is_file": (["string"], "bool"),
    "env": (["string"], "Option[string]"),
    "join_path": (["string", "string"], "string"),
    "file_exists": (["string"], "bool"),
    "list_dir": (["string"], "Result[list[string], string]"),
    "glob_files": (["string"], "list[string]"),
    "make_dir": (["string"], "Result[bool, string]"),
    "copy_file": (["string", "string"], "Result[bool, string]"),
    "run_process": (["list[string]"], "Result[string, string]"),
}


def typecheck(name, types):
    from mini_runtime.semantics.typesystem import compatible
    params, result = SIGNATURES[name]
    if len(types) != len(params) or any(not compatible(a, b) for a, b in zip(types, params)):
        raise ValueError(f"{name} exige ({', '.join(params)})")
    return result


def call(name, values, context):
    params, _ = SIGNATURES[name]
    if len(values) != len(params):
        raise ValueError(f"{name} espera {len(params)} argumentos")
    from mini_runtime.semantics.typesystem import matches
    if any(not matches(value, expected) for value, expected in zip(values, params)):
        raise ValueError(f"Argumentos inválidos para {name}")
    from mini_runtime.runtime.policy import check_builtin
    budget = (context or {}).get('_budget')
    policy = budget.limits.policy if budget else None
    checked_path = check_builtin(name, values, policy)
    if name == "exit":
        if not 0 <= values[0] <= 255:
            raise ValueError("Código de saída deve estar entre 0 e 255")
        raise SystemExit(values[0])
    if name == "eprint":
        print(values[0], file=sys.stderr)
        return True
    if name == "args":
        return list((context or {}).get("argv", []))
    if name == "cwd":
        return str(Path.cwd())
    if name == "path_name":
        return Path(values[0]).name
    if name == "path_parent":
        return str(Path(values[0]).parent)
    if name == "file_is_file":
        return Path(values[0]).is_file()
    if name == "env":
        value = os.environ.get(values[0])
        return Variant("Nothing", None) if value is None else Variant("Some", value)
    if name == "join_path":
        return str(Path(values[0]) / values[1])
    if name == "file_exists":
        return Path(values[0]).exists()
    if name == "glob_files":
        if policy:
            return policy.glob(values[0])
        return sorted(glob.glob(values[0], recursive=True))
    try:
        if name == "list_dir":
            return Variant("Ok", sorted(str(p) for p in Path(values[0]).iterdir()))
        if name == "make_dir":
            Path(values[0]).mkdir(parents=True, exist_ok=True)
            return Variant("Ok", True)
        if name == "copy_file":
            if policy:
                from mini_runtime.runtime.io_runtime import copy_file_scoped
                copy_file_scoped(*checked_path, policy, resolved=True)
            else:
                shutil.copy2(values[0], values[1])
            return Variant("Ok", True)
        if name == "run_process":
            if not values[0]:
                return Variant("Err", "Comando vazio")
            from mini_runtime.runtime.io_runtime import process
            code, stdout, stderr = process(values[0], cancel=(context or {}).get('_cancel_event'), policy=policy)
            if code:
                return Variant("Err", f"Código {code}: {stderr.strip()}")
            return Variant("Ok", stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        return Variant("Err", str(error))
    raise ValueError(f"Operação desconhecida: {name}")





