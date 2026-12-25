"""Generate type-directed equality functions for native composite values."""
from mini_runtime.native.types import each_pending
from mini_runtime.semantics.typesystem import split_type


class EqualityHelpers:
    def __init__(self, checker, read_field, ctype, unbox):
        self.checker = checker
        self.read_field = read_field
        self.ctype = ctype
        self.unbox = unbox
        self.names = {}
        self.uses_json = False

    def compare(self, kind, left, right, trail):
        base, args = split_type(kind)
        if base == "Frozen":
            return self.compare(args[0], left, right, trail)
        if kind == "string":
            return f"(strcmp({left}, {right}) == 0)"
        if kind in ("int", "float", "bool"):
            return f"({left} == {right})"
        if kind == "json":
            self.uses_json = True
            return f"json_equal({left}, {right})"
        if base == "fn":
            raise ValueError("funções não podem ser comparadas")
        if kind == "?":
            return "true"  # No value has an unknown type.
        name = self.names.setdefault(kind, f"mini_equal_{len(self.names)}")
        return f"{name}({left}, {right}, {trail})"

    def emit(self):
        definitions = []
        for kind, name in each_pending(self.names):
            base, args = split_type(kind)
            lines = [f"static bool {name}({self.ctype(kind)} a, {self.ctype(kind)} b, const MiniEqualPair *trail) {{",
                     "    if (a == b) return true;",
                     "    for (const MiniEqualPair *p = trail; p; p = p->prev)",
                     '        if (p->a == a && p->b == b) stop("Coleções cíclicas não são permitidas");',
                     "    MiniEqualPair pair = {a, b, trail};"]
            if base in ("list", "dict", "set"):
                lines.append("    if (a->len != b->len) return false;")
                if base != "list":
                    lines.append("    dict_pack(a);")
                lines.append("    for (size_t i = 0; i < a->len; ++i) {")
                if base == "list":
                    left = self.unbox(args[0], "a->items[i]")
                    right = self.unbox(args[0], "b->items[i]")
                else:
                    lines.append("        size_t j = dict_find(b, a->items[i].key);")
                    lines.append("        if (j == NO_ENTRY) return false;")
                    left = self.unbox(args[-1], "a->items[i].value")
                    right = self.unbox(args[-1], "b->items[j].value")
                if base != "set":
                    condition = self.compare(args[-1], left, right, "&pair")
                    lines.append(f"        if (!{condition}) return false;")
                lines.append("    }")
            elif base in ("Option", "Result"):
                lines.append("    if (a->tag != b->tag) return false;")
                tags = [(1, args[0])] if base == "Option" else [(2, args[0]), (3, args[1])]
                lines.append("    if (a->tag == 0) return true;")
                for tag, inner in tags:
                    if inner == "?":
                        lines.append(f'    if (a->tag == {tag}) stop("Valor inválido");')
                    else:
                        condition = self.compare(inner, self.unbox(inner, "a->value"),
                                                 self.unbox(inner, "b->value"), "&pair")
                        lines.append(f"    if (a->tag == {tag}) return {condition};")
                lines.append('    stop("Valor inválido");')
            elif base in self.checker.structs:
                for field, field_type in self.checker.fields_of(kind).items():
                    left, right = (self.read_field(kind, field_type, f"{side}->f_{field}") for side in "ab")
                    condition = self.compare(field_type, left, right, "&pair")
                    lines.append(f"    if (!{condition}) return false;")
            elif base in self.checker.enums:
                lines.append("    if (a->tag != b->tag) return false;")
                for tag, fields in enumerate(self.checker.variants_of(kind).values()):
                    for field, field_type in fields.items():
                        left, right = (self.read_field(kind, field_type, f"{side}->as.v_{tag}.f_{field}") for side in "ab")
                        condition = self.compare(field_type, left, right, "&pair")
                        lines.append(f"    if (a->tag == {tag} && !{condition}) return false;")
            else:
                raise ValueError(f"Comparação nativa não suportada para {kind}")
            lines.extend(["    return true;", "}"])
            definitions.extend(lines)
        if not self.names:
            return []
        prototypes = [f"static bool {name}({self.ctype(kind)} a, {self.ctype(kind)} b, const MiniEqualPair *trail);"
                      for kind, name in self.names.items()]
        return ["typedef struct MiniEqualPair { const void *a, *b; const struct MiniEqualPair *prev; } MiniEqualPair;",
                *prototypes, *definitions]
