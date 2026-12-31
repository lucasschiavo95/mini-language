"""Deep immutable snapshots of lists and dictionaries."""
from dataclasses import dataclass, field

from mini_runtime.runtime.display import shown, text_of
from mini_runtime.runtime.keys import key_kind


@dataclass(frozen=True, eq=False, repr=False)
class Frozen:
    kind: str
    items: tuple
    type_name: str = field(compare=False)

    def __len__(self):
        return len(self.items)

    def __iter__(self):
        return iter(self.items if self.kind == "list" else (key for key, _ in self.items))

    def get(self, key):
        if self.kind == "list":
            if type(key) is not int:
                raise ValueError("Índice de lista exige int")
            return self.items[key]
        if key_kind(key) is None:
            raise ValueError("Chave inválida")
        for k, value in self.items:
            if k == key and key_kind(k) == key_kind(key):
                return value
        raise ValueError(f"Chave não encontrada: {text_of(key)}")

    def __str__(self):
        return f"Frozen({shown(thaw(self))})"

    __repr__ = __str__

    def __eq__(self, other):
        if not isinstance(other, Frozen) or self.kind != other.kind:
            return False
        if self.kind == "dict":
            return dict(self.items) == dict(other.items)
        return self.items == other.items

    __hash__ = None


def freeze(value):
    from mini_runtime.semantics.typesystem import value_type
    if type(value) in (int, float, bool, str):
        return value
    if type(value) is list:
        return Frozen("list", tuple(freeze(x) for x in value), value_type(value))
    if type(value) is dict:
        return Frozen("dict", tuple((k, freeze(v)) for k, v in value.items()), value_type(value))
    raise ValueError("freeze aceita coleções de valores primitivos")


def thaw(value):
    if not isinstance(value, Frozen):
        return value
    if value.kind == "list":
        return [thaw(x) for x in value.items]
    return {k: thaw(v) for k, v in value.items}
