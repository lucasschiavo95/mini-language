"""Built-ins for regular expressions. Their work counts against the instruction limit."""
from mini_runtime.runtime.regex import compile_pattern
from mini_runtime.runtime.stdlib.text import limit_length, require_text
from mini_runtime.semantics.type_algebra import Variant

SIGNATURES = {
    "regex_test": (["string", "string"], "bool"),
    "regex_find": (["string", "string"], "Option[list[string]]"),
    "regex_find_all": (["string", "string"], "list[string]"),
    "regex_replace": (["string", "string", "string"], "string"),
}
NAMES = set(SIGNATURES)
WORK_PER_STEP = 8


def call(name, values, budget=None):
    if len(values) != len(SIGNATURES[name][0]):
        raise ValueError(f"{name} exige {len(SIGNATURES[name][0])} argumentos")
    require_text(name, *values)
    text, source, *new = values
    return ACTIONS[name](compile_pattern(source), text, budget, *new)


def meter(budget):
    """Return a function that charges the work of the matcher as instructions of the program."""
    owed = 0

    def spend(work):
        nonlocal owed
        owed += work
        if budget and owed >= WORK_PER_STEP:
            budget.spend(owed // WORK_PER_STEP)
            owed %= WORK_PER_STEP
    return spend


def test(pattern, text, budget):
    return pattern.search(text, 0, meter(budget)) is not None


def find(pattern, text, budget):
    """Return the text of the first match and of its groups, which is empty for a group that took no part."""
    slots = pattern.search(text, 0, meter(budget))
    if slots is None:
        return Variant("Nothing", None)
    return Variant("Some", [group_text(text, slots, number) for number in range(pattern.groups + 1)])


def group_text(text, slots, number):
    start, end = slots[2 * number:2 * number + 2]
    return text[start:end] if start >= 0 and end >= 0 else ""


def find_all(pattern, text, budget):
    limit = budget.limits.max_collection_items if budget else 1_000_000
    found = []
    for slots in pattern.matches(text, meter(budget)):
        if len(found) == limit:
            raise ValueError("Limite de tamanho de coleção atingido")
        found.append(group_text(text, slots, 0))
    return found


def replace(pattern, text, budget, new):
    pieces, last, size = [], 0, 0
    template = replacement(new, pattern.groups)
    for slots in pattern.matches(text, meter(budget)):
        added = [text[last:slots[0]], *(group_text(text, slots, part) if type(part) is int else part for part in template)]
        last = slots[1]
        size += sum(map(len, added))
        limit_length(budget, size)
        pieces.extend(added)
    limit_length(budget, size + len(text) - last)
    return "".join([*pieces, text[last:]])


def replacement(new, groups):
    """Split the new text into pieces and numbers of groups, written as $1. $$ stands for the sign itself."""
    parts, index = [], 0
    while index < len(new):
        end = new.find("$", index)
        if end < 0:
            break
        following = new[end + 1:end + 2]
        parts.append(new[index:end])
        if following == "$":
            parts.append("$")
        elif following and following in "0123456789":
            if int(following) > groups:
                raise ValueError(f"regex_replace: a expressão não tem o grupo ${following}")
            parts.append(int(following))
        else:
            raise ValueError("regex_replace: depois de $ vem o número de um grupo; para o próprio sinal, use $$")
        index = end + 2
    return [*parts, new[index:]]


ACTIONS = {"regex_test": test, "regex_find": find, "regex_find_all": find_all, "regex_replace": replace}
