"""C expressions of the built-in functions supported by the native backend.

Each entry receives the result type, the argument types and the C names of the
arguments.
"""
from mini_runtime.native.runtime_case import case_runtime
from mini_runtime.native.runtime_dates import date_runtime
from mini_runtime.native.runtime_files import file_runtime
from mini_runtime.native.runtime_folders import folder_runtime
from mini_runtime.native.runtime_json import json_runtime
from mini_runtime.native.runtime_process import process_runtime
from mini_runtime.native.runtime_program import options_runtime, program_runtime
from mini_runtime.native.runtime_regex import regex_runtime
from mini_runtime.native.runtime_tables import letter_runtime
from mini_runtime.native.runtime_windows import windows_runtime
from mini_runtime.native.types import box, c_string, json_code, key_field, member_field, order_text, unbox
from mini_runtime.runtime.stdlib.patterns import NAMES as PATTERNS
from mini_runtime.semantics.builtin_catalog import FORMAT, JSON_READERS
from mini_runtime.semantics.typesystem import is_tuple, split_type

FILES = ("read_text", "try_read_text", "write_text", "file_exists", "file_is_file")
FOLDERS = ("list_dir", "make_dir", "copy_file", "move_file", "delete_file", "glob_files", "join_path", "path_name", "path_parent", "write_text_atomic")
JSON = ("json_parse", "json_get", *JSON_READERS)
DATES = ("date_add_days", "date_diff_seconds")
LOGS = ("log_info", "log_warn", "log_error")
OPTIONS = ("parse_options", "options_help", "has_flag")
# The parts of the runtime that enter the program only with these functions.
OPTIONAL = {**dict.fromkeys(PATTERNS, (letter_runtime, regex_runtime)), **dict.fromkeys(("upper", "lower"), (case_runtime,)),
            **dict.fromkeys(FILES, (windows_runtime, file_runtime)), **dict.fromkeys(("args", "eprint", "env"), (windows_runtime, program_runtime)),
            **dict.fromkeys((*FOLDERS, "cwd"), (windows_runtime, file_runtime, folder_runtime)),
            **dict.fromkeys((*JSON, "json_stringify", "json"), (json_runtime,)),
            "run_process": (windows_runtime, file_runtime, process_runtime),
            **dict.fromkeys(("now_utc", *DATES, *LOGS), (windows_runtime, date_runtime)),
            **dict.fromkeys(OPTIONS, (letter_runtime, options_runtime))}
VARIANT_TAGS = {"Nothing": 0, "Some": 1, "Ok": 2, "Err": 3}


def helper(name, *extra):
    """Call a C function with the arguments and optional fixed values."""
    return lambda kind, types, args: f"{name}({', '.join([*args, *extra])})"


def variant(name):
    def call(kind, types, args):
        value = box(types[0], args[0]) if args else "(MiniValue){0}"
        return f"variant_new({VARIANT_TAGS[name]}, {value})"
    return call


def ok(kind, value):
    return f"variant_new(2, {box(kind, value)})"


def to_string(kind, types, args):
    value = args[0]
    return ok("string", {"int": f"integer_text({value})", "float": f"float_text({value})",
                         "bool": f'({value} ? "true" : "false")', "string": value}[types[0]])


def format_text(kind, types, args):
    value, align, width, places, marks = args
    text = {"int": f"based_text({value}, {marks})", "string": value, "bool": f'({value} ? "true" : "false")',
            "float": f"marked_text(places_text({value}, {places}), {marks})"}[types[0]]
    if types[0] not in ("int", "float"):
        return f"format_text({text}, {align}, {width}, false)"
    return f"format_text({text}, {align}, {width}, true)"


def to_int(kind, types, args):
    if types[0] == "bool":
        return f"variant_new(3, {box('string', c_string('bool não é inteiro'))})"
    if types[0] == "int":
        return ok("int", args[0])
    return f"text_to_int({args[0]}, 10)" if types[0] == "string" else f"float_to_int({args[0]})"


