"""Translate match, compound assignment and $"..." strings to simpler nodes for the checker, the VM and the C backend."""
from mini_runtime.frontend.ast_nodes import (
    Assign, Binary, Call, Index, Literal, Member, SetField, SetIndex, Unary, Variable,
)
from mini_runtime.frontend.matching import VARIANTS

# These names keep a value that is evaluated once. No program can use them.
SUBJECT, CONTAINER, POSITION = "(match)", "(container)", "(position)"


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
    """Yield the condition and the statements of each case. The last case needs no condition."""
    for case in node.cases:
        yield None if case is node.cases[-1] else condition(case), binding(case) + list(case.body)


def condition(case):
    value = at(case.token, Variable(SUBJECT))
    if case.values:
        tests = [at(case.token, Binary(value, "==", option)) for option in case.values]
        return balanced(case.token, "or", tests)
    test = at(case.token, Call("is_some" if VARIANTS[case.tag] == "Option" else "is_ok", [value]))
    return test if case.tag in ("Some", "Ok") else at(case.token, Unary("not", test))


def binding(case):
    """Return the statement that names the value inside a variant."""
    if not case.name:
        return []
    value = Call("unwrap_err" if case.tag == "Err" else "unwrap", [at(case.token, Variable(SUBJECT))])
    return [at(case.token, Assign(case.name, at(case.token, value), declared=True))]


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
        target = at(target.token, Member(once(CONTAINER, target.value), target.name))
    elif isinstance(target, Index):
        target = at(target.token, Index(once(CONTAINER, target.value), once(POSITION, target.index)))
    value = at(node.token, Binary(target, node.op, node.value))
    if isinstance(target, Variable):
        change = Assign(target.name, value)
    else:
        change = (SetField if isinstance(target, Member) else SetIndex)(target, value)
    return [*before, at(node.token, change)]


def joined(node):
    """Return the expression that builds the text of a $"..." string."""
    pieces = []
    for part in node.parts:
        if not isinstance(part, Literal) or type(part.value) is not str:
            text = at(part.token, Call("to_string", [part]))
            part = at(part.token, Call("unwrap", [text]))
        pieces.append(part)
    return balanced(node.token, "+", pieces) if pieces else at(node.token, Literal(""))
