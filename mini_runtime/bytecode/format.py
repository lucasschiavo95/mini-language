"""Mini bytecode files: encoding, structural checks and loading."""
import json
import math
import re
from pathlib import Path

from mini_runtime.bytecode.verifier import jump_targets, verify
from mini_runtime.frontend.compiler import Code, FunctionCode, repeated
from mini_runtime.frontend.lexer import Token
from mini_runtime.semantics.typesystem import RESERVED_TYPES, TYPE_ARITIES, generic, is_tuple, split_type


# 5 added MOD; 6 added IN, SET_FIELD and RETURN_NOTHING; 7 added ENUM, IS_VARIANT and VARIANT_FIELD;
# 8 added types with the name of a module, like module.Type; 9 adds IDIV, SLICE, ITER_PAIRS and ITER_VALUE;
# 10 adds function types, FUNCTION, LAMBDA, CALL_VARIABLE and CALL_VALUE;
# 11 adds UNPACK and ADD for lists; 12 adds METHOD and CALL_METHOD; 13 adds type parameters to STRUCT and ENUM;
# 14 adds the name of a structure to UNPACK; 15 accepts Option in PROPAGATE; 16 adds the type set; 17 adds tuples;
# 18 accepts tuples in LT, LE, GT and GE; 19 adds to ESCAPE how many loops it leaves before the one that it names;
# 20 adds APPEND; 21 adds PUT;
# 22 adds the marks of numbers to the format of texts;
# 23 adds BAND, BOR, BXOR, SHL and SHR, and other bases to the format of texts.
VERSION = 23
# Older files may come from type checkers that accepted more, so the VM still checks the values of their programs.
TRUSTED_VERSION = 15
MAX_BYTES = 16_000_000
TYPE_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*(\.[A-Za-z_][A-Za-z_0-9]*)?")
TUPLE_NAME = re.compile(r"\([2-8a-h]\)")  # A structure or one of its type parameters.
C_TYPES = ("int", "float", "bool", "string")


def text(value):
    return isinstance(value, str)


def optional_text(value):
    return value is None or isinstance(value, str)


def count(value):
    return type(value) is int and value >= 0


def constant(value):
    return type(value) in (str, int, bool) or type(value) is float and math.isfinite(value)


def anything(value):
    return True


def valid_type(name):
    if name is None:
        return True
    if not isinstance(name, str):
        return False
    base, args = split_type(name)
    if is_tuple(base):
        return TUPLE_NAME.fullmatch(base) is not None and (not args or generic(base, *args) == name) and all(map(valid_type, args))
    if base == "fn":
        return bool(args) and generic(base, *args) == name and all(valid_type(a) for a in (*args[:-1], args[-1] or None))
    if args:
        known = (TYPE_ARITIES.get(base) == len(args) if base in RESERVED_TYPES
                 else TYPE_NAME.fullmatch(base) and generic(base, *args) == name)
        return bool(known) and all(valid_type(a) for a in args)
    return TYPE_NAME.fullmatch(base) is not None


def c_type(value):
    return value in C_TYPES


def pairs(accepts):
    """Accept a list of [name, type] pairs."""
    def check(value):
        return isinstance(value, list) and all(
            isinstance(pair, list) and len(pair) == 2 and text(pair[0]) and accepts(pair[1]) for pair in value)
    return check


def variants(value):
    """Accept the variants of an enum as [name, fields] pairs."""
    return isinstance(value, list) and all(
        isinstance(pair, list) and len(pair) == 2 and text(pair[0]) and pairs(valid_type)(pair[1]) for pair in value)


def labels(value):
    return isinstance(value, list) and all(map(optional_text, value))


def type_names(value):
    return isinstance(value, list) and all(map(text, value)) and len(set(value)) == len(value)


