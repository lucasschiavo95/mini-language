"""Translate match, compound and list assignment and $"..." strings to simpler nodes for the checker, the VM and the C backend."""
from mini_runtime.frontend.ast_nodes import (
    Assign, Binary, Call, Formatted, Index, IsVariant, Literal, Member, SetField, SetIndex, Unary, Variable, VariantField,
)
from mini_runtime.frontend.matching import VARIANTS
from mini_runtime.semantics.builtin_catalog import FORMAT

# These names keep a value that is evaluated once. No program can use them.
SUBJECT, CONTAINER, POSITION, ITEM, BLOCK_VALUE = "(match)", "(container)", "(position)", "(item)", "(value)"
ELEMENT = "(element)"  # That of a loop like for [a, b] in lists.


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

    The last case needs no test, since the others left nothing else.
    """
    for case in node.cases:
        yield None if case is node.cases[-1] else condition(case), binding(case), case.guard, case.body


def condition(case):
    value = at(case.token, Variable(SUBJECT))
    if case.values:
        tests = [at(case.token, IsVariant(value, option.value) if case.tag == "enum" else Binary(value, "==", option))
                 for option in case.values]
        return balanced(case.token, "or", tests)
    test = at(case.token, Call("is_some" if VARIANTS[case.tag] == "Option" else "is_ok", [value]))
    return test if case.tag in ("Some", "Ok") else at(case.token, Unary("not", test))


def binding(case):
    """Return the statements that name the values inside a variant."""
    value = at(case.token, Variable(SUBJECT))
    if case.tag == "enum":
        # The name _ stands for a field that the case does not use.
        parts = [(name, VariantField(value, case.values[0].value, position))
                 for position, name in enumerate(case.names) if name != "_"]
    else:
        parts = [(name, Call("unwrap_err" if case.tag == "Err" else "unwrap", [value])) for name in case.names]
    return [at(case.token, Assign(name, at(case.token, part), declared=True)) for name, part in parts]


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
    if len(fields) != len(node.targets):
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
            options = (part.align, part.width, -1 if part.places is None else part.places)
            part = at(part.token, Call(FORMAT, [part.value, *(at(part.token, Literal(option)) for option in options)]))
        elif not isinstance(part, Literal) or type(part.value) is not str:
            text = at(part.token, Call("to_string", [part]))
            part = at(part.token, Call("unwrap", [text]))
        pieces.append(part)
    return balanced(node.token, "+", pieces) if pieces else at(node.token, Literal(""))
