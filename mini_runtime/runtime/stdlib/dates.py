"""UTC date built-ins."""
from datetime import datetime, timedelta, timezone

from mini_runtime.semantics.type_algebra import Variant

SIGNATURES = {
    "now_utc": ([], "string"),
    "date_add_days": (["string", "int"], "Result[string, string]"),
    "date_diff_seconds": (["string", "string"], "Result[float, string]"),
}
NAMES = set(SIGNATURES)


def parse_date(value):
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return date.replace(tzinfo=timezone.utc) if date.tzinfo is None else date.astimezone(timezone.utc)


def call(name, values, budget=None):
    if name == "now_utc":
        if values:
            raise ValueError("now_utc não recebe argumentos")
        return datetime.now(timezone.utc).isoformat()
    expected = (str, int) if name == "date_add_days" else (str, str)
    if len(values) != 2 or tuple(type(x) for x in values) != expected:
        raise ValueError("Argumentos de data inválidos")
    try:
        if name == "date_add_days":
            result = (parse_date(values[0]) + timedelta(days=values[1])).isoformat()
        else:
            result = (parse_date(values[0]) - parse_date(values[1])).total_seconds()
        return Variant("Ok", result)
    except (ValueError, OverflowError) as error:
        return Variant("Err", str(error))