# Checks for the operands of each instruction and the message for invalid ones.
OPERANDS = {
    **dict.fromkeys((
        "PROPAGATE", "ENTER", "LEAVE", "INDEX", "SLICE", "RETURN", "RETURN_NOTHING", "NEG", "NOT", "CHECK_BOOL", "ADD", "SUB",
        "MUL", "DIV", "IDIV", "MOD", "EQ", "NE", "LT", "LE", "GT", "GE", "IN", "PRINT", "POP", "ITER_INIT", "ITER_END",
        "ITER_PAIRS", "ITER_VALUE", "APPEND", "PUT", "BAND", "BOR", "BXOR", "SHL", "SHR"), ((), "")),
    "PUSH": ((constant,), "Constante inválida"),
    "LOAD": ((text,), "Variável inválida"),
    **dict.fromkeys(("DECLARE", "CONST", "STORE"), ((text, valid_type), "Variável inválida")),
    **dict.fromkeys(("LIST", "DICT", "UNWIND"), ((count,), "Tamanho inválido")),
    "UNPACK": ((count, text), "Separação inválida"),
    **dict.fromkeys(("JUMP", "JUMP_IF_FALSE", "ITER_NEXT"), ((count,), "Salto inválido")),
    "LOOP_DISPATCH": ((count, count, count), "Destino de laço inválido"),
    "ESCAPE": ((lambda value: value in ("break", "continue"), count), "Saída de laço inválida"),
    **dict.fromkeys(("FIELD", "SET_FIELD", "METHOD"), ((text,), "Campo inválido")),
    "SET_INDEX": ((optional_text,), "Destino inválido"),
    "CALL": ((text, count), "Chamada inválida"),
    "CALL_NAMED": ((text, count, labels), "Chamada inválida"),
    "CALL_VARIABLE": ((text, text, count), "Chamada inválida"),
    "CALL_VALUE": ((count,), "Chamada inválida"),
    "CALL_METHOD": ((count, labels), "Chamada inválida"),
    "FUNCTION": ((text,), "Função inválida"),
    "LAMBDA": ((lambda value: isinstance(value, dict), count), "Função inválida"),
    "STRUCT": ((text, pairs(valid_type), type_names), "Estrutura inválida"),
    "ENUM": ((text, variants, type_names), "Enum inválido"),
    "IS_VARIANT": ((text,), "Variante inválida"),
    "VARIANT_FIELD": ((text, count), "Variante inválida"),
    "EXTERN": ((text, pairs(c_type), c_type, text, text), "Declaração C inválida"),
    "DEF": ((text, lambda value: isinstance(value, dict)), "Função inválida"),
    "TRY": ((anything, optional_text, anything, anything), "Captura inválida"),
}
# These may leave out the last operand.
OPTIONAL = ("STRUCT", "ENUM", "UNPACK", "ESCAPE")


def encode_function(function):
    return {"params": function.params, "result": function.result_type,
            "types": function.type_params, "code": encode(function.code)}


def encode(code):
    instructions = []
    for instruction in code:
        op, *args = instruction
        if op == "DEF":
            args = [args[0], encode_function(args[1])]
        elif op == "LAMBDA":
            args = [encode_function(args[0]), args[1]]
        elif op == "TRY":
            body, name, handler, final = args
            args = [encode(body), name, encode(handler), encode(final)]
        instructions.append([op, *args])
    locations = [None if t is None else [t.kind, t.value, t.line, t.col] for t in code.locations]
    return {"instructions": instructions, "locations": locations}


def decode_function(data):
    if not valid_type(data["result"]):
        raise ValueError("Função inválida")
    if not pairs(valid_type)(data["params"]) or repeated(data["params"]):
        raise ValueError("Parâmetros inválidos")
    type_params = data.get("types", [])
    if not isinstance(type_params, list) or not all(map(text, type_params)):
        raise ValueError("Parâmetros de tipo inválidos")
    return FunctionCode(data["params"], data["result"], decode(data["code"]), type_params)


def decode_location(value):
    if value is None:
        return None
    if isinstance(value, list) and [type(item) for item in value] == [str, str, int, int]:
        return Token(*value)
    raise ValueError("Posição inválida")


def decode(data):
    raw, locations = data["instructions"], data["locations"]
    if not isinstance(raw, list) or not isinstance(locations, list) or len(raw) != len(locations):
        raise ValueError("Estrutura de bytecode inválida")
    code = Code()
    for item in raw:
        if not isinstance(item, list) or not item or item[0] not in OPERANDS:
            raise ValueError("Instrução inválida")
        op, *args = item
        checks, message = OPERANDS[op]
        if len(args) not in (len(checks), len(checks) - (op in OPTIONAL)):
            raise ValueError("Instrução inválida")
        if (not all(check(arg) for check, arg in zip(checks, args))
                or op == "CALL_NAMED" and len(args[2]) != args[1]
                or any(target > len(raw) for target in jump_targets(op, args))):
            raise ValueError(message)
        if op == "TRY":
            args = [decode(args[0]), args[1], decode(args[2]), decode(args[3])]
        elif op == "DEF":
            args[1] = decode_function(args[1])
        elif op == "LAMBDA":
            args[0] = decode_function(args[0])
            if args[1] > len(args[0].params):
                raise ValueError(message)
        code.append((op, *args))
    code.locations.extend(map(decode_location, locations))
    return code


def dump(code, typed=False, optimized=False):
    data = {"format": "Mini", "version": VERSION, "typed": typed,
            "optimized": optimized, "code": encode(code)}
    return json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")


def save(path, code, typed=False, optimized=False):
    Path(path).write_bytes(dump(code, typed, optimized))


def load(path):
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Bytecode excede o limite de 16 MB")
        data = json.loads(raw.decode("utf-8-sig"))
        if data["format"] != "Mini" or type(data["version"]) is not int or data["version"] not in range(1, VERSION + 1):
            raise ValueError("Formato ou versão de bytecode incompatível")
        code = verify(decode(data["code"]))
        code.typed = data.get("typed") is True and data["version"] >= TRUSTED_VERSION
        return code
    except (KeyError, TypeError, IndexError, RecursionError) as error:
        raise ValueError("Arquivo de bytecode inválido") from error
