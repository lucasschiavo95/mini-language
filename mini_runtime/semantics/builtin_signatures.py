"""Static type checking for built-in functions."""
from mini_runtime.runtime.stdlib import typecheck as script_type
from mini_runtime.semantics.builtin_catalog import AUTOMATION, FORMAT, JSON_READERS, JSON_VALUE, SCRIPT_NAMES, TASK_ACTIONS, automation_type, check_arity
from mini_runtime.semantics.type_algebra import PRIMITIVES, compatible, freezable, generic, list_type, split_type

RULES = {}

# These built-ins accept only strings and always return the same type.
TEXT_RESULTS = {
    "parse_int": "Result[int, string]",
    "parse_float": "Result[float, string]",
    "try_read_text": "Result[string, string]",
    "json_parse": "Result[json, string]",
    "http_get": "Result[string, string]",
}
STRINGS_RESULTS = {**dict.fromkeys(("upper", "lower", "trim", "read_text"), "string"), "write_text": "bool", "fail": "bool"}
JSON_WRITERS = {"json_stringify": "string", "to_json": "json", JSON_VALUE: "json"}  # The checker knows which types they accept.
CONVERSIONS = {"to_int": "int", "to_float": "float", "to_string": "string"}


def rule(*names):
    def register(function):
        RULES.update(dict.fromkeys(names, function))
        return function
    return register


def builtin_type(name, types):
    if name in TASK_ACTIONS:
        return task_type(name, types)
    if name in SCRIPT_NAMES:
        return script_type(name, types)
    if name in AUTOMATION:
        return automation_type(name, types)
    check_arity(name, len(types))
    return RULES[name](name, *types)


def task_type(name, types):
    if len(types) != 1:
        raise ValueError(f"{name} exige uma tarefa")
    base, args = split_type(types[0])
    if base != "Task" or len(args) != 1:
        raise ValueError(f"{name} exige Task")
    return args[0] if name == "join_task" else "bool"


@rule("Nothing")
def nothing_type(name):
    return "Option[?]"


@rule("Some")
def some_type(name, value):
    return generic("Option", value)


@rule("Ok")
def ok_type(name, value):
    return generic("Result", value, "?")


@rule("Err")
def err_type(name, value):
    return generic("Result", "?", value)


@rule("is_some", "is_ok", "unwrap", "unwrap_err")
def variant_type(name, value):
    base, args = split_type(value)
    allowed = {"is_some": ("Option",), "unwrap": ("Option", "Result")}.get(name, ("Result",))
    if base not in allowed:
        raise ValueError(f"{name} exige Option ou Result compatível")
    if name == "unwrap":
        return args[0]
    return args[1] if name == "unwrap_err" else "bool"


@rule("value_or")
def value_or_type(name, value, default):
    inner = variant_type("unwrap", value) if split_type(value)[0] in ("Option", "Result") else None
    if inner is None:
        raise ValueError(f"{name} exige Option ou Result compatível")
    if not compatible(inner, default):
        raise ValueError("Valor padrão incompatível")
    return default if inner == "?" else inner


@rule("freeze")
def freeze_type(name, value):
    if split_type(value)[0] not in ("list", "dict") or not freezable(value):
        raise ValueError("freeze exige lista ou dicionário de valores primitivos")
    return generic("Frozen", value)


@rule("thaw")
def thaw_type(name, value):
    base, args = split_type(value)
    if base != "Frozen" or len(args) != 1:
        raise ValueError("thaw exige Frozen")
    return args[0]


@rule(*CONVERSIONS)
def conversion_type(name, value):
    if value not in PRIMITIVES:
        raise ValueError(f"{name} exige um valor primitivo")
    return generic("Result", CONVERSIONS[name], "string")


@rule(FORMAT)
def format_type(name, value, align, width, places, marks="string"):
    return "string"


@rule("len")
def len_type(name, value):
    if value != "string" and split_type(value)[0] not in ("list", "dict", "set", "Frozen"):
        raise ValueError("len exige string, lista, dicionário ou conjunto")
    return "int"


@rule("keys")
def keys_type(name, value):
    base, args = split_type(value)
    if base != "dict":
        raise ValueError("keys exige dicionário")
    return list_type(args[0])


@rule("get")
def get_type(name, value, key):
    base, args = split_type(value)
    if base != "dict" or not compatible(key, args[0]):
        raise ValueError("get exige dicionário e chave compatível")
    return generic("Option", args[1])


@rule("json_get")
def json_get_type(name, value, key):
    if (value, key) != ("json", "string"):
        raise ValueError("json_get exige json e string")
    return "Option[json]"


@rule(*JSON_READERS)
def json_as_type(name, value):
    if value != "json":
        raise ValueError(f"{name} exige json")
    return generic("Option", JSON_READERS[name])


@rule(*JSON_WRITERS)
def json_writer_type(name, value):
    return JSON_WRITERS[name]


@rule("assert")
def assert_type(name, value):
    if value != "bool":
        raise ValueError("assert exige bool")
    return "bool"


@rule(*TEXT_RESULTS)
def text_type(name, value, base="int"):
    if value != "string":
        raise ValueError(f"{name} exige string")
    if base != "int":
        raise ValueError(f"a base de {name} exige int, recebido {base}")
    return TEXT_RESULTS[name]


@rule(*STRINGS_RESULTS)
def strings_type(name, *types):
    if any(kind != "string" for kind in types):
        raise ValueError(f"{name} exige strings")
    return STRINGS_RESULTS[name]


@rule("sqrt", "abs")
def number_type(name, value):
    if value not in ("int", "float"):
        raise ValueError(f"{name} exige número")
    return "float" if name == "sqrt" else value
