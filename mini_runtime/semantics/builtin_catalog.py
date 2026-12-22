"""Names, arities and fixed signatures of the built-in functions."""
from mini_runtime.runtime.stdlib import NAMES as SCRIPT_NAMES
from mini_runtime.semantics.type_algebra import check_signature

AUTOMATION_SIGNATURES = {
    "write_text_atomic": (["string", "string"], "Result[bool, string]"),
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

# Built-ins with a type rule or a runtime check of their own.
CORE_ARITIES = {
    **dict.fromkeys(("len", "sqrt", "abs", "Some", "Ok", "Err", "is_some", "is_ok",
                     "unwrap", "unwrap_err", "keys", "upper", "lower", "trim",
                     "read_text", "try_read_text", "parse_int", "parse_float",
                     "assert", "json_parse", "json_stringify", "json_as_string",
                     "json_as_int", "http_get", "to_int", "to_float", "to_string", "freeze", "thaw", "fail"), 1),
    "Nothing": 0,
    **dict.fromkeys(("value_or", "write_text", "get", "json_get", "min", "max"), 2),
}

AUTOMATION = set(AUTOMATION_SIGNATURES)
TASK_ACTIONS = {"join_task", "cancel_task"}
TASK_STARTERS = {"spawn", "parallel_map"}
BUILTINS = {*AUTOMATION, *SCRIPT_NAMES, *CORE_ARITIES, *TASK_ACTIONS, *TASK_STARTERS}
# Added after programs could already use these names. A declaration in the program replaces them.
REPLACEABLE_BUILTINS = {"fail", "min", "max", "sort", "slice", "remove", "replace",
                        "insert", "reverse", "find", "values", "round", "floor", "ceil", "as_float"}
RESERVED_BUILTINS = BUILTINS - REPLACEABLE_BUILTINS
# Calls that never come back to the next statement.
ENDING_BUILTINS = {"fail", "exit"}


def check_arity(name, count):
    if name not in CORE_ARITIES:
        raise ValueError(f"Função embutida desconhecida: {name}")
    if count != CORE_ARITIES[name]:
        raise ValueError(f"Quantidade incorreta de argumentos em {name}")


def automation_type(name, types):
    return check_signature(name, types, AUTOMATION_SIGNATURES)
