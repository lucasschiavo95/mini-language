"""Runtime implementations of built-in functions."""
import json
import math
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlparse

from mini_runtime.semantics.typesystem import AUTOMATION, SCRIPT_NAMES, JsonValue, Variant, reject_constant
from mini_runtime.semantics.builtin_catalog import check_arity


def builtin_call(name, args, context=None):
    if name in SCRIPT_NAMES:
        from mini_runtime.runtime.stdlib import call
        return call(name, args, context.get("_budget") if context else None)
    if name in AUTOMATION:
        from mini_runtime.runtime.automation import call
        return call(name, args, context)
    check_arity(name, len(args))
    if name == "Nothing":
        return Variant(name, None)
    value = args[0]
    budget = (context or {}).get('_budget')
    if name in ("freeze", "thaw"):
        from mini_runtime.runtime.frozen import freeze, thaw, Frozen
        if name == "freeze":
            if type(value) not in (list, dict):
                raise ValueError("freeze exige coleção")
            return freeze(value)
        if not isinstance(value, Frozen):
            raise ValueError("thaw exige Frozen")
        return thaw(value)
    if name in ("to_int", "to_float", "to_string"):
        from mini_runtime.runtime.conversions import convert
        return convert(name, value, budget)
    policy = budget.limits.policy if budget else None
    if name == "http_get" and (type(value) is not str or urlparse(value).scheme not in ("http", "https")):
        return Variant("Err", "URL deve usar http ou https")
    from mini_runtime.runtime.policy import check_builtin
    checked_path = check_builtin(name, args, policy)
    if name == "json_parse":
        if type(value) is not str:
            raise ValueError("json_parse exige string")
        try:
            return Variant("Ok", JsonValue(json.loads(value, parse_constant=reject_constant)))
        except RecursionError:
            return Variant("Err", "JSON excede a profundidade máxima")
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
        if expected is int and type(value.value) is int:
            from mini_runtime.runtime.numeric import check_number
            try:
                check_number(value.value)
            except ValueError:
                return Variant("Nothing", None)
        return Variant("Some", value.value) if type(value.value) is expected else Variant("Nothing", None)
    if name == "http_get":
        if type(value) is not str or urlparse(value).scheme not in ("http", "https"):
            return Variant("Err", "URL deve usar http ou https")
        try:
            from mini_runtime.runtime.io_runtime import fetch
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
                from mini_runtime.runtime.io_runtime import read_text_limited
                result = read_text_limited(checked_path if policy else value, budget.limits.max_string_length if budget else 16_777_216,
                                           policy, resolved=bool(policy))
            elif name == "parse_int":
                result = int(value)
            else:
                result = float(value)
                if not math.isfinite(result):
                    raise ValueError("Número não finito")
            from mini_runtime.runtime.numeric import check_number
            check_number(result)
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
        from mini_runtime.runtime.frozen import Frozen
        if type(value) not in (str, list, dict) and not isinstance(value, Frozen):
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
                from mini_runtime.runtime.io_runtime import read_text_limited
                return read_text_limited(checked_path if policy else value, budget.limits.max_string_length if budget else 16_777_216,
                                         policy, resolved=bool(policy))
            if policy:
                from mini_runtime.runtime.io_runtime import write_text_scoped
                write_text_scoped(checked_path, args[1], policy, resolved=True)
            else:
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
