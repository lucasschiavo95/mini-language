"""Names that can follow a value and a dot, by the types that the checker finds."""
import re

from mini_runtime.editor.workspace import Recorder
from mini_runtime.frontend.ast_nodes import Import, Variable, dotted
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.lexer import tokenize
from mini_runtime.frontend.modules import Linker
from mini_runtime.semantics.type_algebra import is_tuple

MARK = "mini_completion"  # The name written after the dot, whose owner is wanted.
CLOSING = {"(": ")", "[": "]", "{": "}"}
VALUE = re.compile(r"(?:[^\W\d]\w*|[)\]\"])\.(\w*)$")
# A name with fields, calls and indices, without brackets inside others.
CHAIN = re.compile(r"[^\W\d]\w*(?:\.\w+|\([^()\[\]]*\)|\[[^()\[\]]*\])*\.$")


class Found(Exception):
    """Stop the checks with the names that can take the place of the mark."""


class Finder(Recorder):
    def type_of_Member(self, node, scope):
        if node.name != MARK:
            return super().type_of_Member(node, scope)
        name = dotted(node.value)
        if name in self.enums and not (isinstance(node.value, Variable) and scope.lookup(name)):
            raise Found(list(self.enums[name]))
        kind = self.expression(node.value, scope)
        owner = f"{self.declared_type(kind)}."
        methods = [name[len(owner):] for name in self.functions if name.startswith(owner)]
        raise Found([*(() if is_tuple(kind) else self.fields_of(kind) or ()), *methods])


def member_names(path, source, line, column, files):
    """Return the names that can follow the dot before a position, or nothing if there is no value before it."""
    lines = source.split("\n")
    before, after = lines[line - 1][:column - 1], lines[line - 1][column - 1:]
    written = VALUE.search(before)
    if not written:
        return []
    before = before[:written.start(1)]
    for text in candidates(lines[:line - 1], before, after, lines[line:]):
        for linked in (True, False):
            # A module that is missing or has errors does not hide what the file itself declares.
            try:
                nodes = parse_source(text, source_name=str(path))
                if linked:
                    nodes = Linker(files).link(nodes, path.parent, tests=True)
                Finder().check([node for node in nodes if not isinstance(node, Import)])
            except Found as found:
                return found.args[0]
            except (ValueError, OSError, ArithmeticError):
                continue
    return []


def candidates(above, before, after, below):
    """Return versions of a source with the mark, from the most complete to the most likely to have no syntax errors."""
    marked = before + MARK
    alone = CHAIN.search(before)
    # The mark may end a condition, which needs a block.
    texts = [[*above, marked + re.sub(r"^\w*", "", after), *below], *closed([*above, marked]), *closed([*above, marked + " { }"])]
    if alone:
        # The rest of the line may be unfinished, as in if value.
        texts += [[*above, alone[0] + MARK, *below], *closed([*above, alone[0] + MARK])]
    return ["\n".join(text) for text in texts]


def closed(lines):
    """Return lines with the brackets that they leave open closed, or nothing if they have invalid tokens."""
    opened, match = [], None
    try:
        tokens = [token for token in tokenize("\n".join(lines)) if token.kind != "STRING"]
    except ValueError:
        return []
    for token in tokens:
        if token.value == "match":
            match = len(opened)
        elif token.value in CLOSING:
            opened.append((CLOSING[token.value], match == len(opened) and token.value == "{"))
            match = None if opened[-1][1] else match
        elif opened and token.value == opened[-1][0]:
            opened.pop()
    # A match may still lack cases, which else replaces.
    return [[*lines[:-1], lines[-1] + "".join(("\nelse { }" if cases and other else "") + bracket for bracket, cases in reversed(opened))]
            for other in ((False, True) if any(cases for _, cases in opened) else (False,))]
