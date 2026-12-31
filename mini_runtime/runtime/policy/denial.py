"""The error of what a policy does not allow."""

MODES = {"read": "leitura", "write": "escrita"}


class PermissionDenied(ValueError):
    """It always stops the program, even in functions that return their other failures."""

    def __init__(self, kind, target):
        super().__init__(f"Permissão de {MODES.get(kind, kind)} negada: {target}; libere com --policy ou --unsafe")
