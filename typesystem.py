import math
from tasks import Task
import json
from urllib.parse import urlparse
from urllib.request import urlopen
from urllib.error import URLError
from dataclasses import dataclass
from pathlib import Path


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
    bindings = bindings if bindings is not None else {}
    base, args = split_type(annotation)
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


AUTOMATION = {"exit", "eprint", "args", "cwd", "path_name", "path_parent", "file_is_file", "env", "join_path", "file_exists", "list_dir", "glob_files",
              "make_dir", "copy_file", "run_process"}

from stdlib08 import NAMES as SCRIPT_NAMES

BUILTINS = {*AUTOMATION, *SCRIPT_NAMES,
    "len", "sqrt", "abs", "Some", "Nothing", "Ok", "Err", "is_some", "is_ok",
    "unwrap", "unwrap_err", "value_or", "keys", "upper", "lower", "trim",
    "read_text", "write_text", "try_read_text", "parse_int", "parse_float", "get", "assert",
    "json_parse", "json_stringify", "json_get", "json_as_string", "json_as_int", "http_get", "parallel_map", "spawn", "join_task", "cancel_task",
}


def builtin_type(name, types):
    if name in ("join_task", "cancel_task"):
        if len(types) != 1:
            raise ValueError(f"{name} exige uma tarefa")
        base, args = split_type(types[0])
        if base != "Task" or len(args) != 1:
            raise ValueError(f"{name} exige Task")
        return args[0] if name == "join_task" else "bool"
    if name in SCRIPT_NAMES:
        from stdlib08 import typecheck
        return typecheck(name, types)
    if name in AUTOMATION:
        from automation import typecheck
        return typecheck(name, types)
    counts = {"Nothing": 0, "value_or": 2, "write_text": 2, "get": 2, "json_get": 2}
    if len(types) != counts.get(name, 1):
        raise ValueError(f"Quantidade incorreta de argumentos em {name}")
    if name == "Nothing":
        return generic("Option", "?")
    value = types[0]
    base, args = split_type(value)
    if name == "Some":
        return generic("Option", value)
    if name == "Ok":
        return generic("Result", value, "?")
    if name == "Err":
        return generic("Result", "?", value)
    if name in ("is_some", "is_ok", "unwrap", "unwrap_err", "value_or"):
        if base not in ("Option", "Result") or (name == "is_some" and base != "Option") or (
            name in ("is_ok", "unwrap_err") and base != "Result"
        ):
            raise ValueError(f"{name} exige Option ou Result compatível")
        if name in ("is_some", "is_ok"):
            return "bool"
        if name == "unwrap_err":
            return args[1]
        if name == "value_or" and not compatible(args[0], types[1]):
            raise ValueError("Valor padrão incompatível")
        return types[1] if name == "value_or" and args[0] == "?" else args[0]
    if name == "len":
        if value != "string" and base not in ("list", "dict"):
            raise ValueError("len exige string, lista ou dicionário")
        return "int"
    if name in ("json_parse", "http_get"):
        if value != "string":
            raise ValueError(f"{name} exige string")
        return generic("Result", "json" if name == "json_parse" else "string", "string")
    if name == "json_get":
        if types != ["json", "string"]:
            raise ValueError("json_get exige json e string")
        return generic("Option", "json")
    if name in ("json_as_string", "json_as_int"):
        if value != "json":
            raise ValueError(f"{name} exige json")
        return generic("Option", "string" if name == "json_as_string" else "int")
    if name == "json_stringify":
        if value != "json" and not json_type(value):
            raise ValueError("Tipo não pode ser convertido para JSON")
        return "string"
    if name == "get":
        if base != "dict" or not compatible(types[1], args[0]):
            raise ValueError("get exige dicionário e chave compatível")
        return generic("Option", args[1])
    if name == "assert":
        if value != "bool":
            raise ValueError("assert exige bool")
        return "bool"
    if name in ("parse_int", "parse_float", "try_read_text"):
        if value != "string":
            raise ValueError(f"{name} exige string")
        result = {"parse_int": "int", "parse_float": "float", "try_read_text": "string"}[name]
        return generic("Result", result, "string")
    if name == "keys":
        if base != "dict":
            raise ValueError("keys exige dicionário")
        return list_type(args[0])
    if name in ("upper", "lower", "trim", "read_text", "write_text"):
        if any(t != "string" for t in types):
            raise ValueError(f"{name} exige strings")
        return "bool" if name == "write_text" else "string"
    if value not in ("int", "float"):
        raise ValueError(f"{name} exige número")
    return "float" if name == "sqrt" else value


