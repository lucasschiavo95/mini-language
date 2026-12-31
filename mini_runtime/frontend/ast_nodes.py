"""Syntax tree of the Mini language."""
from dataclasses import dataclass, field, fields, is_dataclass


class NodeFields(dict):
    """The names of the fields of each class of nodes, or None for any other class."""

    def __missing__(self, kind):
        names = self[kind] = tuple(item.name for item in fields(kind)) if is_dataclass(kind) else None
        return names


NODE_FIELDS = NodeFields()


def described(self):
    return f"{type(self).__name__}({', '.join(f'{name}={getattr(self, name)!r}' for name in NODE_FIELDS[type(self)])})"


def node(kind):
    """Give a class of nodes its constructor. Making the other methods for each class would delay the start of every program."""
    kind.__repr__ = described
    return dataclass(eq=False, repr=False)(kind)


class NodeVisitor:
    """Call the method named after the class of a syntax node."""

    def visit_node(self, prefix, node, *args):
        method = getattr(self, prefix + type(node).__name__, None)
        if method is None:
            raise TypeError(f"Nó desconhecido: {type(node).__name__}")
        return method(node, *args)


class Block(list):
    """Statements with their source boundaries."""
    def __init__(self, items, start, end):
        super().__init__(items)
        self.start = start
        self.end = end


class Clause(Block):
    """What a for or if inside brackets governs. The names of the for are also visible before it."""


@node
class Literal:
    value: object


@node
class Variable:
    name: str


@node
class Unary:
    op: str
    operand: object


@node
class Binary:
    left: object
    op: str
    right: object


@node
class Call:
    name: str
    args: list
    labels: list = field(default_factory=list)


@node
class CallValue:
    """A call of a method or of the function that an expression gives, as in account.close() or handlers[0](1)."""
    callee: object
    args: list
    labels: list = field(default_factory=list)
    function: str | None = None  # The method that the checker found, or "" if it found a function in a field.


@node
class FunctionName:
    """A function of the program used as a value."""
    name: str


@node
class Lambda:
    """An anonymous function. After => it has a single return statement."""
    params: list
    result_type: str | None
    body: list
    captures: list = field(default_factory=list)  # Local variables around it whose values it keeps.
    arrow: bool = False


@node
class ListLiteral:
    items: list


@node
class CollectionLoop:
    """A list like [x * 2 for x in xs if x > 0] or a dictionary like {x: x * 2 for x in xs}.

    The innermost statement of the loop is a Collect.
    """
    loop: object
    base: str  # The type without its arguments: list or dict.


@node
class DictLiteral:
    items: list


@node
class Index:
    value: object
    index: object


@node
class Slice:
    """The part of a list or string between two positions, as in xs[1:3]."""
    value: object
    start: object
    end: object


@node
class Member:
    value: object
    name: str


@node
class SetIndex:
    target: Index
    value: object


@node
class Interpolation:
    """The text pieces and expressions of a $"..." string."""
    parts: list


@node
class Formatted:
    """A value of a $"..." string with a format: the alignment (<, >, ^, 0 or none), the width, the decimal places and the marks.

    The last mark comes before the decimal places, and the one before it, if any, separates the thousands.
    The letter of a base takes the place of the marks.
    """
    value: object
    align: str
    width: int
    places: int | None
    marks: str = ""


@node
class SetField:
    target: Member
    value: object


@node
class Update:
    """A compound assignment such as += to a name, index or field."""
    target: object
    op: str
    value: object


@node
class Assign:
    name: str
    value: object
    declared: bool = False
    type_name: str | None = None
    constant: bool = False


@node
class Item:
    """The element of the list being unpacked that belongs to the target at this position."""
    position: int


@node
class Unpack:
    """An assignment like [a, b] = values or let Point(x, y) = point. Each target is a statement whose value is an Item."""
    value: object
    targets: list
    type_name: str | None = None
    structure: str | None = None  # The type whose fields take the place of the elements of a list.


@node
class ExpressionStatement:
    value: object
    discarded: bool = False  # Whether the program says with the name _ that it does not use the value.


@node
class Print:
    value: object


