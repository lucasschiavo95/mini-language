"""Runtime implementations of built-in functions."""
import math
from pathlib import Path

from mini_runtime.lazy import LazyModule
from mini_runtime.runtime import json_text
from mini_runtime.runtime.conversions import convert, format_value
from mini_runtime.runtime.errors import FailedComparison, ProgramFailure, brief
from mini_runtime.runtime.frozen import Frozen, freeze, thaw
from mini_runtime.runtime.keys import holds, key_kind
from mini_runtime.runtime.io_runtime import fetch, read_text_limited, write_text_scoped
from mini_runtime.runtime.operations import OPERATIONS, execute_binary
from mini_runtime.runtime.policy.capabilities import check_builtin
from mini_runtime.runtime.policy.denial import PermissionDenied
from mini_runtime.runtime.sets import Set
from mini_runtime.runtime.stdlib import call as call_script
from mini_runtime.runtime.system_errors import explain, explain_request
from mini_runtime.semantics.builtin_catalog import AUTOMATION, COMPARE, FORMAT, FROM_JSON, JSON_READERS, JSON_VALUE, SCRIPT_NAMES, check_arity, takes
from mini_runtime.semantics.type_algebra import JsonValue, Variant

urls = LazyModule("urllib.parse")

HANDLERS = {}


class CallContext:
    """Policy, limits and state that a built-in call may use."""

    def __init__(self, name, values, context):
        context = context or {}
        self.budget = context.get("_budget")
        self.cancel = context.get("_cancel_event")
        self.argv = context.get("argv", [])
        self.policy = self.budget.limits.policy if self.budget else None
        self.max_string = self.budget.limits.max_string_length if self.budget else 16_777_216
        # The path allowed by the policy, or None without a policy.
        self.path = check_builtin(name, values, self.policy)


def handler(*names):
    def register(function):
        HANDLERS.update(dict.fromkeys(names, function))
        return function
    return register


def direct_handler(name, count):
    """Return what runs a built-in that receives this number of arguments, or None if only builtin_call can."""
    if name in SCRIPT_NAMES or name in AUTOMATION or not takes(name, count):
        return None
    return HANDLERS.get(name)


def builtin_call(name, args, context=None):
    if name in SCRIPT_NAMES:
        return call_script(name, args, context.get("_budget") if context else None)
    if name in AUTOMATION:
        from mini_runtime.runtime.automation import call
        return call(name, args, context)
    check_arity(name, len(args))
    return HANDLERS[name](name, args, context)


@handler("Nothing")
def nothing(name, args, context):
    return Variant(name, None)


@handler("Some", "Ok", "Err")
def variant(name, args, context):
    return Variant(name, args[0])


@handler("is_some", "is_ok", "unwrap", "unwrap_err", "value_or")
def variant_query(name, args, context):
    value = args[0]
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


@handler("freeze")
def freeze_value(name, args, context):
    if type(args[0]) not in (list, dict):
        raise ValueError("freeze exige coleção")
    return freeze(args[0])


@handler("thaw")
def thaw_value(name, args, context):
    if not isinstance(args[0], Frozen):
        raise ValueError("thaw exige Frozen")
    return thaw(args[0])


@handler("to_int", "to_float", "to_string")
def conversion(name, args, context):
    return convert(name, args[0], (context or {}).get("_budget"))


@handler(FORMAT)
def format_text(name, args, context):
    return format_value(*args)


@handler("parse_int", "parse_float")
def parse_number(name, args, context):
    value, *base = args
    if type(value) is not str:
        raise ValueError(f"{name} exige string")
    if base and (type(base[0]) is not int or not 2 <= base[0] <= 36):
        raise ValueError("a base de parse_int deve ser um int de 2 a 36")
    return convert(name.replace("parse", "to"), value, None, *base)


@handler("sqrt", "abs")
def number(name, args, context):
    value = args[0]
    if type(value) not in (int, float):
        raise ValueError(f"{name} exige número")
    if name == "abs":
        return abs(value)
    if value < 0:
        raise ValueError("sqrt exige número não negativo")
    return math.sqrt(value)


@handler("fail")
def fail(name, args, context):
    require_strings(name, args)
    raise ProgramFailure(args[0])


