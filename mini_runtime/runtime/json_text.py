"""Read and write JSON with the same rules and messages in every version of Python."""
import json
import math
import re

from mini_runtime.semantics.type_algebra import JsonValue, Record, Variant, is_tuple, value_type

MAX_DEPTH = 500  # The recursion of the oldest supported Python reaches this from any program.
TOO_DEEP = "JSON excede a profundidade máxima"
MESSAGES = {
    "Expecting value": "esperado um valor",
    "Unexpected UTF-8 BOM": "esperado um valor",
    "Expecting property name": "esperado um nome entre aspas duplas",
    "Expecting ':'": "esperado ':' depois do nome",
    "Expecting ','": "esperado ',' ou o fechamento",
    "Illegal trailing comma": "vírgula sobrando antes do fechamento",
    "Extra data": "texto depois do fim do valor",
    "Unterminated string": "texto sem aspas de fechamento",
    "Invalid control character": "caractere de controle dentro de um texto",
    "Invalid \\uXXXX": "\\u exige quatro dígitos hexadecimais",
    "Invalid \\escape": "sequência de escape inválida",
}
BRACKETS = re.compile(r'"(?:[^"\\]|\\.)*"?|([\[{])|[\]}]', re.DOTALL)
# Every escape but one half of a character that takes two.
WHOLE_ESCAPES = re.compile(r"\\(?:u[dD][89abAB]\w\w\\u[dD][c-fC-F]\w\w|u(?![dD][89a-fA-F])|[^u])")


def too_deep(text):
    if text.count("[") + text.count("{") <= MAX_DEPTH:
        return False
    depth = 0
    for found in BRACKETS.finditer(text):
        if found[0][0] != '"':
            depth += 1 if found[1] else -1
            if depth > MAX_DEPTH:
                return True
    return False


def describe(error):
    text, position, message = error.doc, error.pos, error.msg
    # Before Python 3.13, a comma before the end was reported as a missing item.
    closing = {"Expecting value": "]", "Expecting property name enclosed in double quotes": "}"}.get(message)
    before = text[:position].rstrip(" \t\n\r") if closing and text[position:position + 1] == closing else ""
    if before.endswith(","):
        position, message = len(before) - 1, "Illegal trailing comma"
    # And a text that ended right after a whole \uXXXX was reported as a wrong escape.
    if message.startswith("Invalid \\uXXXX") and re.fullmatch("[0-9a-fA-F]{4}", text[position + 1:position + 6]):
        position = [found.start() for found in BRACKETS.finditer(text) if found[0][0] == '"'][-1]
        message = "Unterminated string"
    message = next((ours for start, ours in MESSAGES.items() if message.startswith(start)), message)
    line = text.count("\n", 0, position) + 1
    return f"JSON inválido na linha {line}, coluna {position - text.rfind(chr(10), 0, position)}: {message}"


def reject_constant(value):
    raise ValueError(f"Constante JSON inválida: {value}")


def finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"Número JSON fora do intervalo: {text}")
    return value


def parse(text):
    if too_deep(text):
        raise ValueError(TOO_DEEP)
    try:
        value = json.loads(text, parse_constant=reject_constant, parse_float=finite_float)
    except RecursionError:
        raise ValueError(TOO_DEEP) from None
    except json.JSONDecodeError as error:
        raise ValueError(describe(error)) from None
    except ValueError as error:
        if str(error).startswith("Exceeds the limit"):
            raise ValueError("Número JSON com dígitos demais") from None
        raise
    if "\\u" in text and "\\u" in WHOLE_ESCAPES.sub(" ", text):
        raise ValueError("JSON com metade de um caractere Unicode")
    return JsonValue(value)


def read(name, value):
    """Return what a function such as json_as_int finds in a value, or None. An integer is also a float, but true is no number."""
    kind = type(value)
    if name == "json_keys":
        return list(value) if kind is dict else None
    if name == "json_as_list":
        return [JsonValue(item) for item in value] if kind is list else None
    if name == "json_as_float" and kind is int:
        try:
            return float(value)
        except OverflowError:
            return None
    if name == "json_as_int":
        return value if kind is int and -2**63 <= value < 2**63 else None
    return value if kind is {"json_as_string": str, "json_as_float": float, "json_as_bool": bool}[name] else None


def measured(value, depth):
    """Return the json of a value that keeps how many levels it has."""
    result = JsonValue(value)
    object.__setattr__(result, "depth", depth)
    return result


def convert(value, level=0):
    """Return a value of the language as json, given how many others are around it. A structure gives an object."""
    while isinstance(value, Variant) and value.tag == "Some":
        value = value.value
    if isinstance(value, JsonValue):
        if value.depth is None:
            value = measured(value.value, levels(value.value))
        if level + value.depth > MAX_DEPTH:
            raise ValueError(TOO_DEEP)
        return value
    if type(value) in (int, float, bool, str):
        return measured(value, 0)
    if isinstance(value, Variant) and value.tag == "Nothing":
        return measured(None, 0)
    fields = value.values if isinstance(value, Record) and not value.variant and not is_tuple(value.type_name) else value
    if type(fields) not in (list, dict):
        raise ValueError(f"JSON inválido: valor do tipo {value_type(value)}")
    if level >= MAX_DEPTH:
        raise ValueError(TOO_DEEP)
    depth, inner = 0, []
    for item in fields.values() if type(fields) is dict else fields:
        item = convert(item, level + 1)
        depth = max(depth, item.depth)
        inner.append(item.value)
    return measured(dict(zip(fields, inner)) if type(fields) is dict else inner, depth + 1)


def levels(value):
    """Return how many lists and objects are one inside another."""
    depth, pending = 0, [value]
    while pending:
        inside = [item for item in pending if type(item) in (list, dict)]
        if not inside:
            return depth
        depth += 1
        pending = [inner for item in inside for inner in (item.values() if type(item) is dict else item)]
    return depth


def need_conversion(value):
    raise TypeError


def write(value):
    """Return the text of a value. Most hold only what Python writes by itself."""
    options = {"ensure_ascii": False, "allow_nan": False}
    if isinstance(value, JsonValue):
        value = value.value
    try:
        return json.dumps(value, default=need_conversion, **options)
    except TypeError:
        return json.dumps(convert(value).value, **options)
    except ValueError as error:
        raise ValueError(f"JSON inválido: {error}") from None
