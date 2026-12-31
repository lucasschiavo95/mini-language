"""Collection bytecode instructions."""
from mini_runtime.runtime.display import text_of
from mini_runtime.runtime.environment import check_type, learn_type
from mini_runtime.runtime.frozen import Frozen
from mini_runtime.runtime.keys import ALLOWED_KEYS, KEY_TYPES, holds, key_kind, key_type, shared_kind
from mini_runtime.runtime.mutations import SCALARS, validate_acyclic, validate_update
from mini_runtime.semantics.typesystem import Record, Set, described_type, is_tuple, value_type

LIMIT_MESSAGE = "Limite de tamanho de coleção atingido"
TUPLE_CHANGE = "; uma tupla não muda, então crie outra, como em par = (a, b)"
NOT_A_LIST = "atribuir a [a, b] exige lista"


def wrong_size(expected, actual):
    return f"tamanho de lista incompatível: esperado {expected}, recebido {actual}"


def take(stack, count):
    """Remove and return the last values of the stack in order."""
    if not count:
        return []
    values = stack[-count:]
    del stack[-count:]
    return values


def suits(item, other):
    """Tell whether an item is a scalar like another of the same collection, so that every type that fits one fits both."""
    return type(item) is type(other) and type(item) in SCALARS


def append(environments, values, item, max_items):
    if len(values) >= max_items:
        raise ValueError(LIMIT_MESSAGE)
    values.append(item)
    if suits(item, values[0]) and len(values) > 1:
        return
    try:
        validate_update(environments, values, item)
    except (ValueError, RecursionError):
        values.pop()
        raise


def insert(environments, values, position, item, max_items):
    if len(values) >= max_items:
        raise ValueError(LIMIT_MESSAGE)
    if not -len(values) <= position <= len(values):
        raise ValueError(f"insert: posição {position} fora da lista de tamanho {len(values)}")
    if position < 0:
        position += len(values)
    values.insert(position, item)
    if len(values) > 1 and suits(item, values[-1 if position == 0 else 0]):
        return
    try:
        validate_update(environments, values, item)
    except (ValueError, RecursionError):
        del values[position]
        raise


def add(environments, values, item, max_items):
    """Put a value in a set and tell whether it was not there."""
    if type(values) is not Set:
        raise ValueError("add exige conjunto e valor")
    if not values.accepts(item):
        raise ValueError(f"os valores de um conjunto devem ser todos {ALLOWED_KEYS}")
    if item in values:
        return False
    if len(values) >= max_items:
        raise ValueError(LIMIT_MESSAGE)
    values.add(item)
    if len(values) == 1:
        try:
            validate_update(environments, values, item)
        except (ValueError, RecursionError):
            values.remove(item)
            raise
    return True


def set_item(environments, values, position, item):
    if type(position) is not int:
        raise ValueError("Índice de lista exige int")
    old = values[position]
    values[position] = item
    if suits(item, old):
        return
    try:
        validate_update(environments, values, item)
    except (ValueError, RecursionError):
        values[position] = old
        raise


def set_key(environments, values, key, item, max_items):
    if type(key) not in KEY_TYPES and key_kind(key) is None or environments and values and key_kind(key) != key_type(values):
        raise ValueError("Tipo de chave inválido")
    exists = key in values
    if not exists and len(values) >= max_items:
        raise ValueError(LIMIT_MESSAGE)
    old = values.get(key)
    values[key] = item
    if exists and suits(item, old):
        return
    try:
        validate_update(environments, values, item, key)
    except (ValueError, RecursionError):
        if exists:
            values[key] = old
        else:
            del values[key]
        raise


def set_index(args, stack, environments, max_items):
    container, position, value = take(stack, 3)
    if type(container) is list:
        set_item(environments, container, position, value)
    elif type(container) is dict:
        set_key(environments, container, position, value, max_items)
    else:
        raise ValueError("Atribuição por índice exige lista ou dicionário")


def field(args, stack, environments, max_items):
    value = stack.pop()
    if not isinstance(value, Record) or args[0] not in value.values:
        raise ValueError(f"Campo não encontrado: {args[0]}")
    stack.append(value.values[args[0]])


def set_field(args, stack, environments, max_items):
    record, value = take(stack, 2)
    name = args[0]
    if not isinstance(record, Record) or name not in record.values:
        raise ValueError(f"Campo não encontrado: {name}")
    (check_type if environments else learn_type)(name, value, record.types().get(name))
    if type(value) not in SCALARS:
        validate_acyclic(record, value, bool(environments))
    record.values[name] = value


def is_variant(args, stack, environments, max_items):
    value = stack.pop()
    if not isinstance(value, Record) or value.variant is None:
        raise ValueError("os casos exigem um valor de enum")
    stack.append(value.variant == args[0])