def to_float(kind, types, args):
    if types[0] == "bool":
        return f"variant_new(3, {box('string', c_string('bool não é número'))})"
    return f"text_to_float({args[0]})" if types[0] == "string" else ok("float", f"(double){args[0]}")


def unwrap(kind, types, args):
    return unbox(kind, f"variant_value({args[0]}, '{member_field(split_type(types[0])[1][-1])}')")


def value_or(kind, types, args):
    option, default = args
    return f"({option}->tag == 1 || {option}->tag == 2 ? {unbox(kind, f'{option}->value')} : {default})"


def get(kind, types, args):
    key_type = split_type(types[0])[1][0]
    return f"dict_get_option({args[0]}, {box(key_type, args[1])})"


def append(kind, types, args):
    item_type = split_type(types[0])[1][0]
    return f"list_append({args[0]}, {box(item_type, args[1])})"


def length(kind, types, args):
    return f"text_len({args[0]})" if types[0] == "string" else f"((int64_t){args[0]}->len)"


def absolute(kind, types, args):
    value = args[0]
    return f"({value} < 0 ? sub_i(0, {value}) : {value})" if kind == "int" else f"fabs({value})"


def number_range(kind, types, args):
    start, end, step = {1: ("INT64_C(0)", *args, "1"), 2: (*args, "1"), 3: args}[len(args)]
    return f"range_list({start}, {end}, {step})"


def sort(kind, types, args):
    element = split_type(kind)[1][0]
    return f"list_sort({args[0]}, {order_text(element)})"


def take_slice(kind, types, args):
    end = args[2] if len(args) == 3 else "INT64_MAX"
    return f"{'text_slice' if kind == 'string' else 'list_slice'}({args[0]}, {args[1]}, {end})"


def remove(kind, types, args):
    base, inner = split_type(types[0])
    if base == "list":
        return unbox(kind, f"list_remove({args[0]}, {args[1]})")
    if base == "set":
        return f"set_remove({args[0]}, {box(inner[0], args[1])})"
    return unbox(kind, f"dict_remove({args[0]}, '{key_field(inner[0])}', {box(inner[0], args[1])})")


def insert(kind, types, args):
    item_type = split_type(types[0])[1][0]
    return f"list_insert({args[0]}, {args[1]}, {box(item_type, args[2])})"


def make_set(kind, types, args):
    field = key_field(split_type(kind)[1][0])
    return f"set_from_list('{field}', {args[0]})" if args else f"dict_new('{field}')"


def add(kind, types, args):
    item_type = types[1]
    return f"set_add({args[0]}, '{key_field(item_type)}', {box(item_type, args[1])})"


def combine(name, *extra):
    """Call a C function that makes a set from two others."""
    return lambda kind, types, args: f"{name}('{key_field(split_type(kind)[1][0])}', {', '.join([*args, *extra])})"


def total(kind, types, args):
    return f"{'sum_i' if kind == 'int' else 'sum_f'}({args[0]}, {args[1] if len(args) == 2 else '0'})"


def extreme(name):
    def call(kind, types, args):
        if len(args) == 1:
            return unbox(kind, f"list_extreme({args[0]}, {order_text(kind)}, {'true' if name == 'min' else 'false'})")
        first, second = args
        op = "<" if name == "min" else ">"
        chosen = (f"strcmp({second}, {first}) {op} 0" if kind == "string" else
                  f"tuple_order({order_text(kind)}, {second}, {first}) {op} 0" if is_tuple(kind) else f"{second} {op} {first}")
        return f"({chosen} ? {second} : {first})"
    return call


def round_number(kind, types, args):
    return f"round_places({args[0]}, {args[1]})" if len(args) == 2 else f"whole(nearbyint({args[0]}))"


def power(kind, types, args):
    return f"power_{'i' if kind == 'int' else 'f'}({args[0]}, {args[1]})"


