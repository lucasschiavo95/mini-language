from mini_runtime.runtime.tasks import Task
import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Record:
    type_name: str
    values: dict
    field_types: dict | None = None

    def __str__(self):
        fields = ", ".join(f"{key}={value}" for key, value in self.values.items())
        return f"{self.type_name}({fields})"


@dataclass(frozen=True)
class JsonValue:
    value: object

    def __str__(self):
        return json.dumps(self.value, ensure_ascii=False)


@dataclass(frozen=True)
class Variant:
    tag: str
    value: object

    def __str__(self):
        return "Nothing" if self.tag == "Nothing" else f"{self.tag}({self.value})"


def generic(name, *args):
    return f"{name}[{', '.join(args)}]"


def split_type(name):
    """Return the outer type name and its arguments."""
    if "[" not in name or not name.endswith("]"):
        return name, []
    base, rest = name.split("[", 1)
    parts, start, depth = [], 0, 0
    text = rest[:-1]
    for i, char in enumerate(text):
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(text[start:i].strip())
            start = i + 1
    parts.append(text[start:].strip())
    return base, parts


def list_type(inner):
    return generic("list", inner)


def is_list(name):
    return split_type(name)[0] == "list" and len(split_type(name)[1]) == 1


def element_type(name):
    return split_type(name)[1][0]


def freezable(name):
    if name in ("int", "float", "bool", "string", "?"):
        return True
    base, args = split_type(name)
    return ((base == "list" and len(args) == 1 and freezable(args[0]))
            or (base == "dict" and len(args) == 2 and args[0] in ("int", "bool", "string", "?")
                and freezable(args[1])))


def frozen_element(name):
    return generic("Frozen", name) if split_type(name)[0] in ("list", "dict") else name


def compatible(actual, expected):
    if actual == expected or actual == "?" or expected == "?":
        return True
    a, aa = split_type(actual)
    b, bb = split_type(expected)
    return a == b and bool(aa) and len(aa) == len(bb) and all(
        compatible(x, y) for x, y in zip(aa, bb)
    )


def merge_types(left, right):
    """Unify unknown components while preserving information from both types."""
    if left == "?":
        return right
    if right == "?" or left == right:
        return left
    a, aa = split_type(left)
    b, bb = split_type(right)
    if a != b or not aa or len(aa) != len(bb):
        return None
    merged = [merge_types(x, y) for x, y in zip(aa, bb)]
    return generic(a, *merged) if all(x is not None for x in merged) else None


def value_type(value):
    from mini_runtime.runtime.frozen import Frozen
    if isinstance(value, Frozen):
        return generic("Frozen", value.type_name)
    primitives = {int: "int", float: "float", bool: "bool", str: "string"}
    if type(value) in primitives:
        return primitives[type(value)]
    if isinstance(value, Task):
        return generic("Task", value.result_type)
    if isinstance(value, JsonValue):
        return "json"
    if isinstance(value, Record):
        return value.type_name
    if isinstance(value, Variant):
        inner = value_type(value.value) if value.tag != "Nothing" else "?"
        if value.tag in ("Some", "Nothing"):
            return generic("Option", inner)
        return generic("Result", inner, "?") if value.tag == "Ok" else generic("Result", "?", inner)
    if type(value) is list:
        return list_type(value_type(value[0]) if value else "?")
    if type(value) is dict:
        if not value:
            return generic("dict", "?", "?")
        key = next(iter(value))
        return generic("dict", value_type(key), value_type(value[key]))
    return "?"


def matches(value, annotation, bindings=None):
    if annotation is None or annotation == "?":
        return True
    if annotation == "int":
        return type(value) is int
    if annotation == "float":
        return type(value) is float
    if annotation == "bool":
        return type(value) is bool
    if annotation == "string":
        return type(value) is str
    bindings = bindings if bindings is not None else {}
    base, args = split_type(annotation)
    if base == "Frozen" and len(args) == 1:
        from mini_runtime.runtime.frozen import Frozen, thaw
        return isinstance(value, Frozen) and matches(thaw(value), args[0], bindings)
    if annotation in bindings:
        return compatible(value_type(value), bindings[annotation])
    if base == "Task" and len(args) == 1:
        return isinstance(value, Task) and compatible(value.result_type, args[0])
    if base == "list" and len(args) == 1:
        return type(value) is list and all(matches(x, args[0], bindings) for x in value)
    if base == "dict" and len(args) == 2:
        return type(value) is dict and all(
            matches(k, args[0], bindings) and matches(v, args[1], bindings) for k, v in value.items()
        )
    if base == "Option" and len(args) == 1:
        return isinstance(value, Variant) and value.tag in ("Some", "Nothing") and (
            value.tag == "Nothing" or matches(value.value, args[0], bindings))
    if base == "Result" and len(args) == 2:
        return isinstance(value, Variant) and value.tag in ("Ok", "Err") and matches(
            value.value, args[0 if value.tag == "Ok" else 1], bindings)
    if isinstance(value, JsonValue):
        return annotation == "json"
    if isinstance(value, Record):
        return value.type_name == annotation
    return value_type(value) == annotation


AUTOMATION = {"write_text_atomic", "exit", "eprint", "args", "cwd", "path_name", "path_parent", "file_is_file", "env", "join_path", "file_exists", "list_dir", "glob_files",
              "make_dir", "copy_file", "run_process"}

from mini_runtime.runtime.stdlib import NAMES as SCRIPT_NAMES

BUILTINS = {*AUTOMATION, *SCRIPT_NAMES,
    "len", "sqrt", "abs", "Some", "Nothing", "Ok", "Err", "is_some", "is_ok",
    "unwrap", "unwrap_err", "value_or", "keys", "upper", "lower", "trim",
    "read_text", "write_text", "try_read_text", "parse_int", "parse_float", "get", "assert",
    "json_parse", "json_stringify", "json_get", "json_as_string", "json_as_int", "http_get", "parallel_map", "spawn", "join_task", "cancel_task",
    "to_int", "to_float", "to_string", "freeze", "thaw",
}


def builtin_type(name, types):
    from mini_runtime.semantics.builtin_signatures import builtin_type as check_builtin
    return check_builtin(name, types)


def builtin_call(name, args, context=None):
    from mini_runtime.runtime.builtin_runtime import builtin_call as call_builtin
    return call_builtin(name, args, context)


def substitute(name, bindings):
    if name is None:
        return None
    if not bindings:
        return name
    if name in bindings:
        return bindings[name]
    base, args = split_type(name)
    return generic(base, *(substitute(a, bindings) for a in args)) if args else name


def bind_type(actual, expected, variables, bindings):
    """Infer type arguments from a value type and a parameter type."""
    if actual == "?":
        return True
    if expected in variables:
        previous = bindings.get(expected)
        if previous is None or previous == "?":
            bindings[expected] = actual
            return True
        merged = merge_types(previous, actual)
        if merged is None:
            return False
        bindings[expected] = merged
        return True
    a, aa = split_type(actual)
    e, ee = split_type(expected)
    if a == e and aa and len(aa) == len(ee):
        return all(bind_type(x, y, variables, bindings) for x, y in zip(aa, ee))
    return compatible(actual, expected)







def reject_constant(value):
    raise ValueError(f"Constante JSON inválida: {value}")


def json_type(name):
    base, args = split_type(name)
    if name in ("int", "float", "bool", "string", "json", "?"):
        return True
    if base == "list" and len(args) == 1:
        return json_type(args[0])
    if base == "dict" and len(args) == 2:
        return args[0] in ("string", "?") and json_type(args[1])
    return False
