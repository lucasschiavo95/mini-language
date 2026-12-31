"""Tell variables from functions and find the variables that each anonymous function keeps."""
from dataclasses import dataclass, field

from mini_runtime.frontend.ast_nodes import (
    NODE_FIELDS, Assign, Call, CallValue, Enum, Function, FunctionName, Item, Lambda, Literal, Member, Return, Struct, TypeAlias, Unpack,
    Variable,
)
from mini_runtime.frontend.defaults import children
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.lowering import at
from mini_runtime.semantics.builtin_catalog import TASK_STARTERS, value_arity


def member_of(node):
    """Return the expression that gives the function called in value.field(...)."""
    head, *names = node.name.split(".")
    result = at(node.token, Variable(head))
    result.bound, result.top_level = getattr(node, "bound", False), getattr(node, "top_level", False)
    for name, token in zip(names, node.part_tokens[1:]):
        result = at(node.token, Member(result, name))
        result.name_token = token
    return result


def member_call(node):
    """Turn a call like value.name(...) into the call of a method or of the function that a field holds."""
    result = at(node.token, CallValue(member_of(node), node.args, node.labels))
    result.label_tokens = node.label_tokens
    return result


@dataclass(eq=False)
class Binding:
    """A variable of the program."""
    local: bool = True
    function: bool = False  # Its declaration already shows that it holds a function.
    changed: bool = False
    read: bool = False
    node: Assign | None = None  # The let that declares it, if it is local.


@dataclass
class Frame:
    """The scopes of a function. An anonymous one also sees those around it."""
    scopes: list = field(default_factory=lambda: [{}])
    node: Lambda | None = None
    parent: object = None
    captures: dict = field(default_factory=dict)


def holds_function(node):
    if isinstance(node, Assign):
        return isinstance(node.value, (Lambda, FunctionName)) or (node.type_name or "").startswith("fn(")
    return (node or "").startswith("fn(")


def builtin_function(name, token):
    """Return a function that only calls a built-in, so that the built-in can be used as a value."""
    names = [f"({index})" for index in range(value_arity(name))]
    call = at(token, Call(name, [at(token, Variable(item)) for item in names]))
    node = at(token, Lambda([(item, None) for item in names], None, [at(token, Return(call))], arrow=True))
    node.builtin, node.param_tokens = name, [token] * len(names)
    return node


