"""Load and normalize capability policy configuration."""
import json
from pathlib import Path

from mini_runtime.runtime.policy_files import real_path


def load_policy_values(filename):
    path = Path(filename).resolve()
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    names = ("read", "write", "hosts", "commands", "libraries", "env")
    if not isinstance(data, dict) or set(data) - set(names) - {"timeout"}:
        raise ValueError("Política inválida")
    values = {}
    for name in names:
        items = data.get(name, [])
        if not isinstance(items, list) or any(type(x) is not str or not x for x in items):
            raise ValueError(f"Lista inválida na política: {name}")
        if name in ("read", "write"):
            items = [str(real_path(path.parent / x)) for x in items]
        elif name == "commands":
            items = [str(real_path(path.parent / x)) if "/" in x or "\\" in x else x for x in items]
        elif name == "hosts":
            items = [x.lower() for x in items]
        values[name] = tuple(items)
    timeout = data.get("timeout", 30)
    if type(timeout) not in (int, float) or not 0 < timeout <= 3600:
        raise ValueError("Timeout deve estar entre 0 e 3600 segundos")
    return dict(**values, timeout=timeout)