BUILTIN_CALLS = {
    **{name: variant(name) for name in VARIANT_TAGS},
    "is_some": lambda kind, types, args: f"({args[0]}->tag == 1)",
    "is_ok": lambda kind, types, args: f"({args[0]}->tag == 2)",
    "unwrap": unwrap,
    "unwrap_err": lambda kind, types, args: unbox(kind, f"variant_error({args[0]})"),
    "value_or": value_or,
    "to_string": to_string,
    FORMAT: format_text,
    "to_int": to_int,
    "to_float": to_float,
    "parse_int": lambda kind, types, args: f"text_to_int({args[0]}, {args[1] if len(args) == 2 else 10})",
    "parse_float": helper("text_to_float"),
    "get": get,
    "keys": helper("dict_key_list"),
    "append": append,
    "len": length,
    "range": number_range,
    "sort": sort,
    "slice": take_slice,
    "remove": remove,
    "insert": insert,
    "reverse": lambda kind, types, args: f"{'text' if kind == 'string' else 'list'}_reverse({args[0]})",
    "values": lambda kind, types, args: f"dict_{'key' if split_type(types[0])[0] == 'set' else 'value'}_list({args[0]})",
    "set": make_set,
    "add": add,
    "union": combine("set_union"),
    "intersection": combine("set_select", "true"),
    "difference": combine("set_select", "false"),
    "sum": total,
    "round": round_number,
    "floor": lambda kind, types, args: f"whole(floor({args[0]}))",
    "ceil": lambda kind, types, args: f"whole(ceil({args[0]}))",
    "as_float": lambda kind, types, args: f"((double){args[0]})",
    "pow": power,
    "random_int": helper("random_int"),
    "random_float": helper("random_float"),
    "random_seed": helper("random_seed"),
    "random_item": lambda kind, types, args: unbox(kind, f"random_item({args[0]})"),
    "shuffle": helper("list_shuffle"),
    "replace": helper("text_replace"),
    "min": extreme("min"),
    "max": extreme("max"),
    "repeat": lambda kind, types, args: f"{'text' if kind == 'string' else 'list'}_repeat({args[0]}, {args[1]})",
    "unique": lambda kind, types, args: f"list_unique({args[0]}, {order_text(split_type(kind)[1][0])})",
    "char_code": helper("char_code"),
    "char_from_code": helper("char_from_code"),
    **{name: helper(name) for name in (*PATTERNS, *FILES, *FOLDERS, *JSON, *DATES, *OPTIONS)},
    "upper": helper("text_case", "true"),
    "lower": helper("text_case", "false"),
    "json_stringify": lambda kind, types, args: f'json_stringify("{json_code(types[0])}", {box(types[0], args[0])})',
    **{name: (lambda kind, types, args, level=name[4:].upper(): f'log_write("{level}", {args[0]})') for name in LOGS},
    "now_utc": helper("date_now"),
    "run_process": helper("run_process"),
    "env": helper("environment_value"),
    "cwd": helper("current_folder"),
    "args": helper("program_arguments"),
    "eprint": helper("error_print"),
    "exit": lambda kind, types, args: f"(program_exit({args[0]}), false)",
    "fail": lambda kind, types, args: f"(fail_reported({args[0]}), false)",
    "sqrt": helper("root"),
    "abs": absolute,
    "assert": lambda kind, types, args: f'({args[0]} ? true : (fail("Falha de assert"), false))',
    "trim": helper("text_trim"),
    "starts_with": helper("text_starts_with"),
    "ends_with": helper("text_ends_with"),
    "split_text": helper("text_split"),
    "join_text": helper("text_join"),
    "result_context": helper("result_context"),
    "parse_csv": helper("csv_parse"),
    "format_csv": helper("csv_format"),
    "path_stem": helper("path_stem_text", "false"),
    "path_suffix": helper("path_stem_text", "true"),
    "read_line": helper("input_line"),
    "path_is_absolute": helper("path_absolute"),
}
