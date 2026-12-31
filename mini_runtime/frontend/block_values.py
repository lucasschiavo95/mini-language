"""Rules for an if or match used as an expression, where every block ends with a value."""
from dataclasses import fields, is_dataclass

from mini_runtime.frontend.ast_nodes import (
    Block, BlockValue, Break, Continue, ExpressionStatement, For, Function, If, Lambda, Match, Return, While,
)
from mini_runtime.frontend.diagnostics import SourceError

LABELS = {If: "if", Match: "match"}


def give_value(node):
    """Turn the statement into an expression, whose value is the last one of the block that runs."""
    refuse_exits(node)
    mark_values(node)
    return node


def mark_values(node):
    label = "if" if hasattr(node, "lacks_else") else LABELS[type(node)]
    if isinstance(node, If) and not isinstance(node.otherwise, Block) or getattr(node, "lacks_else", False):
        raise SourceError("um if usado como valor precisa de else", node.token)
    for body in [node.body, node.otherwise] if isinstance(node, If) else [case.body for case in node.cases]:
        last = body[-1] if body else None
        if isinstance(last, (If, Match)):
            mark_values(last)  # Its blocks give the value.
        elif isinstance(last, ExpressionStatement) and not last.discarded:
            body[-1] = BlockValue(last.value)
            body[-1].token = last.token
        else:
            raise SourceError(f"cada bloco de um {label} usado como valor termina com um valor", last.token if last else body.end)
    node.gives_value = True


def refuse_exits(node, loops=0):
    """Refuse what would leave the expression before it has a value."""
    if isinstance(node, (list, tuple)):
        for item in node:
            refuse_exits(item, loops)
    elif isinstance(node, Return) or isinstance(node, (Break, Continue)) and node.levels >= loops:
        word = "return" if isinstance(node, Return) else "break" if isinstance(node, Break) else "continue"
        raise SourceError(f"{word} não pode sair de um if ou match usado como valor", node.token)
    # Functions have exits of their own, and an inner value was already checked.
    elif is_dataclass(node) and not isinstance(node, (Function, Lambda)) and not getattr(node, "gives_value", False):
        for field in fields(node):
            refuse_exits(getattr(node, field.name), loops + isinstance(node, (While, For)))
