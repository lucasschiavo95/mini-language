"""Names, arities and fixed signatures of the built-in functions."""
from mini_runtime.runtime.stdlib import NAMES as SCRIPT_NAMES, SIGNATURES as SCRIPT_SIGNATURES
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
    "move_file": (["string", "string"], "Result[bool, string]"),
    "delete_file": (["string"], "Result[bool, string]"),
    "read_line": ([], "Option[string]"),
    "run_process": (["list[string]"], "Result[string, string]"),
}

# It gives the text of a value with a format. No program can write its name.
FORMAT = "(format)"
FROM_JSON = "from_json"
JSON_READ = "(from_json)"  # What from_json becomes once the checker knows the type to read, which is the second argument.
JSON_VALUE = "(json)"  # It gives a value of a literal as json, even if the program has a function named to_json.
COMPARE = "(assert)"  # An assert that tells the compared values, which only mini test creates.
# What each function that reads a json value gives, inside an Option.
JSON_READERS = {"json_as_string": "string", "json_as_int": "int", "json_as_float": "float", "json_as_bool": "bool",
                "json_as_list": "list[json]", "json_keys": "list[string]"}
# Built-ins with a type rule or a runtime check of their own.
CORE_ARITIES = {
    **dict.fromkeys(JSON_READERS, 1),
    **dict.fromkeys(("len", "sqrt", "abs", "Some", "Ok", "Err", "is_some", "is_ok",
                     "unwrap", "unwrap_err", "keys", "upper", "lower", "trim",
                     "read_text", "try_read_text", "parse_int", "parse_float",
                     "assert", "json_parse", "json_stringify", "to_json", FROM_JSON, JSON_VALUE, "http_get", "to_int", "to_float", "to_string", "freeze", "thaw", "fail"), 1),
    "Nothing": 0,
    FORMAT: 5,
    COMPARE: 3,
    **dict.fromkeys(("value_or", "write_text", "get", "json_get", JSON_READ), 2),
}
# Other numbers of arguments that built-ins accept: the base of an integer, and the format of older files, without marks.
OTHER_COUNTS = {("parse_int", 2), (FORMAT, 4)}

AUTOMATION = set(AUTOMATION_SIGNATURES)
TASK_ACTIONS = {"join_task", "cancel_task"}
TASK_STARTERS = {"spawn", "parallel_map"}
# How many arguments the built-ins that call a function receive. The function is the last one.
FUNCTIONAL = {"map": 2, "filter": 2, "sort_by": 2, "any": 2, "all": 2, "count": 2, "reduce": 3}
# The only built-in with named arguments, which are the fields of a structure that change in the copy.
COPY = "copy"
ZIP = "zip"  # Its result has tuples, whose structure the parser declares.
BUILTINS = {*AUTOMATION, *SCRIPT_NAMES, *CORE_ARITIES, *TASK_ACTIONS, *TASK_STARTERS, *FUNCTIONAL, COPY} - {FORMAT, COMPARE, JSON_READ, JSON_VALUE}
# Added after programs could already use these names. A declaration in the program replaces them.
REPLACEABLE_BUILTINS = {"fail", "min", "max", "sort", "slice", "remove", "replace",
                        "insert", "reverse", "find", "values", "round", "floor", "ceil", "as_float",
                        "pow", "random_int", "random_float", "random_item", "random_seed", "shuffle",
                        "regex_test", "regex_find", "regex_find_all", "regex_replace",
                        "sum", "read_line", "move_file", "delete_file", "repeat", "unique", "char_code", "char_from_code",
                        "set", "add", "union", "intersection", "difference",
                        "json_as_float", "json_as_bool", "json_as_list", "json_keys", "to_json", FROM_JSON, ZIP, COPY, *FUNCTIONAL}
RESERVED_BUILTINS = BUILTINS - REPLACEABLE_BUILTINS
# Calls that never come back to the next statement.
ENDING_BUILTINS = {"fail", "exit"}


# Arguments of the built-ins without a table when they are used as values.
OTHER_ARITIES = {"range": 1, "sort": 1, "reverse": 1, "values": 1, "round": 1, "append": 2, "remove": 2, "find": 2,
                 "pow": 2, "min": 2, "max": 2, "repeat": 2, "unique": 1, "random_item": 1, "shuffle": 1, "sum": 1, COPY: 1,
                 "set": 1, "add": 2, "union": 2, "intersection": 2, "difference": 2, ZIP: 2}


def value_arity(name):
    """Return how many arguments a built-in receives when used as a value, or None if it cannot be one."""
    if name == "Nothing":
        return None  # Whoever writes it alone wants the variant, and the error says how.
    if name in SCRIPT_SIGNATURES or name in AUTOMATION_SIGNATURES:
        return len((SCRIPT_SIGNATURES.get(name) or AUTOMATION_SIGNATURES[name])[0])
    return CORE_ARITIES.get(name, OTHER_ARITIES.get(name))


def takes(name, count):
    return count == CORE_ARITIES.get(name) or (name, count) in OTHER_COUNTS


def check_arity(name, count):
    if name not in CORE_ARITIES:
        raise ValueError(f"Função embutida desconhecida: {name}")
    if not takes(name, count):
        raise ValueError(f"Quantidade incorreta de argumentos em {name}")


def automation_type(name, types):
    return check_signature(name, types, AUTOMATION_SIGNATURES)
