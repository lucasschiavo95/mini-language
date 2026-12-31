"""Rules for the cases of a match statement."""
from mini_runtime.frontend.ast_nodes import Constant, Literal, Shape, Unary, captures
from mini_runtime.frontend.coverage import Coverage, case_name
from mini_runtime.frontend.diagnostics import SourceError, suggestion
from mini_runtime.semantics.type_algebra import described_type, is_tuple, merge_types, split_type

VARIANTS = {"Some": "Option", "Nothing": "Option", "Ok": "Result", "Err": "Result"}
LITERALS = {int: "int", str: "string", bool: "bool"}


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

    def check(self, node, kind="?"):
        patterns = [pattern for case in node.cases for pattern in case.patterns]
        self.resolve(patterns, kind)
        for case in node.cases:
            self.check_names(case)
        coverage = Coverage(node, kind, self.options)
        coverage.refuse_unreachable()
        missing = node.cases[-1].patterns and coverage.missing()
        if missing:
            raise SourceError(f"match incompleto: falta {' e '.join(missing)}", node.token)

    def check_names(self, case):
        """Check that the options of a case give the same names to values of the same types."""
        first = None
        for pattern in case.patterns:
            found = {}
            for item in captures(pattern):
                if item.name in found:
                    raise SourceError(f"nome repetido no caso: {item.name}", item.token)
                found[item.name] = item
            first = found if first is None else first
            if first.keys() != found.keys():
                name = min(first.keys() ^ found.keys())
                raise SourceError(f"as opções de um caso devem dar os mesmos nomes, e {name} não está em todas; use _", pattern.token)
            for name, item in found.items():
                if merge_types(first[name].type_name, item.type_name) is None:
                    raise SourceError(f"{name} tem tipos diferentes nas opções: {first[name].type_name} e {item.type_name}", item.token)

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
        return self.declared_type(patterns)

    def declared_type(self, patterns):
        """Return the enum or structure that has the names of the patterns, or ? if none of them is one for sure."""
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
            name = next((pattern for pattern in patterns if family(pattern) == "enum" and pattern.parts is None), None)
            hint = f"; {name.name} é lido como uma variante, e else recebe os outros valores" if name else ""
            raise SourceError(f"os casos de um match devem ser do mesmo tipo{hint}", name.token if name else token)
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
                pattern.type_name = kind
                return
        expected = family(pattern)
        if expected == "enum":
            if variants is None and fields is None:
                wrapper = {"Option": "Some", "Result": "Ok"}.get(base)
                hint = f"; para usar o valor, escreva {wrapper}({pattern.name})" if wrapper and pattern.parts is None else ""
                owner = described_type(pattern.name) if is_tuple(pattern.name) else "um enum"
                raise SourceError(f"os casos são de {owner}, recebido {kind}{hint}", pattern.token)
        elif expected != base:
            raise SourceError(f"os casos exigem {expected}, recebido {kind}", pattern.token)
        if isinstance(pattern, Constant) or expected != "enum":
            return
        if fields is None:
            self.refuse_qualified([pattern])
            if pattern.name not in variants:
                raise SourceError(f"{base} não tem o caso {case_name(pattern)}{suggestion(pattern.name, variants)}", pattern.token)
            fields = variants[pattern.name]
            pattern.head = pattern.name
            self.used(base, (pattern.name,), pattern.token)
        elif pattern.structure != base:
            raise SourceError(f"esperado {described_type(base)}, recebido o caso {case_name(pattern)}", pattern.token)
        else:
            pattern.head, pattern.fields = base, list(fields)
        if pattern.parts is not None and len(pattern.parts) != len(fields):
            names = ", ".join(fields) or "nenhum"
            raise SourceError(f"quantidade incorreta de nomes em {pattern.name}; os campos são: {names}", pattern.token)
