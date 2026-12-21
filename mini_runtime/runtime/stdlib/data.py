"""CSV, command-line options and structured errors."""
import csv
import io
import os
from pathlib import PurePosixPath, PureWindowsPath

NAMES = {"parse_csv", "format_csv", "parse_options", "options_help", "has_flag", "error_info", "result_context",
         "path_suffix", "path_stem", "path_is_absolute"}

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
    from mini_runtime.semantics.typesystem import compatible, split_type
    if name == "result_context":
        if len(types) == 2:
            base, args = split_type(types[0])
            if base == "Result" and args[1] == "string" and types[1] == "string":
                return types[0]
        raise ValueError("result_context exige Result[T, string] e string")
    expected, result = SIGNATURES[name]
    if len(types) != len(expected) or any(not compatible(a, b) for a, b in zip(types, expected)):
        raise ValueError(f"{name} exige ({', '.join(expected)})")
    return result


def call(name, values, budget=None):
    from mini_runtime.semantics.typesystem import Variant
    limit = budget.limits.max_collection_items if budget else 1_000_000
    string_limit = budget.limits.max_string_length if budget else 16_777_216
    if name == "result_context":
        result, context = values
        if not isinstance(result, Variant) or result.tag not in ("Ok", "Err") or type(context) is not str:
            raise ValueError("result_context exige Result e string")
        if result.tag == "Ok":
            return result
        message = context + ": " + result.value
        if len(message) > string_limit:
            raise ValueError("Limite de tamanho de string atingido")
        return Variant("Err", message)
    if name == "error_info":
        code, message = values
        return {"code": code, "message": message}
    if name == "has_flag":
        return values[1] in values[0]
    if name.startswith("path_"):
        path = lexical_path(values[0])
        return {"path_suffix": path.suffix, "path_stem": path.stem,
                "path_is_absolute": path.is_absolute()}[name]
    if name == "parse_csv":
        try:
            rows, count = [], 0
            for row in csv.reader(io.StringIO(values[0], newline=""), strict=True):
                count += len(row) + 1
                if count > limit:
                    return Variant("Err", "Limite de tamanho de coleção atingido")
                rows.append(row)
            return Variant("Ok", rows)
        except csv.Error as error:
            return Variant("Err", str(error))
    if name == "format_csv":
        out = io.StringIO(newline="")
        writer = csv.writer(out, lineterminator="\r\n")
        for row in values[0]:
            writer.writerow(row)
            if out.tell() > string_limit:
                raise ValueError("Limite de tamanho de string atingido")
        return out.getvalue()
    if name == "options_help":
        program, options = values
        return f"Uso: {program}" + "".join(f" --{option} VALOR" for option in options) + " [--help]"
    if name == "parse_options":
        argv, options = values
        if len(set(options)) != len(options) or any(not s or s == "help" or not all(c.isalnum() or c in "-_" for c in s) for s in options):
            return Variant("Err", "Definição de opções inválida")
        result = {}
        i = 0
        while i < len(argv):
            arg = argv[i]
            if not arg.startswith("--"):
                return Variant("Err", f"Argumento inesperado: {arg}")
            key, sep, value = arg[2:].partition("=")
            if key not in options:
                return Variant("Err", f"Opção desconhecida: --{key}")
            if key in result:
                return Variant("Err", f"Opção duplicada: --{key}")
            if not sep:
                i += 1
                if i >= len(argv) or argv[i].startswith("--"):
                    return Variant("Err", f"Valor ausente: --{key}")
                value = argv[i]
            result[key] = value
            i += 1
        return Variant("Ok", result)
    raise ValueError(f"Operação desconhecida: {name}")
