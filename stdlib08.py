from datetime import datetime, timedelta, timezone
import sys



NAMES = {"range", "append", "now_utc", "date_add_days", "date_diff_seconds",
         "log_info", "log_warn", "log_error"}


def typecheck(name, types):
    if name == "range":
        if len(types) not in (1, 2) or any(t != "int" for t in types):
            raise ValueError("range exige um ou dois inteiros")
        return "list[int]"
    if name == "append":
        from typesystem import compatible, element_type, is_list
        if len(types) != 2 or not is_list(types[0]) or not compatible(types[1], element_type(types[0])):
            raise ValueError("append exige lista e elemento compatível")
        return "bool"
    signatures = {
        "now_utc": ([], "string"),
        "date_add_days": (["string", "int"], "Result[string, string]"),
        "date_diff_seconds": (["string", "string"], "Result[float, string]"),
        "log_info": (["string"], "bool"),
        "log_warn": (["string"], "bool"),
        "log_error": (["string"], "bool"),
    }
    expected, result = signatures[name]
    if types != expected:
        raise ValueError(f"{name} exige ({', '.join(expected)})")
    return result


def parse_date(value):
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return date.replace(tzinfo=timezone.utc) if date.tzinfo is None else date.astimezone(timezone.utc)


def call(name, values, budget=None):
    from typesystem import Variant
    if name == "range":
        if len(values) not in (1, 2) or any(type(v) is not int for v in values):
            raise ValueError("range exige um ou dois inteiros")
        result = range(*values)
        limit = budget.limits.max_range if budget else 100_000
        try:
            size = len(result)
        except OverflowError:
            raise ValueError("range excede o limite configurado") from None
        if size > limit:
            raise ValueError(f"range excede {limit} elementos")
        return list(result)
    if name == "now_utc":
        if values:
            raise ValueError("now_utc não recebe argumentos")
        return datetime.now(timezone.utc).isoformat()
    if name.startswith("log_"):
        if len(values) != 1 or type(values[0]) is not str:
            raise ValueError("Log exige uma string")
        level = name[4:].upper()
        print(f"{datetime.now(timezone.utc).isoformat()} {level} {values[0]}", file=sys.stderr)
        return True
    if name in ("date_add_days", "date_diff_seconds"):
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
    raise ValueError(f"Operação desconhecida: {name}")
