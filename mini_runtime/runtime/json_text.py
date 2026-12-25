"""Read and write JSON with the same rules and messages in every version of Python."""
import json
import math
import re

from mini_runtime.semantics.type_algebra import JsonValue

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


def inner_value(value):
    if isinstance(value, JsonValue):
        return value.value
    raise TypeError(f"valor do tipo {type(value).__name__}")


def write(value):
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False, default=inner_value)
    except (ValueError, TypeError) as error:
        raise ValueError(f"JSON inválido: {error}") from None