class Resolver:
    def __init__(self, nodes, modules=()):
        self.modules = set(modules)
        self.functions = {node.name for node in nodes if isinstance(node, Function)}
        self.types = {node.name for node in nodes if isinstance(node, (Struct, Enum, TypeAlias))}
        self.enums = {node.name for node in nodes if isinstance(node, (Enum, TypeAlias))}
        self.globals = {}
        for node in (each for top in nodes for each in (top.targets if isinstance(top, Unpack) else [top])):
            if isinstance(node, Assign):
                binding = self.globals.setdefault(node.name, Binding(local=False))
                binding.function = binding.function or holds_function(node)
        self.kept = []
        self.declared = []  # The local variables that a let declares.
        self.called = set()  # The functions that something calls or keeps.

    def lookup(self, name, frame):
        """Return the variable with this name, which the anonymous functions between it and its use keep."""
        for scope in reversed(frame.scopes):
            if name in scope:
                return scope[name]
        if frame.parent is None:
            return self.globals.get(name)
        binding = self.lookup(name, frame.parent)
        if binding and binding.local and name not in frame.captures:
            frame.captures[name] = binding
            self.kept.append((frame.node, name, binding))
        return binding

    def run(self, nodes):
        main = Frame([self.globals])
        nodes[:] = [self.visit(node, main) for node in nodes]
        for node, name, binding in self.kept:
            if binding.changed:
                raise SourceError(f"a função guarda o valor de {name}, que muda em outro ponto; "
                                  f"copie o valor antes, como em const copia = {name}", node.token)
        for binding in self.declared:
            binding.node.unused = not binding.read
        for node in nodes:
            node.resolved = True
            if isinstance(node, Function):
                node.called = node.name in self.called

    def visit(self, node, frame):
        """Return the node that takes the place of this one."""
        if isinstance(node, list):
            node[:] = [self.visit(item, frame) for item in node]
        elif isinstance(node, tuple):
            return tuple(self.visit(item, frame) for item in node)
        if NODE_FIELDS[type(node)] is None:
            return node
        return getattr(self, f"visit_{type(node).__name__}", self.children)(node, frame)

    def children(self, node, frame):
        for name in NODE_FIELDS[type(node)]:
            setattr(node, name, self.visit(getattr(node, name), frame))
        return node

    def case(self, node, frame):
        frame.scopes.append({name: Binding() for name in node.names})
        node.guard = self.visit(node.guard, frame)
        self.visit(node.body, frame)
        frame.scopes.pop()

    def block(self, body, frame, *names):
        """Visit statements in a scope of their own, which may declare names first."""
        frame.scopes.append({name: Binding() for name in names if name})
        self.visit(body, frame)
        frame.scopes.pop()

    def visit_Variable(self, node, frame):
        name = node.name
        self.read(node, name, frame)
        if node.bound or name in self.modules or name in self.types:
            return node
        if name in self.functions:
            self.called.add(name)
            return at(node.token, FunctionName(name))
        return node if value_arity(name) is None else builtin_function(name, node.token)

    def locate(self, node, name, frame):
        """Write in a node whether its name is a variable and if that is one of the top level."""
        binding = self.lookup(name, frame)
        node.bound, node.top_level = binding is not None, binding is not None and not binding.local
        return binding

    def read(self, node, name, frame):
        binding = self.locate(node, name, frame)
        if binding:
            binding.read = True
        return binding

    def visit_Call(self, node, frame):
        self.called.add(node.name)
        self.visit(node.args, frame)
        head, *members = node.name.split(".")
        binding = None if members and head in self.modules else self.read(node, head, frame)
        if members and binding or len(members) > 1 and head in self.enums:  # As in Color.Red.name().
            return member_call(node)
        if binding:
            node.variable = head
            node.calls_value = binding.function
        elif node.name in TASK_STARTERS and node.args and isinstance(node.args[0], FunctionName):
            node.args[0] = at(node.args[0].token, Literal(node.args[0].name))
        return node

    def visit_Assign(self, node, frame):
        node.value = self.visit(node.value, frame)
        binding = None if node.declared else self.locate(node, node.name, frame)
        if binding:
            binding.changed = True
        elif frame.scopes[-1] is not self.globals:
            binding = frame.scopes[-1][node.name] = Binding(function=holds_function(node), node=node)
            if node.declared and node.name != "_" and not isinstance(node.value, Item):  # What is taken apart gives a name to every part.
                self.declared.append(binding)
        return node

    def visit_Update(self, node, frame):
        if not isinstance(node.target, Variable):
            return self.children(node, frame)
        node.value = self.visit(node.value, frame)
        binding = self.locate(node.target, node.target.name, frame)
        if binding:
            binding.changed = True
        return node

    def visit_If(self, node, frame):
        node.condition = self.visit(node.condition, frame)
        self.block(node.body, frame)
        self.block(node.otherwise, frame)
        return node

    def visit_While(self, node, frame):
        node.condition = self.visit(node.condition, frame)
        self.block(node.body, frame)
        return node

    def visit_For(self, node, frame):
        node.iterable = self.visit(node.iterable, frame)
        self.block(node.body, frame, node.name, node.value_name)
        return node

    def visit_Match(self, node, frame):
        node.value = self.visit(node.value, frame)
        for case in node.cases:
            self.case(case, frame)
        return node

    def visit_Try(self, node, frame):
        self.block(node.body, frame)
        self.block(node.handler, frame, node.name)
        self.block(node.final, frame)
        return node

    def visit_Function(self, node, frame):
        self.visit(node.defaults, frame)
        self.refuse_parameters(node.defaults, {name for name, _ in node.params})
        self.body(node, Frame())
        return node

    def refuse_parameters(self, defaults, names):
        """Refuse a default with a name that could be a parameter or a constant."""
        pending = [defaults]
        while pending:
            node = pending.pop()
            pending.extend(children(node))
            if isinstance(node, Variable) and node.name in names and getattr(node, "top_level", False):
                raise SourceError(f"valor padrão não pode usar parâmetros: {node.name}", node.token)

    def visit_Lambda(self, node, frame):
        inner = Frame(node=node, parent=frame)
        if len({name for name, _ in node.params}) != len(node.params):
            raise SourceError("parâmetro duplicado", node.token)
        self.body(node, inner)
        node.captures = list(inner.captures)
        return node

    def body(self, node, frame):
        frame.scopes[0].update({name: Binding(function=holds_function(kind)) for name, kind in node.params})
        self.visit(node.body, frame)


def resolve(nodes, modules=()):
    """Mark the calls and names of a file that refer to variables. A second run changes nothing."""
    if not all(getattr(node, "resolved", False) for node in nodes):
        Resolver(nodes, modules).run(nodes)
