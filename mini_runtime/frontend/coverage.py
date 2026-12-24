"""Find the values that no case of a match accepts and the cases that are never chosen."""
from mini_runtime.frontend.ast_nodes import Constant, Literal, Shape
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.semantics.type_algebra import is_tuple

MAX_WORK = 2_000_000  # Cases compared before giving up on a match with too many combinations.


class Coverage:
    """Compare the cases of a match as the rows of a table.

    A row has one pattern for each place that is still to be compared. None accepts any value.
    """

    def __init__(self, node, kind, options):
        self.cases, self.token, self.kind = node.cases, node.token, kind
        self.options = options  # Return the names that a value can have, given its type and the patterns in its place.
        self.work = 0

    def refuse_unreachable(self):
        """Refuse a case whose values are all accepted by the ones before it."""
        # Constants stay apart from the other rows, as a match may have thousands of them.
        constants, rows, written = set(), [], set()
        for case in self.cases:
            before = len(rows), set(constants) if case.guard else None, set(written) if case.guard else None
            for pattern in case.patterns:
                value, text = exact(pattern), shown(pattern)
                if value in constants or self.covered(pattern, rows if value else [*rows, *map(constant_row, constants)]):
                    if text in written:
                        raise SourceError(f"caso repetido: {text}", pattern.token)
                    raise SourceError(f"o caso {text} nunca é escolhido, pois os anteriores já o cobrem", pattern.token)
                written.add(text)
                if value:
                    constants.add(value)
                else:
                    rows.append([plain(pattern)])
            if case.guard:
                # Its condition may refuse any value, so the next cases do not count on it.
                del rows[before[0]:]
                constants, written = before[1:]

    def covered(self, pattern, rows):
        return bool(rows) and self.uncovered(rows, [plain(pattern)], [self.kind]) is None

    def missing(self):
        """Return what no case always accepts, since the condition of a case may refuse a value."""
        every = [[plain(pattern)] for case in self.cases for pattern in case.patterns]
        rows = [[plain(pattern)] for case in self.cases if case.guard is None for pattern in case.patterns]
        options = self.options(self.kind, [row[0] for row in every])
        if options is None:
            return ["else"]
        result = []
        for name in options:
            wanted = [Constant(Literal(name)) if type(name) is bool else Shape(name, None, structure=name)]
            found = self.uncovered(rows, wanted, [self.kind])
            if found:
                result.append(found[0] + " sem condição" * (self.uncovered(every, wanted, [self.kind]) is None))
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


def exact(pattern):
    """Return the value of a constant that is not a range, or None. The type keeps true apart from 1."""
    if isinstance(pattern, Constant) and pattern.high is None:
        return type(pattern.low.value), pattern.low.value
    return None


def constant_row(value):
    return [Constant(Literal(value[1]))]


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
    if type(name) is str and is_tuple(name):
        return f"({', '.join(inside)})"
    return f"{text}({', '.join(inside)})" if inside and (used or set(inside) != {"_"}) else text


def case_name(pattern):
    """Return the name of a case as messages show it. A tuple has none."""
    return shown(pattern) if is_tuple(pattern.name) else pattern.name


def shown(pattern):
    """Write a pattern without the names that it gives."""
    if isinstance(pattern, Constant):
        values = [item.value for item in (pattern.low, pattern.high) if item]
        return "..".join(str(value).lower() if type(value) is bool else f'"{value}"' if type(value) is str else str(value) for value in values)
    if pattern.capture:
        return "_"
    return described(pattern.name, [shown(part) for part in pattern.parts or ()], False)
