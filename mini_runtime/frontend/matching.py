"""Rules for the cases of a match statement."""
from mini_runtime.frontend.ast_nodes import Literal, Unary
from mini_runtime.frontend.diagnostics import SourceError

VARIANTS = {"Some": "Option", "Nothing": "Option", "Ok": "Result", "Err": "Result"}
COMPLETE = {"Option": ("Some", "Nothing"), "Result": ("Ok", "Err"), "bool": (True, False)}
LITERALS = {int: "int", str: "string", bool: "bool"}


def family(case):
    """Return the type that a case selects from, or None for else."""
    if case.tag == "enum":
        return "enum"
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
        kinds = {family(case)}
        if case.tag is None:
            kinds = {LITERALS[type(value.value)] for value in case.values}
        if kinds != {node.family or family(case)}:
            raise SourceError("os casos de um match devem ser do mesmo tipo", case.token)
        node.family = family(case)
        for option in [value.value for value in case.values] or [case.tag]:
            if option in seen:
                raise SourceError(f"caso repetido: {shown(option)}", case.token)
            seen.add(option)
    if not node.cases:
        raise SourceError("match exige ao menos um caso", token)
    # The variants of an enum are only known after its declaration is found.
    if node.cases[-1].tag != "else" and node.family != "enum":
        missing = [shown(option) for option in COMPLETE.get(node.family, ()) if option not in seen]
        if missing or node.family not in COMPLETE:
            raise SourceError(f"match incompleto: falta {' e '.join(missing) or 'else'}", token)


def literal(node, token):
    """Return the constant of a case, which may be a negative integer."""
    if isinstance(node, Unary) and node.op == "-" and isinstance(node.operand, Literal) \
            and type(node.operand.value) is int:
        node = Literal(-node.operand.value)
        node.token = token
    if not isinstance(node, Literal) or type(node.value) not in LITERALS:
        raise SourceError("casos aceitam apenas int, string e bool", token)
    return node
