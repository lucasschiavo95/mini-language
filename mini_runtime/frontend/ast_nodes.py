from dataclasses import dataclass, field


class Block(list):
    """Statements with their source boundaries."""
    def __init__(self, items, start, end):
        super().__init__(items)
        self.start = start
        self.end = end


@dataclass
class Literal:
    value: object


@dataclass
class Variable:
    name: str


@dataclass
class Unary:
    op: str
    operand: object


@dataclass
class Binary:
    left: object
    op: str
    right: object


@dataclass
class Call:
    name: str
    args: list
    labels: list = field(default_factory=list)


@dataclass
class ListLiteral:
    items: list


@dataclass
class DictLiteral:
    items: list


@dataclass
class Index:
    value: object
    index: object


@dataclass
class SetIndex:
    target: Index
    value: object


@dataclass
class Assign:
    name: str
    value: object
    declared: bool = False
    type_name: str | None = None
    constant: bool = False


@dataclass
class ExpressionStatement:
    value: object


@dataclass
class Print:
    value: object


@dataclass
class If:
    condition: object
    body: list
    otherwise: list


@dataclass
class While:
    condition: object
    body: list


@dataclass
class For:
    name: str
    iterable: object
    body: list


@dataclass
class Break:
    pass


@dataclass
class Continue:
    pass

@dataclass
class Try:
    body: list
    name: str | None
    handler: list
    final: list


@dataclass
class Function:
    name: str
    params: list
    result_type: str | None
    body: list
    type_params: list = field(default_factory=list)


@dataclass
class Extern:
    name: str
    params: list
    result_type: str
    library: str
    symbol: str
    type_params: list = field(default_factory=list)


@dataclass
class Member:
    value: object
    name: str


@dataclass
class Struct:
    name: str
    fields: list


@dataclass
class Import:
    name: str


@dataclass
class Return:
    value: object
