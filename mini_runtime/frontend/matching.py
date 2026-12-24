"""Rules for the cases of a match statement."""
from mini_runtime.frontend.ast_nodes import Constant, Literal, Shape, Unary
from mini_runtime.frontend.diagnostics import SourceError, suggestion
from mini_runtime.semantics.type_algebra import split_type

VARIANTS = {"Some": "Option", "Nothing": "Option", "Ok": "Result", "Err": "Result"}
LITERALS = {int: "int", str: "string", bool: "bool"}
MAX_WORK = 2_000_000  # Cases compared before giving up on a match with too many combinations.


def literal(node, token):
    """Return the constant of a case, which may be a negative integer."""
    if isinstance(node, Unary) and node.op == "-" and isinstance(node.operand, Literal) \
            and type(node.operand.value) is int:
        node = Literal(-node.operand.value)
        node.token = token
    if not isinstance(node, Literal) or type(node.value) not in LITERALS:
        raise SourceError("casos aceitam apenas int, string e bool", token)
    return node


def family(pattern):
    """Return the type that a case selects from. Enums and structures only have a name when their type is known."""
    if isinstance(pattern, Constant):
        return LITERALS[type(pattern.low.value)]
    return None if pattern.capture else VARIANTS.get(pattern.name, "enum")


def exact(pattern):
    """Return the value of a constant that is not a range, or None. The type keeps true apart from 1."""
    if isinstance(pattern, Constant) and pattern.high is None:
        return type(pattern.low.value), pattern.low.value
    return None


