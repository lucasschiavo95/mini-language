"""Static type checking for built-in functions."""
from mini_runtime.semantics.typesystem import AUTOMATION, SCRIPT_NAMES, compatible, generic, json_type, list_type, split_type, freezable
from mini_runtime.semantics.builtin_catalog import check_arity


def builtin_type(name, types):
    if name in ("join_task", "cancel_task"):
        if len(types) != 1:
            raise ValueError(f"{name} exige uma tarefa")
        base, args = split_type(types[0])
        if base != "Task" or len(args) != 1:
            raise ValueError(f"{name} exige Task")
        return args[0] if name == "join_task" else "bool"
    if name in SCRIPT_NAMES:
        from mini_runtime.runtime.stdlib import typecheck
        return typecheck(name, types)
    if name in AUTOMATION:
        from mini_runtime.runtime.automation import typecheck
        return typecheck(name, types)
    check_arity(name, len(types))
    if name == "Nothing":
        return generic("Option", "?")
    value = types[0]
    base, args = split_type(value)
    if name == "freeze":
        if base not in ("list", "dict") or not freezable(value):
            raise ValueError("freeze exige coleção de valores primitivos")
        return generic("Frozen", value)
    if name == "thaw":
        if base != "Frozen" or len(args) != 1:
            raise ValueError("thaw exige Frozen")
        return args[0]
    if name in ("to_int", "to_float", "to_string"):
        if value not in ("int", "float", "bool", "string"):
            raise ValueError(f"{name} exige um valor primitivo")
        return generic("Result", {"to_int": "int", "to_float": "float", "to_string": "string"}[name], "string")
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
        if value != "string" and base not in ("list", "dict", "Frozen"):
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
