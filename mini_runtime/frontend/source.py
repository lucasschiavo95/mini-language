"""Bound source input and syntax-tree complexity before compilation."""
from mini_runtime.frontend.ast_nodes import NODE_FIELDS

MAX_SOURCE_BYTES = 2_000_000
MAX_TREE_DEPTH = 500
MAX_TREE_NODES = 100_000
MAX_NESTING = 128  # Brackets, or defaults of structures, one inside another.


def read_source(path):
    with open(path, "rb") as stream:
        data = stream.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError("Código fonte excede o limite de 2 MB")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"O arquivo não está em UTF-8: {path}") from None


def validate_tree(root):
    """Refuse a tree that is too deep or too large and return how many nodes it has."""
    pending = [(root, 0)]
    count = 0
    while pending:
        value, depth = pending.pop()
        if depth > MAX_TREE_DEPTH:
            raise ValueError("Código fonte excede a profundidade máxima")
        if isinstance(value, (list, tuple)):
            pending.extend((item, depth + 1) for item in value)
        elif (names := NODE_FIELDS[type(value)]) is not None:
            count += 1
            if count > MAX_TREE_NODES:
                raise ValueError("Código fonte excede o limite de nós")
            pending.extend((getattr(value, name), depth + 1) for name in names)
    return count