def variant_field(args, stack, environments, max_items):
    value = stack.pop()
    variant, position = args
    if not isinstance(value, Record) or value.variant != variant or position >= len(value.values):
        raise ValueError(f"Valor incompatível com o caso {variant}")
    stack.append(list(value.values.values())[position])


def build_list(args, stack, environments, max_items):
    if args[0] > max_items:
        raise ValueError(LIMIT_MESSAGE)
    stack.append(take(stack, args[0]))


def collect(args, stack, environments, max_items):
    """Add the value on top of the stack to the list under it, which stays there."""
    value = stack.pop()
    if type(stack[-1]) is not list:
        raise ValueError("Lista inválida")
    append(environments, stack[-1], value, max_items)


def put(args, stack, environments, max_items):
    """Add the key and value on top of the stack to the dictionary under them, which stays there."""
    key, value = take(stack, 2)
    if type(stack[-1]) is not dict:
        raise ValueError("Dicionário inválido")
    set_key(environments, stack[-1], key, value, max_items)


def build_dict(args, stack, environments, max_items):
    if args[0] > max_items:
        raise ValueError(LIMIT_MESSAGE)
    pairs = take(stack, 2 * args[0])
    keys = pairs[::2]
    if keys and shared_kind(keys) is None:
        raise ValueError(f"Chaves devem ter o mesmo tipo: {ALLOWED_KEYS}")
    stack.append(dict(zip(keys, pairs[1::2])))


def index(args, stack, environments, max_items):
    position, value = stack.pop(), stack.pop()
    if isinstance(value, Frozen):
        stack.append(value.get(position))
        return
    if type(value) is dict:
        if not holds(value, position):
            if key_kind(position) is None:
                raise ValueError("Chave inválida")
            other = value and key_kind(position) != key_type(value)
            raise ValueError("Tipo de chave inválido" if other else f"Chave não encontrada: {text_of(position)}")
    elif type(value) is Record and is_tuple(value.type_name) and type(position) is int:
        if not 0 <= position < len(value.values):
            raise ValueError(f"a tupla tem as posições de 0 a {len(value.values) - 1}, recebido {position}")
        stack.append(value.values[str(position)])
        return
    elif type(value) not in (str, list) or type(position) is not int:
        raise ValueError("Índice exige lista ou string e índice inteiro")
    stack.append(value[position])


def take_slice(args, stack, environments, max_items):
    value, start, end = take(stack, 3)
    if type(value) not in (list, str) or type(start) is not int or type(end) is not int:
        raise ValueError("fatia exige lista ou string e posições inteiras")
    stack.append(value[start:end])


def unpack(args, stack, environments, max_items):
    value = stack.pop()
    if len(args) == 2:
        # The fields of a structure, in the order of its declaration.
        if type(value) is not Record or value.type_name != args[1] or value.variant or len(value.values) != args[0]:
            raise ValueError(f"esperado {described_type(args[1])}, recebido {value_type(value)}")
        stack.extend(reversed(value.values.values()))
        return
    if type(value) is not list and not (isinstance(value, Frozen) and value.kind == "list"):
        raise ValueError(NOT_A_LIST)
    if len(value) != args[0]:
        raise ValueError(wrong_size(args[0], len(value)))
    stack.extend(reversed(list(value)))


class Pairs:
    """Iterate over the keys or positions of a value and keep the item of the current one."""

    def __init__(self, value):
        if isinstance(value, Frozen):
            pairs = value.items if value.kind == "dict" else enumerate(value.items)
        else:
            pairs = value.items() if type(value) is dict else enumerate(value)
        self.pairs = iter(list(pairs))
        self.current = None

    def __iter__(self):
        return self

    def __next__(self):
        self.current = next(self.pairs)
        return self.current[0]


def iterate(value, pairs=False):
    """Return the iterator of a for, which does not notice changes in the collection."""
    if type(value) not in (list, dict, str, Set, Frozen):
        raise ValueError("for exige lista, dicionário, conjunto ou string")
    return Pairs(value) if pairs else iter(list(value))


def current_item(iterator):
    if type(iterator) is not Pairs or iterator.current is None:
        raise ValueError("Iterador sem par")
    return iterator.current[1]


COLLECTION_OPS = {
    "SET_INDEX": set_index, "FIELD": field, "SET_FIELD": set_field, "IS_VARIANT": is_variant, "VARIANT_FIELD": variant_field,
    "DICT": build_dict, "LIST": build_list, "APPEND": collect, "PUT": put, "INDEX": index, "SLICE": take_slice, "UNPACK": unpack,
}