class Cases:
    """Check the cases of a match, given the type of its value.

    Without types, the type is ? and the enum is the one that has every variant of the cases.
    """

    def __init__(self, enums, structs, variants_of=None, fields_of=None, used=None):
        self.enums, self.structs = enums, structs
        self.typed = variants_of is not None
        self.variants_of = variants_of or (lambda kind: enums.get(split_type(kind)[0]))
        self.fields_of = fields_of or (lambda kind: structs.get(split_type(kind)[0]))
        self.used = used or (lambda kind, names, token: None)
        self.work = 0
        self.token = None

    def check(self, node, kind="?"):
        self.token = node.token
        patterns = [pattern for case in node.cases for pattern in case.patterns]
        self.resolve(patterns, kind)
        for case in node.cases:
            if len(case.patterns) > 1 and case.names:
                raise SourceError("um caso com várias opções não pode dar nomes a valores; use _", case.token)
        self.refuse_unreachable(node.cases, kind)
        if node.cases[-1].patterns:
            missing = self.missing(node.cases, patterns, kind)
            if missing:
                raise SourceError(f"match incompleto: falta {' e '.join(missing)}", node.token)

    # What each pattern means depends on the type of the value in its place.

    def options(self, kind, patterns):
        """Return the names that a value can have in a place, with the types inside each one, or None for other types."""
        kind = self.known(kind, patterns)
        base, args = split_type(kind)
        if base == "bool":
            return {True: [], False: []}
        if base == "Option":
            return {"Some": [args[0]], "Nothing": []}
        if base == "Result":
            return {"Ok": [args[0]], "Err": [args[1]]}
        variants = self.variants_of(kind)
        if variants:
            return {name: list(fields.values()) for name, fields in variants.items()}
        fields = self.fields_of(kind)
        return None if fields is None else {base: list(fields.values())}

    def known(self, kind, patterns):
        """Return the type of a place or, if nothing tells it, the one that the patterns suggest."""
        base = split_type(kind)[0]
        if kind != "?" and (self.typed or base in self.enums or base in self.structs
                            or base in ("bool", "Option", "Result", "int", "string")):
            return kind
        suggested = next(filter(None, map(family, patterns)), None)
        if suggested in ("Option", "Result"):
            return f"{suggested}[?]" if suggested == "Option" else "Result[?, ?]"
        if suggested not in (None, "enum"):
            return suggested
        shapes = [pattern for pattern in patterns if not pattern.capture] or [
            pattern for pattern in patterns if any(pattern.name in variants for variants in self.enums.values())]
        if not shapes:
            return "?"
        names = {pattern.name for pattern in shapes}
        candidates = [enum for enum, variants in self.enums.items() if names <= set(variants)]
        structures = [name for name in {pattern.structure for pattern in shapes} if name in self.structs]
        if len(structures) == 1 and all(pattern.structure in structures for pattern in shapes):
            candidates += structures
        if candidates:
            # The number of values inside tells apart types with the same names. After that, the smallest
            # enum is the most likely to have all its variants in the cases.
            return min(candidates, key=lambda name: (not self.sizes_fit(name, shapes), len(self.enums.get(name, ()))))
        self.refuse_qualified(patterns)
        raise SourceError(f"nenhum enum tem os casos: {', '.join(sorted(names))}", shapes[0].token)

    def sizes_fit(self, name, shapes):
        variants = self.enums.get(name)
        return all(shape.parts is None or len(shape.parts) == len(variants[shape.name] if variants else self.structs[name])
                   for shape in shapes)

    def refuse_qualified(self, patterns):
        for pattern in patterns:
            if isinstance(pattern, Shape) and "." in pattern.name and pattern.structure not in self.structs:
                raise SourceError(f"escreva só o nome da variante, sem {pattern.name.rpartition('.')[0]}.", pattern.token)

    def resolve(self, patterns, kind):
        """Find what each name in the same place of the cases is and check that all of them fit the type."""
        families = {family(pattern) for pattern in patterns} - {None}
        if len(families) > 1:
            first = family(next(pattern for pattern in patterns if family(pattern)))
            token = next(pattern.token for pattern in patterns if family(pattern) not in (first, None))
            raise SourceError("os casos de um match devem ser do mesmo tipo", token)
        kind = self.known(kind, patterns)
        inside = {}
        for pattern in patterns:
            self.fit(pattern, kind)
            if isinstance(pattern, Shape) and pattern.parts is not None:
                inside.setdefault(pattern.name, []).append(pattern)
        for same in inside.values():
            kinds = self.options(kind, patterns)[same[0].head]
            for position, inner in enumerate(kinds):
                self.resolve([pattern.parts[position] for pattern in same], inner)

    def fit(self, pattern, kind):
        base = split_type(kind)[0]
        variants, fields = self.variants_of(kind), self.fields_of(kind)
        if isinstance(pattern, Shape) and pattern.capture:
            # A name alone inside a case is a variant if the type has one, and otherwise names the value.
            pattern.capture = not variants or pattern.name not in variants
            if pattern.capture:
                return
        expected = family(pattern)
        if expected == "enum":
            if variants is None and fields is None:
                raise SourceError(f"os casos são de um enum, recebido {kind}", pattern.token)
        elif expected != base:
            raise SourceError(f"os casos exigem {expected}, recebido {kind}", pattern.token)
        if isinstance(pattern, Constant) or expected != "enum":
            return
        if fields is None:
            self.refuse_qualified([pattern])
            if pattern.name not in variants:
                raise SourceError(f"{base} não tem o caso {pattern.name}{suggestion(pattern.name, variants)}", pattern.token)
            fields = variants[pattern.name]
            pattern.head = pattern.name
            self.used(base, (pattern.name,), pattern.token)
        elif pattern.structure != base:
            raise SourceError(f"esperado {base}, recebido o caso {pattern.name}", pattern.token)
        else:
            pattern.head, pattern.fields = base, list(fields)
        if pattern.parts is not None and len(pattern.parts) != len(fields):
            names = ", ".join(fields) or "nenhum"
            raise SourceError(f"quantidade incorreta de nomes em {pattern.name}; os campos são: {names}", pattern.token)

    # A row has one pattern for each place that is still to be compared. None accepts any value.

    def refuse_unreachable(self, cases, kind):
        """Refuse a case whose values are all accepted by the ones before it."""
        values, rows, written = set(), [], set()
        for case in cases:
            own_values, own_rows = set(), []
            for pattern in case.patterns:
                value = exact(pattern)
                repeated = value in values or value in own_values
                if value is None or not repeated and rows + own_rows:
                    accepted = [*rows, *own_rows, *([self.constant(item)] for item in ({*values, *own_values} if value is None else ()))]
                    repeated = self.uncovered(accepted, [plain(pattern)], [kind]) is None
                text = shown(pattern)
                if repeated:
                    if text in written:
                        raise SourceError(f"caso repetido: {text}", pattern.token)
                    raise SourceError(f"o caso {text} nunca é escolhido, pois os anteriores já o cobrem", pattern.token)
                written.add(text)
                if value is None:
                    own_rows.append([plain(pattern)])
                else:
                    own_values.add(value)
            if case.guard is None:
                values |= own_values
                rows += own_rows
            else:
                written -= {shown(pattern) for pattern in case.patterns}

    def constant(self, value):
        return Constant(Literal(value[1]))

    def missing(self, cases, patterns, kind):
        """Return what no case always accepts, since the condition of a case may refuse a value."""
        options = self.options(kind, patterns)
        if options is None:
            return ["else"]
        every = [[plain(pattern)] for pattern in patterns]
        rows = [[plain(pattern)] for case in cases if case.guard is None for pattern in case.patterns]
        result = []
        for name in options:
            wanted = [Constant(Literal(name)) if type(name) is bool else Shape(name, None, structure=name)]
            found = self.uncovered(rows, wanted, [kind])
            if found:
                result.append(found[0] + " sem condição" * (self.uncovered(every, wanted, [kind]) is None))
        return result

    def uncovered(self, rows, wanted, kinds):
        """Return texts of values that fit the wanted row and none of the others, or None if there are none."""
        self.work += len(rows) + 1
        if self.work > MAX_WORK:
            raise SourceError("o match tem casos demais para conferir; divida-o em partes", self.token)
        if not wanted:
            return None if rows else []
        first, rest = wanted[0], wanted[1:]
        column = [row[0] for row in rows if row[0] is not None]
        if not column and first is None:
            # No case looks at this place. Opening its type could also never end, if the type is inside itself.
            found = self.uncovered([row[1:] for row in rows], rest, kinds[1:])
            return None if found is None else ["_", *found]
        options = self.options(kinds[0], column if first is None else [*column, first])
        if options is None:
            return self.uncovered_constant(rows, column, first, rest, kinds[1:])
        used = {head(pattern) for pattern in column}
        names = list(options) if first is None else [head(first)]
        # A name that no case has decides alone, as every other row accepts it or not whatever it is.
        names = [name for name in names if name not in used][:1] or names
        for name in names:
            size = len(options[name])
            inner = [[*parts(row[0], size), *row[1:]] for row in rows if row[0] is None or head(row[0]) == name]
            found = self.uncovered(inner, [*parts(first, size), *rest], [*options[name], *kinds[1:]])
            if found is not None:
                return [described(name, found[:size], name in used), *found[size:]]
        return None

    def uncovered_constant(self, rows, column, first, rest, kinds):
        """Do the same for a place with numbers or texts, which always have more values than the cases."""
        if first is None:
            choices = [("_", lambda pattern: False)]
        elif type(first.low.value) is str:
            choices = [(shown(first), lambda pattern: pattern.low.value == first.low.value)]
        else:
            low, high = bounds(first)
            # No case starts or ends inside these parts of the range, so any of their numbers stands for the others.
            cuts = {low, *(edge for pattern in column for start, end in [bounds(pattern)] for edge in (start, end + 1) if low < edge <= high)}
            choices = [(str(cut), lambda pattern, cut=cut: bounds(pattern)[0] <= cut <= bounds(pattern)[1]) for cut in sorted(cuts)]
        for text, accepts in choices:
            found = self.uncovered([row[1:] for row in rows if row[0] is None or accepts(row[0])], rest, kinds)
            if found is not None:
                return [text, *found]
        return None


def plain(pattern):
    """Return a pattern without what only gives a name, which accepts any value."""
    return None if isinstance(pattern, Shape) and pattern.capture else pattern


def head(pattern):
    return pattern.low.value if isinstance(pattern, Constant) else pattern.head


def parts(pattern, size):
    if pattern is None or isinstance(pattern, Constant) or pattern.parts is None:
        return [None] * size
    return [plain(part) for part in pattern.parts]


def bounds(pattern):
    return pattern.low.value, (pattern.high or pattern.low).value


def described(name, inside, used):
    """Write a value that no case accepts. If the cases have its name, what is inside tells the difference."""
    text = str(name).lower() if type(name) is bool else name
    return f"{text}({', '.join(inside)})" if inside and (used or set(inside) != {"_"}) else text


def shown(pattern):
    """Write a pattern without the names that it gives."""
    if isinstance(pattern, Constant):
        values = [item.value for item in (pattern.low, pattern.high) if item]
        return "..".join(str(value).lower() if type(value) is bool else f'"{value}"' if type(value) is str else str(value) for value in values)
    if pattern.capture:
        return "_"
    return described(pattern.name, [shown(part) for part in pattern.parts or ()], False)