@handler("assert")
def assertion(name, args, context):
    if args[0] is not True:
        raise ValueError("Falha de assert")
    return True


@handler(COMPARE)
def compared(name, args, context):
    left, operator, right = args
    if execute_binary(OPERATIONS[operator], left, right) is not True:
        raise FailedComparison(f"{brief(left)} {operator} {brief(right)}")
    return True


@handler("len")
def length(name, args, context):
    if type(args[0]) not in (str, list, dict, Set, Frozen):
        raise ValueError("len exige string, lista, dicionário ou conjunto")
    return len(args[0])


@handler("keys")
def keys(name, args, context):
    if type(args[0]) is not dict:
        raise ValueError("keys exige dicionário")
    return list(args[0])


@handler("get")
def get(name, args, context):
    values, key = args
    if type(values) is not dict:
        raise ValueError("get exige dicionário")
    if key_kind(key) is None:
        raise ValueError("Chave inválida")
    return Variant("Some", values[key]) if holds(values, key) else Variant("Nothing", None)


@handler("upper", "lower", "trim")
def text_operation(name, args, context):
    require_strings(name, args)
    return {"upper": str.upper, "lower": str.lower, "trim": str.strip}[name](args[0])


def require_strings(name, args):
    if any(type(value) is not str for value in args):
        raise ValueError(f"{name} exige strings")


def read_file(context, value):
    return read_text_limited(context.path if context.policy else value, context.max_string,
                             context.policy, resolved=bool(context.policy))


@handler("try_read_text")
def try_read_text(name, args, context):
    context = CallContext(name, args, context)
    if type(args[0]) is not str:
        raise ValueError(f"{name} exige string")
    try:
        return Variant("Ok", read_file(context, args[0]))
    except PermissionDenied:
        raise
    except (ValueError, OSError) as error:
        return Variant("Err", explain(error, args[0] if context.policy else None))


@handler("read_text", "write_text")
def text_file(name, args, context):
    context = CallContext(name, args, context)
    require_strings(name, args)
    try:
        if name == "read_text":
            return read_file(context, args[0])
        if context.policy:
            write_text_scoped(context.path, args[1], context.policy, resolved=True)
        else:
            Path(args[0]).write_text(args[1], encoding="utf-8", newline="\n")
        return True
    except (ValueError, OSError) as error:
        raise ValueError(explain(error, args[0] if context.policy else None)) from None


@handler("http_get")
def http_get(name, args, context):
    url = args[0]
    try:
        scheme = urls.urlparse(url).scheme if type(url) is str else None
    except ValueError:
        return Variant("Err", "URL inválida")
    if scheme not in ("http", "https"):
        return Variant("Err", "URL deve usar http ou https")
    context = CallContext(name, args, context)
    try:
        return Variant("Ok", fetch(url, context.policy, context.cancel))
    except PermissionDenied:
        raise
    except (OSError, ValueError) as error:
        return Variant("Err", explain_request(error))


@handler("json_parse")
def json_parse(name, args, context):
    if type(args[0]) is not str:
        raise ValueError("json_parse exige string")
    try:
        return Variant("Ok", json_text.parse(args[0]))
    except ValueError as error:
        return Variant("Err", str(error))


@handler("json_stringify")
def json_stringify(name, args, context):
    return json_text.write(args[0])


@handler("to_json", JSON_VALUE)
def to_json(name, args, context):
    return json_text.convert(args[0])


@handler(FROM_JSON)
def from_json(name, args, context):
    raise ValueError("from_json precisa do tipo que vai ler, que só o verificador conhece")


@handler("json_get")
def json_get(name, args, context):
    source, key = args
    if not isinstance(source, JsonValue) or type(key) is not str:
        raise ValueError("json_get exige json e string")
    if type(source.value) is dict and key in source.value:
        return Variant("Some", JsonValue(source.value[key]))
    return Variant("Nothing", None)


@handler(*JSON_READERS)
def json_as(name, args, context):
    if not isinstance(args[0], JsonValue):
        raise ValueError(f"{name} exige json")
    value = json_text.read(name, args[0].value)
    return Variant("Nothing", None) if value is None else Variant("Some", value)
