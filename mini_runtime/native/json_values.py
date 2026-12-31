"""Generate the C functions that turn the values of each type into json."""
from mini_runtime.native.types import box, c_string, ctype, each_pending, json_code, unbox
from mini_runtime.semantics.typesystem import PRIMITIVES, split_type


def plain(kind):
    """Tell whether json_stringify can write a type straight from its values, which then have few levels."""
    base, args = split_type(kind)
    return kind in (*PRIMITIVES, "?") or base in ("list", "dict") and plain(args[-1])


class JsonHelpers:
    def __init__(self, checker, read_field, fallible):
        self.checker, self.read_field, self.fallible = checker, read_field, fallible
        self.names = {}

    def stringify(self, kind, value):
        if plain(kind):
            return f'json_stringify("{json_code(kind)}", {box(kind, value)})'
        return f"json_text({self.convert(kind, value)})"

    def convert(self, kind, value, level="0"):
        """Return the C expression of a value as json, at a number of levels inside others."""
        if kind == "json":
            return value
        if kind in PRIMITIVES:
            return f"json_{kind}({value})"
        if kind == "?":
            return "json_new('n')"  # No value has an unknown type.
        if kind not in self.names:
            self.names[kind] = f"json_from_{len(self.names)}"
            self.fallible.add(self.names[kind])
        return f"{self.names[kind]}({value}, {level})"

    def emit(self):
        definitions = []
        for kind, name in each_pending(self.names):
            base, args = split_type(kind)
            lines = [f"static MiniJson *{name}({ctype(kind)} a, int level) {{"]
            if base == "Option":
                lines += ["    (void)level;", f"    return a->tag == 1 ? {self.convert(args[0], unbox(args[0], 'a->value'), 'level')} : json_new('n');", "}"]
                definitions += lines
                continue
            lines += ["    if (level >= JSON_DEPTH) fail(json_deep);", "    MiniValue value = {0};"]
            if base == "list":
                lines += ["    MiniList *b = list_new(a->len);", "    for (size_t i = 0; i < a->len; ++i) {",
                          f"        value.p = {self.convert(args[0], unbox(args[0], 'a->items[i]'), 'level + 1')};",
                          "        b->items[i] = value;", "    }", "    return json_list(b);", "}"]
            else:
                lines.append("    MiniDict *b = dict_new('s');")
                if base == "dict":
                    lines += ["    dict_pack(a);", "    for (size_t i = 0; i < a->len; ++i) {",
                              f"        value.p = {self.convert(args[1], unbox(args[1], 'a->items[i].value'), 'level + 1')};",
                              "        dict_put(b, 's', a->items[i].key, value);", "    }"]
                else:
                    for field, inner in self.checker.fields_of(kind).items():
                        lines += [f"    value.p = {self.convert(inner, self.read_field(kind, inner, f'a->f_{field}'), 'level + 1')};",
                                  f"    dict_put(b, 's', {box('string', c_string(field))}, value);"]
                lines += ["    return json_dict(b);", "}"]
            definitions += lines
        return [*(f"static MiniJson *{name}({ctype(kind)} a, int level);" for kind, name in self.names.items()), *definitions]
