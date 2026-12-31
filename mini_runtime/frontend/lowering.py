"""Translate match, compound and list assignment and $"..." strings to simpler nodes for the checker, the VM and the C backend."""
from mini_runtime.frontend.ast_nodes import (
    Assign, Binary, BlockValue, Call, Constant, Formatted, If, Index, IsVariant, Literal, Member, SetField, SetIndex, Shape, Unary, Variable, VariantField,
)
from mini_runtime.frontend.matching import VARIANTS
from mini_runtime.semantics.builtin_catalog import FORMAT

# These names keep a value that is evaluated once. No program can use them.
SUBJECT, CONTAINER, POSITION, ITEM, BLOCK_VALUE = "(match)", "(container)", "(position)", "(item)", "(value)"
COLLECTED = "(list)"  # The list or dictionary that a value like [x for x in xs] builds.
ELEMENT = "(element)"  # That of a loop like for [a, b] in lists.
PAIR = "(pair)"  # What the second name of a loop receives, when it is taken apart too.


def at(token, node):
    node.token = token
    return node


def balanced(token, op, operands):
    """Join operands in order. Halving keeps the tree shallow."""
    if len(operands) == 1:
        return operands[0]
    middle = len(operands) // 2
    return at(token, Binary(balanced(token, op, operands[:middle]), op, balanced(token, op, operands[middle:])))


def subject(node):
    """Return the statement that evaluates the value of a match once."""
    return at(node.value.token, Assign(SUBJECT, node.value, declared=True))


def branches(node):
    """Yield what each case tests, the statements that name its values, its guard and its body.

    A case that accepts whatever is left has no test.
    """
    for case in node.cases:
        value = at(case.token, Variable(SUBJECT))
        yield None if case is node.cases[-1] else condition(case, value), bindings(case, value), case.guard, case.body


def condition(case, value):
    """Return the condition for any of the patterns of a case, or None if one of them has nothing to test."""
    options = [tests(pattern, value) for pattern in case.patterns]
    if not all(options):
        return None
    return balanced(case.token, "or", [balanced(case.token, "and", option) for option in options])


def tests(pattern, value):
    """Return the conditions for a value to fit a pattern. Each one can only be evaluated if those before it are true."""
    token = pattern.token
    if isinstance(pattern, Constant):
        if pattern.high is None:
            return [at(token, Binary(value, "==", pattern.low))]
        return [at(token, Binary(value, ">=", pattern.low)), at(token, Binary(value, "<=", pattern.high))]
    if pattern.capture:
        return []
    if pattern.name in VARIANTS:
        test = at(token, Call("is_some" if VARIANTS[pattern.name] == "Option" else "is_ok", [value]))
        result = [test if pattern.name in ("Some", "Ok") else at(token, Unary("not", test))]
    else:
        result = [] if pattern.fields else [at(token, IsVariant(value, pattern.name))]
    return result + [test for part, inner in inside(pattern, value) for test in tests(part, inner)]


def inside(pattern, value):
    """Yield each pattern inside another with the expression that reads its value."""
    for position, part in enumerate(pattern.parts or ()):
        if pattern.name in VARIANTS:
            inner = Call("unwrap_err" if pattern.name == "Err" else "unwrap", [value])
        elif pattern.fields:
            inner = Member(value, pattern.fields[position])
            inner.name_token = None  # The program does not write the name of the field.
        else:
            inner = VariantField(value, pattern.name, position)
        yield part, at(part.token, inner)


def bindings(case, value):
    """Return the statements that name the values of a case. With several options, the first that fits gives the values."""
    if not case.names:
        return []
    *others, last = case.patterns
    found = {pattern.name: (pattern.token, inner) for pattern, inner in named(last, value)}
    for option in reversed(others):
        fits = balanced(option.token, "and", tests(option, value))
        for pattern, inner in named(option, value):
            found[pattern.name] = pattern.token, choice(pattern.token, fits, inner, found[pattern.name][1])
    return [at(token, Assign(name, inner, declared=True)) for name, (token, inner) in found.items()]


def named(pattern, value):
    """Yield each pattern that gives a name with the expression that reads its value."""
    if isinstance(pattern, Shape) and pattern.capture and pattern.name != "_":
        yield pattern, value
    elif isinstance(pattern, Shape):
        for part, inner in inside(pattern, value):
            yield from named(part, inner)


def choice(token, condition, yes, no):
    node = at(token, If(condition, [at(token, BlockValue(yes))], [at(token, BlockValue(no))]))
    node.gives_value = True
    return node


def update(node):
    """Return the statements of a compound assignment, which evaluates its target once."""
    target, before = node.target, []

    def once(name, value):
        """Evaluate a part of the target before the assignment, unless repeating it has no effect."""
        if isinstance(value, (Literal, Variable)):
            return value
        before.append(at(value.token, Assign(name, value, declared=True)))
        return at(value.token, Variable(name))

    if isinstance(target, Member):
        name_token = target.name_token
        target = at(target.token, Member(once(CONTAINER, target.value), target.name))
        target.name_token = name_token
    elif isinstance(target, Index):
        target = at(target.token, Index(once(CONTAINER, target.value), once(POSITION, target.index)))
    value = at(node.token, Binary(target, node.op, node.value))
    if isinstance(target, Variable):
        change = Assign(target.name, value)
    else:
        change = (SetField if isinstance(target, Member) else SetIndex)(target, value)
    return [*before, at(node.token, change)]


def structure_problem(node, structs):
    """Tell why the names of let Point(x, y) = point do not fit the structure, or None. The fields come by structure."""
    fields = structs.get(node.structure)
    if fields is None:
        return f"{node.structure} não é uma estrutura; para ler os valores de uma variante, use match"
    if len(fields) != len(node.targets):  # The name of a tuple already tells its size.
        return (f"{node.structure} tem {len(fields)} campo{'s' * (len(fields) != 1)} ({', '.join(fields)}), "
                f"mas há {len(node.targets)} nome{'s' * (len(node.targets) != 1)}; use _ para ignorar um campo")
    return None


def store(node):
    """Return the statements that put an unpacked element in an index or field, whose own parts are evaluated first."""
    change = type(node)(node.target, at(node.token, Variable(ITEM)))
    return [at(node.token, Assign(ITEM, node.value, declared=True)), at(node.token, change)]


def method_call(node):
    """Return the call of the function behind a method that the checker found."""
    labels = [None, *node.labels] if node.labels else []
    call = at(node.token, Call(node.function, [node.callee.value, *node.args], labels))
    if hasattr(node, "full_type"):
        call.full_type = node.full_type
    return call


def joined(node):
    """Return the expression that builds the text of a $"..." string."""
    pieces = []
    for part in node.parts:
        if isinstance(part, Formatted):
            options = (part.align, part.width, -1 if part.places is None else part.places, part.marks)
            part = at(part.token, Call(FORMAT, [part.value, *(at(part.token, Literal(option)) for option in options)]))
        elif not isinstance(part, Literal) or type(part.value) is not str:
            text = at(part.token, Call("to_string", [part]))
            part = at(part.token, Call("unwrap", [text]))
        pieces.append(part)
    return balanced(node.token, "+", pieces) if pieces else at(node.token, Literal(""))
