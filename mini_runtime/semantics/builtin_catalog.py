"""Shared arities for core built-ins used by the checker and the VM."""

CORE_ARITIES = {
    **dict.fromkeys(("len", "sqrt", "abs", "Some", "Ok", "Err", "is_some", "is_ok",
                     "unwrap", "unwrap_err", "keys", "upper", "lower", "trim",
                     "read_text", "try_read_text", "parse_int", "parse_float",
                     "assert", "json_parse", "json_stringify", "json_as_string",
                     "json_as_int", "http_get", "to_int", "to_float", "to_string", "freeze", "thaw"), 1),
    "Nothing": 0,
    "value_or": 2,
    "write_text": 2,
    "get": 2,
    "json_get": 2,
}


def check_arity(name, count):
    if name not in CORE_ARITIES:
        raise ValueError(f"Função embutida desconhecida: {name}")
    if count != CORE_ARITIES[name]:
        raise ValueError(f"Quantidade incorreta de argumentos em {name}")
