"""UTC date built-ins, which read the same ISO 8601 texts in every version of Python."""
import re

from mini_runtime.lazy import LazyModule
from mini_runtime.semantics.type_algebra import Variant

dt = LazyModule("datetime")

SIGNATURES = {
    "now_utc": ([], "string"),
    "date_add_days": (["string", "int"], "Result[string, string]"),
    "date_diff_seconds": (["string", "string"], "Result[float, string]"),
}
NAMES = set(SIGNATURES)
# A date, with an optional time and zone. Either every part has its separators or none has.
DATE = (
    r"([0-9]{4})(?:-([0-9]{2})-([0-9]{2})|([0-9]{2})([0-9]{2})|-W([0-9]{2})(?:-([0-9]))?|W([0-9]{2})([0-9])?)"
    r"(?:[Tt ]([0-9]{2})(?::([0-9]{2})(?::([0-9]{2})(?:[.,]([0-9]+))?)?|([0-9]{2})(?:([0-9]{2})(?:[.,]([0-9]+))?)?)?"
    r"(?: ?(?:[Zz]|([+-])([0-9]{2})(?::([0-9]{2})(?::([0-9]{2}))?|([0-9]{2})([0-9]{2})?)?))?)?")
OUT_OF_RANGE = "A data sai do intervalo de 0001-01-01 a 9999-12-31"


def parse_date(text):
    found = re.fullmatch(DATE, text)
    if not found:
        raise ValueError(f'Data inválida: "{text}"; use uma como 2026-12-31 ou 2026-12-31T23:59:59Z')
    part = [None, *found.groups()]
    number = [int(value) if value and value.isdigit() else 0 for value in part]
    fraction = (part[13] or part[16] or "")[:6].ljust(6, "0")
    offset = [number[18], number[19] or number[21], number[20] or number[22]]
    try:
        if part[6] or part[8]:
            day = dt.date.fromisocalendar(number[1], number[6] or number[8], int(part[7] or part[9] or 1))
        else:
            day = dt.date(number[1], number[2] or number[4], number[3] or number[5])
        if offset[0] > 23 or max(offset) > 59:
            raise ValueError("offset")
        moment = dt.datetime(day.year, day.month, day.day, number[10], number[11] or number[14], number[12] or number[15], int(fraction), dt.timezone.utc)
    except (ValueError, OverflowError):
        raise ValueError(f'A data não existe: "{text}"') from None
    distance = dt.timedelta(hours=offset[0], minutes=offset[1], seconds=offset[2])
    return moment + distance if part[17] == "-" else moment - distance


def call(name, values, budget=None):
    if name == "now_utc":
        if values:
            raise ValueError("now_utc não recebe argumentos")
        return dt.datetime.now(dt.timezone.utc).isoformat()
    expected = (str, int) if name == "date_add_days" else (str, str)
    if len(values) != 2 or tuple(type(x) for x in values) != expected:
        raise ValueError("Argumentos de data inválidos")
    try:
        if name == "date_add_days":
            result = (parse_date(values[0]) + dt.timedelta(days=values[1])).isoformat()
        else:
            result = (parse_date(values[0]) - parse_date(values[1])).total_seconds()
        return Variant("Ok", result)
    except OverflowError:
        return Variant("Err", OUT_OF_RANGE)
    except ValueError as error:
        return Variant("Err", str(error))
