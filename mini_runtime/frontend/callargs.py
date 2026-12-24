"""Match named and positional arguments to parameters."""
COPY_FORM = "copy exige o valor e, para uma estrutura, os campos que mudam, como em copy(p, x: 1)"


def changed_fields(labels, count):
    """Return the names of the fields that a call of copy changes, which follow the value."""
    names = labels[1:]
    if not count or count > 1 and not labels or labels[:1] not in ([], [None]) or None in names:
        raise ValueError(COPY_FORM)
    repeated = next((name for index, name in enumerate(names) if name in names[:index]), None)
    if repeated:
        raise ValueError(f"Argumento repetido: {repeated}")
    return names


def argument_order(params, labels):
    """Map declared parameter positions to evaluated argument positions."""
    names = [name for name, _ in params]
    unknown = next((label for label in labels if label is not None and label not in names), None)
    if unknown:
        raise ValueError(f"Argumento desconhecido: {unknown}")
    if len(params) != len(labels):
        raise ValueError("Quantidade incorreta de argumentos")
    order = [None] * len(names)
    for index, label in enumerate(labels):
        position = index if label is None else names.index(label)
        if order[position] is not None:
            raise ValueError(f"Argumento repetido: {names[position]}")
        order[position] = index
    if any(index is None for index in order):
        raise ValueError("Argumento obrigatório ausente")
    return order
