"""Collection bytecode instructions."""
from mini_runtime.runtime.runtime_values import validate_collection_update, validate_scalar_update
from mini_runtime.semantics.typesystem import Record

COLLECTION_OPS = {"SET_INDEX", "FIELD", "DICT", "LIST", "INDEX"}


def execute_collection(op, args, stack, environments):
    if op == "SET_INDEX":
        value, position, container = stack.pop(), stack.pop(), stack.pop()
        if type(container) is list:
            if type(position) is not int:
                raise ValueError("Índice de lista exige int")
            old = container[position]
            container[position] = value
            try:
                if type(value) in (int, float, bool, str):
                    validate_scalar_update(environments, container, value)
                else:
                    validate_collection_update(environments, container, value)
            except ValueError:
                container[position] = old
                raise
        elif type(container) is dict:
            if type(position) not in (str, int, bool) or (
                container and type(position) is not type(next(iter(container)))
            ):
                raise ValueError("Tipo de chave inválido")
            exists = position in container
            old = container.get(position)
            container[position] = value
            try:
                if type(value) in (int, float, bool, str):
                    validate_scalar_update(environments, container, value, position)
                else:
                    validate_collection_update(environments, container, value, position)
            except ValueError:
                if exists:
                    container[position] = old
                else:
                    del container[position]
                raise
        else:
            raise ValueError("Atribuição por índice exige lista ou dicionário")
    elif op == "FIELD":
        value = stack.pop()
        if not isinstance(value, Record) or args[0] not in value.values:
            raise ValueError(f"Campo não encontrado: {args[0]}")
        stack.append(value.values[args[0]])
    elif op == "DICT":
        count = args[0]
        pairs = stack[-2 * count:] if count else []
        if count:
            del stack[-2 * count:]
        result = {}
        key_type = None
        for i in range(0, len(pairs), 2):
            key, value = pairs[i:i + 2]
            if type(key) not in (str, int, bool) or (key_type and type(key) is not key_type):
                raise ValueError("Chaves devem ter o mesmo tipo: string, int ou bool")
            key_type = type(key)
            result[key] = value
        stack.append(result)
    elif op == "LIST":
        count = args[0]
        values = stack[-count:] if count else []
        if count:
            del stack[-count:]
        stack.append(values)
    elif op == "INDEX":
        position, value = stack.pop(), stack.pop()
        from mini_runtime.runtime.frozen import Frozen
        if isinstance(value, Frozen):
            stack.append(value.get(position))
            return
        if type(value) is dict:
            if type(position) not in (str, int, bool):
                raise ValueError("Chave inválida")
            if value and type(position) is not type(next(iter(value))):
                raise ValueError("Tipo de chave inválido")
            if position not in value:
                raise ValueError(f"Chave não encontrada: {position}")
        elif type(value) not in (str, list) or type(position) is not int:
            raise ValueError("Índice exige lista ou string e índice inteiro")
        stack.append(value[position])
