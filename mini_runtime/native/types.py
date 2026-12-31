"""C type and value conversion helpers."""
from mini_runtime.runtime.keys import ALLOWED_KEYS
from mini_runtime.semantics.typesystem import RESERVED_TYPES, is_key, is_tuple, split_type


def c_string(value):
    if "\0" in value:
        raise ValueError("Nome de biblioteca ou símbolo contém byte nulo")
    return '"' + "".join(f"\\{b:03o}" for b in value.encode("utf-8")) + '"'


def each_pending(names):
    """Yield every item of a dictionary, including those added while the caller works."""
    done = 0
    while done < len(names):
        yield list(names.items())[done]
        done += 1


def c_name(name):
    """Return the ending of the C names of a type. Two types never share it, even from different modules."""
    if is_tuple(name):
        return f"0_{name[1:-1]}"
    module, _, name = name.rpartition(".")
    return f"{len(module)}_{module}_{name}" if module else f"_{name}"


def ctype(name):
    if name == "any":
        raise ValueError("Tipo desconhecido: any")
    # No value has an unknown type, so its code only has to compile.
    types = {"?": "int64_t", "int": "int64_t", "float": "double", "bool": "bool", "string": "const char *", "json": "MiniJson *"}
    base, args = split_type(name)
    if base == "Frozen" and len(args) == 1:
        return ctype(args[0])
    if base == "list" and len(args) == 1:
        return "MiniList *"
    if base == "dict" and len(args) == 2 or base == "set" and len(args) == 1:
        return "MiniDict *"
    if base in ("Option", "Result"):
        return "MiniVariant *"
    if base == "fn":
        return "MiniFunction *"
    if is_tuple(base):
        return f"type{c_name(base)} *"
    if base.replace(".", "_").isidentifier() and base not in types and base not in RESERVED_TYPES:
        return f"type{c_name(base)} *"
    if name not in types:
        raise ValueError(f"Tipo não suportado pelo backend C: {name}")
    return types[name]


def member_field(kind):
    return {"int": "i", "float": "f", "bool": "b", "string": "s"}.get(kind, "p")


def key_field(kind):
    """Return the C text with the type of a key, which a type parameter may have turned into something else."""
    if not is_key(kind, "?"):
        raise ValueError(f"chaves de dicionário e valores de conjunto devem ser {ALLOWED_KEYS}, recebido {kind}")
    return order_text(kind)


def order_text(kind):
    """Return the C text that tells how to compare the values of a type."""
    return f'"{order_code(kind)}"'


def order_code(kind):
    if is_tuple(kind):
        return f"({''.join(map(order_code, split_type(kind)[1]))})"
    return "i" if kind == "?" else member_field(kind)  # No value has an unknown type.


def json_code(kind):
    """Return the letters that tell how to write a value of a type as JSON."""
    base, args = split_type(kind)
    if base in ("list", "dict"):
        return base[0] + json_code(args[-1])
    return "j" if kind == "json" else "i" if kind == "?" else member_field(kind)  # No value has an unknown type.


def unbox(kind, expression):
    return f"(({ctype(kind)})({expression}.{member_field(kind)}))"


def box(kind, expression):
    return f"((MiniValue){{.{member_field(kind)} = {expression}}})"
