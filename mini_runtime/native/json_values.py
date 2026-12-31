"""Generate the C functions that turn the values of each type into json, and the ones that read them back."""
from mini_runtime.frontend.methods import default_function
from mini_runtime.native.types import box, c_string, ctype, each_pending, json_code, unbox
from mini_runtime.semantics.typesystem import PRIMITIVES, short_type, split_type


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
                lines.append("    MiniDict *b = dict_new(\"s\");")
                if base == "dict":
                    lines += ["    dict_pack(a);", "    for (size_t i = 0; i < a->len; ++i) {",
                              f"        value.p = {self.convert(args[1], unbox(args[1], 'a->items[i].value'), 'level + 1')};",
                              "        dict_put(b, \"s\", a->items[i].key, value);", "    }"]
                else:
                    for field, inner in self.checker.fields_of(kind).items():
                        lines += [f"    value.p = {self.convert(inner, self.read_field(kind, inner, f'a->f_{field}'), 'level + 1')};",
                                  f"    dict_put(b, \"s\", {box('string', c_string(field))}, value);"]
                lines += ["    return json_dict(b);", "}"]
            definitions += lines
        return [*(f"static MiniJson *{name}({ctype(kind)} a, int level);" for kind, name in self.names.items()), *definitions]


class JsonReaders:
    """The functions of from_json. Each one puts a value in its second argument, or tells what is wrong and returns false."""

    def __init__(self, emitter):
        self.emitter = emitter
        self.names, self.results = {}, {}
        self.definitions = []

    def result(self, kind, source, value):
        """Return the C expression of from_json for a text or a json value."""
        read = f"json_parse({value})" if source == "string" else f"json_whole({value})"
        if kind == "json":
            return read
        if kind not in self.results:
            self.results[kind] = f"json_result_{len(self.results)}"
            self.emitter.fallible.add(self.results[kind])
            reader = self.reader(kind)
            self.definitions += [
                f"static MiniVariant *{self.results[kind]}(MiniVariant *read) {{", "    if (read->tag == 3) return read;",
                f'    JsonFault fault = {{"", ""}}; {ctype(kind)} value = 0;', f"    if (!{reader}(read->value.p, &value, &fault)) return json_fault(&fault);",
                f"    return variant_new(2, {box(kind, 'value')});", "}"]
        return f"{self.results[kind]}({read})"

    def reader(self, kind):
        if kind == "json" or kind in PRIMITIVES:
            return f"json_to_{kind}"
        if kind not in self.names:
            self.names[kind] = f"json_into_{len(self.names)}"
            opening = f"static bool {self.names[kind]}(MiniJson *a, {ctype(kind)} *out, JsonFault *fault)"
            self.definitions.append(f"{opening};")
            lines = self.body(kind)  # It declares the readers of the types inside this one.
            self.definitions += [f"{opening} {{", *(f"    {line}" for line in lines), "}"]
        return self.names[kind]

    def body(self, kind):
        base, args = split_type(kind)
        expected = c_string(short_type(kind))
        if base == "Option":
            return ["if (a->type == 'n') { *out = variant_new(0, (MiniValue){0}); return true; }", f"{ctype(args[0])} item = 0;",
                    f"if (!{self.reader(args[0])}(a, &item, fault)) return false;", f"*out = variant_new(1, {box(args[0], 'item')});", "return true;"]
        if base == "list":
            return [f"if (a->type != 'l') return json_refuse(fault, {expected}, a);", "MiniList *from = a->value.p, *b = list_new(from->len);",
                    "for (size_t i = 0; i < from->len; ++i) {", f"    {ctype(args[0])} item = 0;",
                    f"    if (!{self.reader(args[0])}(from->items[i].p, &item, fault)) return json_inside_item(fault, i);",
                    f"    b->items[i] = {box(args[0], 'item')};", "}", "*out = b;", "return true;"]
        if base == "dict":
            return [f"if (a->type != 'd') return json_refuse(fault, {expected}, a);", "MiniDict *from = a->value.p, *b = dict_new(\"s\");", "dict_pack(from);",
                    "for (size_t i = 0; i < from->len; ++i) {", f"    {ctype(args[1])} item = 0;",
                    f"    if (!{self.reader(args[1])}(from->items[i].value.p, &item, fault)) return json_inside_key(fault, from->items[i].key.s);",
                    f"    dict_put(b, \"s\", from->items[i].key, {box(args[1], 'item')});", "}", "*out = b;", "return true;"]
        return self.structure(kind, base, expected)

    def structure(self, kind, base, expected):
        emitter, lines, values = self.emitter, [f"if (a->type != 'd') return json_refuse(fault, {expected}, a);", "MiniJson *found;"], []
        for i, (field, inner) in enumerate(emitter.checker.fields_of(kind).items()):
            name, function = c_string(field), default_function(base, field)
            if function in emitter.checker.functions:
                generic = emitter.checker.functions[function].type_params
                missing = f"f_{i} = {emitter.specialize(function, [], inner) if generic else emitter.functions[function]}();"
            elif split_type(inner)[0] == "Option":
                missing = f"f_{i} = variant_new(0, (MiniValue){{0}});"
            else:
                missing = f"return json_missing(fault, {name});"
            lines += [f"{ctype(inner)} f_{i} = 0;", f"if ((found = json_field(a, {name}))) {{",
                      f"    if (!{self.reader(inner)}(found, &f_{i}, fault)) return json_inside(fault, {name});", f"}} else {missing}"]
            values.append(emitter.field_value(kind, inner, f"f_{i}"))
        return [*lines, f"*out = {emitter.constructor_symbol(base)}({', '.join(values)});", "return true;"]