def builtin_call(name, args, context=None):
    if name in SCRIPT_NAMES:
        from stdlib08 import call
        return call(name, args, context.get("_budget") if context else None)
    if name in AUTOMATION:
        from automation import call
        return call(name, args, context)
    counts = {"Nothing": 0, "value_or": 2, "write_text": 2, "get": 2, "json_get": 2}
    if len(args) != counts.get(name, 1):
        raise ValueError(f"Quantidade incorreta de argumentos em {name}")
    if name == "Nothing":
        return Variant(name, None)
    value = args[0]
    budget = (context or {}).get('_budget')
    policy = budget.limits.policy if budget else None
    from policy import check_builtin
    check_builtin(name, args, policy)
    if name == "json_parse":
        if type(value) is not str:
            raise ValueError("json_parse exige string")
        try:
            return Variant("Ok", JsonValue(json.loads(value, parse_constant=reject_constant)))
        except ValueError as error:
            return Variant("Err", str(error))
    if name == "json_stringify":
        try:
            return json.dumps(value.value if isinstance(value, JsonValue) else value,
                              ensure_ascii=False, allow_nan=False)
        except (ValueError, TypeError) as error:
            raise ValueError(f"JSON inválido: {error}") from None
    if name == "json_get":
        if not isinstance(value, JsonValue) or type(args[1]) is not str:
            raise ValueError("json_get exige json e string")
        if type(value.value) is dict and args[1] in value.value:
            return Variant("Some", JsonValue(value.value[args[1]]))
        return Variant("Nothing", None)
    if name in ("json_as_string", "json_as_int"):
        if not isinstance(value, JsonValue):
            raise ValueError(f"{name} exige json")
        expected = str if name == "json_as_string" else int
        return Variant("Some", value.value) if type(value.value) is expected else Variant("Nothing", None)
    if name == "http_get":
        if type(value) is not str or urlparse(value).scheme not in ("http", "https"):
            return Variant("Err", "URL deve usar http ou https")
        try:
            from io_runtime import fetch
            return Variant("Ok", fetch(value, policy, (context or {}).get('_cancel_event')))
        except (OSError, URLError, ValueError, UnicodeError) as error:
            return Variant("Err", str(error))
    if name == "assert":
        if type(value) is not bool or not value:
            raise ValueError("Falha de assert")
        return True
    if name == "get":
        if type(value) is not dict:
            raise ValueError("get exige dicionário")
        key = args[1]
        if type(key) not in (str, int, bool):
            raise ValueError("Chave inválida")
        return Variant("Some", value[key]) if key in value else Variant("Nothing", None)
    if name in ("parse_int", "parse_float", "try_read_text"):
        if type(value) is not str:
            raise ValueError(f"{name} exige string")
        try:
            if name == "try_read_text":
                result = Path(value).read_text(encoding="utf-8")
            elif name == "parse_int":
                result = int(value)
            else:
                result = float(value)
                if not math.isfinite(result):
                    raise ValueError("Número não finito")
            return Variant("Ok", result)
        except (ValueError, OSError) as error:
            return Variant("Err", str(error))
    if name in ("Some", "Ok", "Err"):
        return Variant(name, value)
    if name in ("is_some", "is_ok", "unwrap", "unwrap_err", "value_or"):
        if not isinstance(value, Variant):
            raise ValueError(f"{name} exige Option ou Result")
        if name == "is_some":
            if value.tag not in ("Some", "Nothing"):
                raise ValueError("is_some exige Option")
            return value.tag == "Some"
        if name == "is_ok":
            if value.tag not in ("Ok", "Err"):
                raise ValueError("is_ok exige Result")
            return value.tag == "Ok"
        if name == "unwrap_err":
            if value.tag != "Err":
                raise ValueError("unwrap_err exige Err")
            return value.value
        if value.tag in ("Some", "Ok"):
            return value.value
        if name == "value_or":
            return args[1]
        raise ValueError(f"unwrap falhou: {value}")
    if name == "len":
        if type(value) not in (str, list, dict):
            raise ValueError("len exige string, lista ou dicionário")
        return len(value)
    if name == "keys":
        if type(value) is not dict:
            raise ValueError("keys exige dicionário")
        return list(value)
    if name in ("upper", "lower", "trim", "read_text", "write_text"):
        if any(type(x) is not str for x in args):
            raise ValueError(f"{name} exige strings")
        if name == "upper":
            return value.upper()
        if name == "lower":
            return value.lower()
        if name == "trim":
            return value.strip()
        try:
            if name == "read_text":
                return Path(value).read_text(encoding="utf-8")
            Path(value).write_text(args[1], encoding="utf-8")
            return True
        except OSError as error:
            raise ValueError(f"Falha de arquivo: {error}") from None
    if type(value) not in (int, float):
        raise ValueError(f"{name} exige número")
    if name == "sqrt":
        if value < 0:
            raise ValueError("sqrt exige número não negativo")
        return math.sqrt(value)
    return abs(value)



def substitute(name, bindings):
    if name is None:
        return None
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
