"""Match named and positional arguments to parameters."""
def argument_order(params, labels):
    """Map declared parameter positions to evaluated argument positions."""
    if len(params) != len(labels):
        raise ValueError("Quantidade incorreta de argumentos")
    names = [name for name, _ in params]
    order = [None] * len(names)
    for index, label in enumerate(labels):
        if label is None:
            position = index
        elif label in names:
            position = names.index(label)
        else:
            raise ValueError(f"Argumento desconhecido: {label}")
        if order[position] is not None:
            raise ValueError(f"Argumento repetido: {names[position]}")
        order[position] = index
    if any(index is None for index in order):
        raise ValueError("Argumento obrigatório ausente")
    return order
