"""CSV, command-line options and structured errors."""
import io
import os
from pathlib import PurePosixPath, PureWindowsPath

from mini_runtime.lazy import LazyModule
from mini_runtime.semantics.type_algebra import Variant, check_values, split_type

csv = LazyModule("csv")

SIGNATURES = {
    "parse_csv": (["string"], "Result[list[list[string]], string]"),
    "format_csv": (["list[list[string]]"], "string"),
    "parse_options": (["list[string]", "list[string]"], "Result[dict[string, string], string]"),
    "options_help": (["string", "list[string]"], "string"),
    "has_flag": (["list[string]", "string"], "bool"),
    "error_info": (["string", "string"], "dict[string, string]"),
    "path_suffix": (["string"], "string"),
    "path_stem": (["string"], "string"),
    "path_is_absolute": (["string"], "bool"),
}
NAMES = {*SIGNATURES, "result_context"}


def lexical_path(text, windows=os.name == "nt"):
    """Parse a path without letting the Python version decide what a drive is."""
    if not windows:
        return PurePosixPath(text)
    # Python 3.12+ accepts any character before ":" as a drive. Mini and its C
    # backend accept only A-Z, so mark other prefixes as relative names.
    if text[1:2] == ":" and not (text[0].isascii() and text[0].isalpha()):
        text = "./" + text
    return PureWindowsPath(text)


def typecheck(name, types):
    """Check result_context, the only generic function of this module."""
    if len(types) == 2:
        base, args = split_type(types[0])
        if base == "Result" and args[1] == types[1] == "string":
            return types[0]
    raise ValueError("result_context exige Result[T, string] e string")


def result_context(values, max_items, max_string):
    result, context = values if len(values) == 2 else (None, None)
    if (not isinstance(result, Variant) or result.tag not in ("Ok", "Err") or type(context) is not str
            or (result.tag == "Err" and type(result.value) is not str)):
        raise ValueError("result_context exige Result[T, string] e string")
    if result.tag == "Ok":
        return result
    message = context + ": " + result.value
    if len(message) > max_string:
        raise ValueError("Limite de tamanho de string atingido")
    return Variant("Err", message)


CSV_ERRORS = {
    "unexpected end": "CSV inválido: um texto não tem as aspas de fechamento",
    "',' expected": "CSV inválido: esperado ',' depois das aspas de fechamento",
    "field larger": "CSV inválido: um campo tem mais de 131072 caracteres",
}


def parse_csv(values, max_items, max_string):
    rows, count = [], 0
    try:
        for row in csv.reader(io.StringIO(values[0], newline=""), strict=True):
            count += len(row) + 1
            if count > max_items:
                return Variant("Err", "Limite de tamanho de coleção atingido")
            rows.append(row)
    except csv.Error as error:
        return Variant("Err", next((text for start, text in CSV_ERRORS.items() if str(error).startswith(start)), str(error)))
    return Variant("Ok", rows)


def format_csv(values, max_items, max_string):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    for row in values[0]:
        writer.writerow(row)
        if out.tell() > max_string:
            raise ValueError("Limite de tamanho de string atingido")
    return out.getvalue()


def options_help(values, max_items, max_string):
    program, options = values
    return f"Uso: {program}" + "".join(f" --{option} VALOR" for option in options) + " [--help]"


def valid_option(name):
    return bool(name) and name != "help" and all(char.isalnum() or char in "-_" for char in name)


def parse_options(values, max_items, max_string):
    argv, options = values
    if len(set(options)) != len(options) or not all(map(valid_option, options)):
        return Variant("Err", "Definição de opções inválida")
    result = {}
    arguments = iter(argv)
    for argument in arguments:
        if not argument.startswith("--"):
            return Variant("Err", f"Argumento inesperado: {argument}")
        key, separator, value = argument[2:].partition("=")
        if key not in options:
            return Variant("Err", f"Opção desconhecida: --{key}")
        if key in result:
            return Variant("Err", f"Opção duplicada: --{key}")
        if not separator:
            value = next(arguments, "--")
            if value.startswith("--"):
                return Variant("Err", f"Valor ausente: --{key}")
        result[key] = value
    return Variant("Ok", result)


HANDLERS = {
    "result_context": result_context,
    "parse_csv": parse_csv,
    "format_csv": format_csv,
    "options_help": options_help,
    "parse_options": parse_options,
    "has_flag": lambda values, *limits: values[1] in values[0],
    "error_info": lambda values, *limits: {"code": values[0], "message": values[1]},
    "path_suffix": lambda values, *limits: lexical_path(values[0]).suffix,
    "path_stem": lambda values, *limits: lexical_path(values[0]).stem,
    "path_is_absolute": lambda values, *limits: lexical_path(values[0]).is_absolute(),
}


def call(name, values, budget=None):
    if name in SIGNATURES:
        check_values(name, values, SIGNATURES)
    limits = budget.limits if budget else None
    return HANDLERS[name](values, limits.max_collection_items if limits else 1_000_000,
                          limits.max_string_length if limits else 16_777_216)
