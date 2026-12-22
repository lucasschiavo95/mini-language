"""Rules of the match statement shared by the parser, the checker, the VM and the C backend."""
from mini_runtime.frontend.ast_nodes import Assign, Binary, Call, Literal, Unary, Variable
from mini_runtime.frontend.diagnostics import SourceError

VARIANTS = {"Some": "Option", "Nothing": "Option", "Ok": "Result", "Err": "Result"}
COMPLETE = {"Option": ("Some", "Nothing"), "Result": ("Ok", "Err"), "bool": (True, False)}
LITERALS = {int: "int", str: "string", bool: "bool"}
# The matched value is kept under a name that no program can use.
SUBJECT = "(match)"


def family(case):
    """Return the type that a case selects from, or None for else."""
    if case.values:
        return LITERALS[type(case.values[0].value)]
    return VARIANTS.get(case.tag)


def shown(option):
    return str(option).lower() if type(option) is bool else str(option)


def validate_cases(node, token):
    """Refuse mixed, repeated or missing cases and set the type that the cases select from."""
    seen = set()
    for index, case in enumerate(node.cases):
        if case.tag == "else":
            if index != len(node.cases) - 1:
                raise SourceError("else deve ser o último caso", case.token)
            continue
        kinds = {LITERALS[type(value.value)] for value in case.values} or {family(case)}
        if kinds != {node.family or family(case)}:
            raise SourceError("os casos de um match devem ser do mesmo tipo", case.token)
        node.family = family(case)
        for option in [value.value for value in case.values] or [case.tag]:
            if option in seen:
                raise SourceError(f"caso repetido: {shown(option)}", case.token)
            seen.add(option)
    if not node.cases:
        raise SourceError("match exige ao menos um caso", token)
    if node.cases[-1].tag != "else":
        missing = [shown(option) for option in COMPLETE.get(node.family, ()) if option not in seen]
        if missing or node.family not in COMPLETE:
            raise SourceError(f"match incompleto: falta {' e '.join(missing) or 'else'}", token)


def subject(node):
    """Return the statement that evaluates the matched value once."""
    return at(node.value.token, Assign(SUBJECT, node.value, declared=True))


def branches(node):
    """Yield the condition and the statements of each case. The last case needs no condition."""
    for case in node.cases:
        yield None if case is node.cases[-1] else condition(case), binding(case) + list(case.body)


def at(token, node):
    node.token = token
    return node


def condition(case):
    def call(name):
        return at(case.token, Call(name, [at(case.token, Variable(SUBJECT))]))

    def any_of(tests):
        # Halving keeps the tree shallow for long lists of values.
        if len(tests) == 1:
            return tests[0]
        middle = len(tests) // 2
        return at(case.token, Binary(any_of(tests[:middle]), "or", any_of(tests[middle:])))

    if case.values:
        return any_of([at(case.token, Binary(at(case.token, Variable(SUBJECT)), "==", value)) for value in case.values])
    test = call("is_some" if VARIANTS[case.tag] == "Option" else "is_ok")
    return test if case.tag in ("Some", "Ok") else at(case.token, Unary("not", test))


def binding(case):
    """Return the statement that names the value inside a variant."""
    if not case.name:
        return []
    value = Call("unwrap_err" if case.tag == "Err" else "unwrap", [at(case.token, Variable(SUBJECT))])
    return [at(case.token, Assign(case.name, at(case.token, value), declared=True))]


def literal(node, token):
    """Return the constant of a case, which may be a negative integer."""
    if isinstance(node, Unary) and node.op == "-" and isinstance(node.operand, Literal) \
            and type(node.operand.value) is int:
        node = at(token, Literal(-node.operand.value))
    if not isinstance(node, Literal) or type(node.value) not in LITERALS:
        raise SourceError("casos aceitam apenas int, string e bool", token)
    return node
