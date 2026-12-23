"""Match named and positional arguments to parameters."""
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
