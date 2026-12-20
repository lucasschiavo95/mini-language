"""Generate deep copies of native lists and dictionaries for freeze/thaw."""
from mini_runtime.semantics.typesystem import split_type


class CloneHelpers:
    def __init__(self, ctype, box, unbox):
        self.ctype, self.box, self.unbox = ctype, box, unbox
        self.names = {}

    def copy(self, kind, value):
        if split_type(kind)[0] not in ("list", "dict"):
            return value
        name = self.names.setdefault(kind, f"mini_clone_{len(self.names)}")
        return f"{name}({value})"

    def emit(self):
        definitions = []
        index = 0
        while index < len(self.names):
            kind, name = list(self.names.items())[index]
            index += 1
            base, args = split_type(kind)
            lines = [f"static {self.ctype(kind)} {name}({self.ctype(kind)} a) {{"]
            if base == "list":
                lines += ["    MiniList *b = list_new(a->len);", "    for (size_t i = 0; i < a->len; ++i) {"]
                value = self.copy(args[0], self.unbox(args[0], "a->items[i]"))
                lines += [f"        b->items[i] = {self.box(args[0], value)};", "    }"]
            else:
                from mini_runtime.tooling.native import member_field
                lines += [f"    MiniDict *b = dict_new('{member_field(args[0])}');",
                          "    for (size_t i = 0; i < a->len; ++i) {"]
                value = self.copy(args[1], self.unbox(args[1], "a->items[i].value"))
                lines += [f"        dict_put(b, a->items[i].key, {self.box(args[1], value)});", "    }"]
            definitions.extend([*lines, "    return b;", "}"])
        prototypes = [f"static {self.ctype(kind)} {name}({self.ctype(kind)} a);"
                      for kind, name in self.names.items()]
        return [*prototypes, *definitions]
