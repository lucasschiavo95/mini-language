import json
import math
import re
from pathlib import Path

from mini_runtime.frontend.compiler import Code, FunctionCode
from mini_runtime.frontend.lexer import Token
from mini_runtime.semantics.typesystem import split_type
from mini_runtime.tooling.bytecode_verifier import verify


VERSION = 4
ARITY = {
    "PROPAGATE": 0,
    "PUSH": 1, "LOAD": 1, "DECLARE": 2, "CONST": 2, "STORE": 2, "ENTER": 0, "LEAVE": 0,
    "DICT": 1, "EXTERN": 5, "DEF": 2, "STRUCT": 2, "FIELD": 1, "LIST": 1, "INDEX": 0, "CALL": 2, "RETURN": 0, "NEG": 0,
    "NOT": 0, "CHECK_BOOL": 0, "ADD": 0, "SUB": 0, "MUL": 0, "DIV": 0,
    "EQ": 0, "NE": 0, "LT": 0, "LE": 0, "GT": 0, "GE": 0,
    "PRINT": 0, "POP": 0, "SET_INDEX": 1, "UNWIND": 1, "ITER_INIT": 0, "ITER_NEXT": 1, "ITER_END": 0, "CALL_NAMED": 3, "JUMP": 1, "JUMP_IF_FALSE": 1, "TRY": 4, "ESCAPE": 1, "LOOP_DISPATCH": 3,
}


def encode(code):
    instructions = []
    for instruction in code:
        op, *args = instruction
        if op == "DEF":
            name, function = args
            args = [name, {"params": function.params, "result": function.result_type, "types": function.type_params, "code": encode(function.code)}]
        elif op == "TRY":
            body, name, handler, final = args
            args = [encode(body), name, encode(handler), encode(final)]
        instructions.append([op, *args])
    locations = [None if t is None else [t.kind, t.value, t.line, t.col] for t in code.locations]
    return {"instructions": instructions, "locations": locations}


def valid_type(name):
    if name is None:
        return True
    if not isinstance(name, str):
        return False
    base, args = split_type(name)
    if args:
        arities = {"list": 1, "dict": 2, "Option": 1, "Result": 2, "Task": 1, "Frozen": 1}
        return base in arities and len(args) == arities[base] and all(valid_type(a) for a in args)
    return re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", base) is not None


def decode(data):
    code = Code()
    raw, locations = data["instructions"], data["locations"]
    if not isinstance(raw, list) or not isinstance(locations, list) or len(raw) != len(locations):
        raise ValueError("Estrutura de bytecode inválida")
    for item in raw:
        if not isinstance(item, list) or not item or item[0] not in ARITY or len(item) != ARITY[item[0]] + 1:
            raise ValueError("Instrução inválida")
        op, *args = item
        if op == "TRY":
            body, name, handler, final = args
            if name is not None and not isinstance(name, str):
                raise ValueError("Captura inválida")
            args = [decode(body), name, decode(handler), decode(final)]
        elif op == "EXTERN":
            name, params, result, library, symbol = args
            if not all(isinstance(x, str) for x in (name, result, library, symbol)) or not isinstance(params, list) or any(
                not isinstance(p, list) or len(p) != 2 or not isinstance(p[0], str) or p[1] not in ("int", "float", "bool", "string") for p in params
            ) or result not in ("int", "float", "bool", "string"):
                raise ValueError("Declaração C inválida")
        elif op == "DEF":
            name, fn = args
            if not isinstance(name, str) or not isinstance(fn, dict) or not valid_type(fn["result"]):
                raise ValueError("Função inválida")
            params = fn["params"]
            if not isinstance(params, list) or any(
                not isinstance(p, list) or len(p) != 2 or not isinstance(p[0], str) or not valid_type(p[1])
                for p in params
            ):
                raise ValueError("Parâmetros inválidos")
            type_params = fn.get("types", [])
            if not isinstance(type_params, list) or any(not isinstance(t, str) for t in type_params):
                raise ValueError("Parâmetros de tipo inválidos")
            args = [name, FunctionCode(params, fn["result"], decode(fn["code"]), type_params)]
        elif op == "STRUCT":
            name, fields = args
            if not isinstance(name, str) or not isinstance(fields, list) or any(
                not isinstance(f, list) or len(f) != 2 or not isinstance(f[0], str) or not valid_type(f[1])
                for f in fields
            ):
                raise ValueError("Estrutura inválida")
        elif op == "FIELD":
            if not isinstance(args[0], str):
                raise ValueError("Campo inválido")
        elif op == "PUSH":
            if type(args[0]) not in (str, int, float, bool) or (
                type(args[0]) is float and not math.isfinite(args[0])
            ):
                raise ValueError("Constante inválida")
        elif op in ("JUMP", "JUMP_IF_FALSE", "ITER_NEXT"):
            if type(args[0]) is not int or not 0 <= args[0] <= len(raw):
                raise ValueError("Salto inválido")
        elif op in ("LIST", "DICT", "UNWIND"):
            if type(args[0]) is not int or args[0] < 0:
                raise ValueError("Tamanho inválido")
        elif op == "ESCAPE":
            if args[0] not in ("break", "continue"):
                raise ValueError("Saída de laço inválida")
        elif op == "LOOP_DISPATCH":
            if (any(type(a) is not int or not 0 <= a <= len(raw) for a in args[:2])
                    or type(args[2]) is not int or args[2] < 0):
                raise ValueError("Destino de laço inválido")
        elif op == "SET_INDEX":
            if args[0] is not None and not isinstance(args[0], str):
                raise ValueError("Destino inválido")
        elif op == "CALL_NAMED":
            if (not isinstance(args[0], str) or type(args[1]) is not int or args[1] < 0
                    or not isinstance(args[2], list) or len(args[2]) != args[1]
                    or any(x is not None and not isinstance(x, str) for x in args[2])):
                raise ValueError("Chamada inválida")
        elif op == "CALL":
            if not isinstance(args[0], str) or type(args[1]) is not int or args[1] < 0:
                raise ValueError("Chamada inválida")
        elif op in ("LOAD", "DECLARE", "CONST", "STORE"):
            if not isinstance(args[0], str) or (op != "LOAD" and not valid_type(args[1])):
                raise ValueError("Variável inválida")
        code.append((op, *args))
    for loc in locations:
        if loc is None:
            code.locations.append(None)
        elif (isinstance(loc, list) and len(loc) == 4 and isinstance(loc[0], str)
              and isinstance(loc[1], str) and type(loc[2]) is int and type(loc[3]) is int):
            code.locations.append(Token(*loc))
        else:
            raise ValueError("Posição inválida")
    return code


def save(path, code, typed=False, optimized=False):
    data = {"format": "Mini", "version": VERSION, "typed": typed,
            "optimized": optimized, "code": encode(code)}
    Path(path).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")


def load(path):
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(16_000_001)
        if len(raw) > 16_000_000:
            raise ValueError("Bytecode excede o limite de 16 MB")
        data = json.loads(raw.decode("utf-8-sig"))
        if data["format"] != "Mini" or type(data["version"]) is not int or data["version"] not in (1, 2, 3, VERSION):
            raise ValueError("Formato ou versão de bytecode incompatível")
        return verify(decode(data["code"]))
    except (KeyError, TypeError, IndexError, RecursionError) as error:
        raise ValueError("Arquivo de bytecode inválido") from error