@node
class BlockValue:
    """The value at the end of each block of an if or match used as an expression."""
    value: object


@node
class Collect:
    """Add a value to the list, or a key and its value to the dictionary, that the loops around it build."""
    key: object
    value: object


@node
class If:
    condition: object
    body: list
    otherwise: list


@node
class Constant:
    """A case like 5, "a" or true, or a range like 1..5, which includes both ends."""
    low: Literal
    high: Literal | None = None


@node
class Shape:
    """A case like Some(x), a variant of an enum or a structure, with a pattern for each value inside.

    Without parts, whatever is inside is accepted. A capture is a name alone inside another case, which names the
    value. The check of the cases turns it into a variant when the type has one with that name.
    """
    name: str
    parts: list | None
    capture: bool = False
    structure: str | None = None  # The structure that the name stands for, if it is not a variant.
    head: str | None = None  # What tells this shape from the others of the same type.
    fields: list | None = None  # The names of the fields of a structure.
    type_name: str | None = None  # The type of the value that a capture names, if it is known.

    def __post_init__(self):
        self.head = self.head or self.name


def captures(pattern):
    """Return the patterns inside another that give a name to a value, in order."""
    if isinstance(pattern, Constant):
        return []
    if pattern.capture:
        return [] if pattern.name == "_" else [pattern]  # The name _ stands for a value that the case does not use.
    return [item for part in pattern.parts or () for item in captures(part)]


@node
class Case:
    """One alternative of a match, for any of its patterns. Without patterns, it is else.

    The guard is the condition after if, which may use the names that the patterns give.
    """
    patterns: list
    body: list
    guard: object = None

    @property
    def names(self):
        """The names that the case gives to values. Every pattern gives the same ones."""
        return [item.name for item in captures(self.patterns[0])] if self.patterns else []


@node
class Match:
    value: object
    cases: list


@node
class While:
    condition: object
    body: list


@node
class For:
    """A loop. With two names, the first receives the key or position and the second receives the value."""
    name: str
    iterable: object
    body: list
    value_name: str | None = None


@node
class Break:
    levels: int = 0  # How many loops around the nearest one it leaves too.


@node
class Continue:
    levels: int = 0


@node
class Try:
    body: list
    name: str | None
    handler: list
    final: list


@node
class Function:
    name: str
    params: list
    result_type: str | None
    body: list
    type_params: list = field(default_factory=list)
    defaults: list = field(default_factory=list)  # Pairs of a parameter and its value.
    method: bool = False  # Its name is Type.method and its first parameter receives the value before the dot.
    test: str | None = None  # The name of a test block, whose body only mini test runs.


@node
class Extern:
    name: str
    params: list
    result_type: str
    library: str
    symbol: str
    type_params: list = field(default_factory=list)


@node
class Struct:
    name: str
    fields: list
    defaults: list = field(default_factory=list)  # Pairs of a field and its value.
    type_params: list = field(default_factory=list)


@node
class Enum:
    name: str
    variants: list  # Pairs of a name and its fields, which are pairs like those of a structure.
    type_params: list = field(default_factory=list)


@node
class IsVariant:
    """Tell whether an enum value has a variant."""
    value: object
    variant: str


@node
class VariantField:
    """Read a field of a variant by its position."""
    value: object
    variant: str
    position: int


@node
class Import:
    name: str
    alias: str | None = None

    @property
    def local(self):
        """The name that the file uses for the module."""
        return self.alias or self.name


@node
class Return:
    value: object


def dotted(node):
    """Return the text of an expression like module.Type or value.field, or None for any other."""
    if isinstance(node, Variable):
        return node.name
    owner = dotted(node.value) if isinstance(node, Member) else None
    return owner and f"{owner}.{node.name}"


@node
class TypeAlias:
    """Another name for a type, as in type Grades = list[int]. The linker writes the type in the places that use it."""
    name: str
    kind: str


# What a program declares, which the other statements can use wherever it is.
DECLARATIONS = (Function, Extern, Struct, Enum, TypeAlias)


def is_test(node):
    return isinstance(node, Function) and node.test is not None


def without_tests(nodes):
    return [node for node in nodes if not is_test(node)]
