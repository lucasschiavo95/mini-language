"""Compile the syntax tree to stack bytecode."""
from collections import namedtuple
from dataclasses import dataclass, field
from functools import cached_property

from mini_runtime.frontend.ast_nodes import (
    DECLARATIONS, Break, Enum, Extern, For, Function, Index, Member, NodeVisitor, Return, SetField, SetIndex, Struct, Variable,
)
from mini_runtime.frontend.closures import resolve
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.defaults import fill_defaults
from mini_runtime.frontend.enums import collect, constant_variant
from mini_runtime.frontend.lexer import tokenize
from mini_runtime.frontend.lowering import at, branches, joined, method_call, store, structure_problem, subject, update
from mini_runtime.frontend.matching import Cases
from mini_runtime.frontend.methods import chosen_at_run_time, default_function, method_names, needs_defaults
from mini_runtime.frontend.parser import Parser
from mini_runtime.frontend.source import MAX_SOURCE_BYTES, validate_tree
from mini_runtime.runtime.operations import OPERATIONS
from mini_runtime.semantics.builtin_catalog import JSON_VALUE
from mini_runtime.semantics.typesystem import PRIMITIVES, RESERVED_BUILTINS


class Code(list):
    typed = False  # Whether the whole program passed the type checker, so that the VM does not repeat its checks.

    def __init__(self):
        super().__init__()
        self.locations = []


@dataclass
class Loop:
    """Jumps of an open loop that wait for its end."""
    depth: int
    start: int
    iterates: bool  # A for keeps an iterator that whoever leaves it has to end.
    breaks: list = field(default_factory=list)


BasicTypes = namedtuple("BasicTypes", "types kinds result")


@dataclass
class FunctionCode:
    params: list
    result_type: str | None
    code: list
    type_params: list = field(default_factory=list)

    @cached_property
    def basic(self):
        """Return the types of a function that only has basic ones, which a call compares at once, or None."""
        types, results = dict(self.params), {**PRIMITIVES, None: type(None)}
        if self.type_params or not PRIMITIVES.keys() >= {*types.values()} or self.result_type not in results:
            return None
        return BasicTypes(types, [PRIMITIVES[kind] for kind in types.values()], results[self.result_type])


class Compiler(NodeVisitor):
    def __init__(self, in_function=False, protected=False, enums=None, methods=(), structs=None):
        self.code = Code()
        self.token = None
        self.in_function = in_function
        self.scope_depth = 0
        self.loops = []
        self.protected = protected
        self.escapes = 0  # How many loops around this part of a try an exit reaches.
        self.enums = enums or {}
        self.methods = methods
        self.structs = structs or {}  # The fields of each structure.

    def child(self, in_function=True, protected=False):
        """Return a compiler for the code of a function or of a part of a try."""
        return Compiler(in_function, protected, self.enums, self.methods, self.structs)

    def emit(self, *instruction):
        self.code.append(instruction)
        self.code.locations.append(self.token)
        return len(self.code) - 1

    def patch(self, *indices):
        """Point earlier jumps to the next instruction."""
        for index in indices:
            op, _, *rest = self.code[index]
            self.code[index] = (op, len(self.code), *rest)

    def expression(self, node):
        previous = self.token
        self.token = node.token
        try:
            self.visit_node("expression_", node)
        finally:
            self.token = previous

    def expression_Literal(self, node):
        self.emit("PUSH", node.value)

    def expression_Variable(self, node):
        self.emit("LOAD", node.name)

    def expression_Unary(self, node):
        self.expression(node.operand)
        if node.op == "~":
            self.emit("PUSH", -1)
            self.emit("BXOR")
            return
        if node.op != "?":
            self.emit("NOT" if node.op == "not" else "NEG")
            return
        if not self.in_function:
            raise SourceError("? fora de função", node.token)
        self.emit("PROPAGATE")

    def expression_Binary(self, node):
        self.expression(node.left)
        if node.op in ("and", "or"):
            self.short_circuit(node)
            return
        self.expression(node.right)
        self.emit(OPERATIONS[node.op])

    def short_circuit(self, node):
        branch = self.emit("JUMP_IF_FALSE", None)
        if node.op == "and":
            self.boolean_operand(node.right)
            end = self.emit("JUMP", None)
            self.patch(branch)
            self.emit("PUSH", False)
        else:
            self.emit("PUSH", True)
            end = self.emit("JUMP", None)
            self.patch(branch)
            self.boolean_operand(node.right)
        self.patch(end)

    def boolean_operand(self, node):
        self.expression(node)
        self.emit("CHECK_BOOL")

    def expression_Interpolation(self, node):
        self.expression(joined(node))

    def expression_DictLiteral(self, node):
        for key, value in node.items:
            self.expression(key)
            self.expression(value)
        self.emit("DICT", len(node.items))
        self.finish_literal(node)

    def expression_ListLiteral(self, node):
        for item in node.items:
            self.expression(item)
        self.emit("LIST", len(node.items))
        self.finish_literal(node)

    def finish_literal(self, node):
        """Turn the list or dictionary of a literal into json where the checker found that the program expects it."""
        if getattr(node, "full_type", None) == "json":
            self.emit("CALL", JSON_VALUE, 1)

    def expression_CollectionLoop(self, node):
        # The collection stays on the stack, under what each turn puts there.
        self.emit(node.base.upper(), 0)
        self.visit_node("statement_", node.loop)
        self.finish_literal(node)

    def statement_Collect(self, node):
        if node.key is not None:
            self.expression(node.key)
        self.expression(node.value)
        self.emit("APPEND" if node.key is None else "PUT")

    def expression_IsVariant(self, node):
        self.expression(node.value)
        self.emit("IS_VARIANT", node.variant)

    def expression_VariantField(self, node):
        self.expression(node.value)
        self.emit("VARIANT_FIELD", node.variant, node.position)

    def expression_Member(self, node):
        constructor = constant_variant(node, self.enums)
        if constructor:
            self.emit("CALL", constructor, 0)
            return
        self.expression(node.value)
        self.emit("FIELD", node.name)

    def expression_Index(self, node):
        self.expression(node.value)
        self.expression(node.index)
        self.emit("INDEX")

    def expression_Slice(self, node):
        self.expression(node.value)
        self.expression(node.start)
        self.expression(node.end)
        self.emit("SLICE")

    def expression_Call(self, node):
        for arg in node.args:
            self.expression(arg)
        if hasattr(node, "variable") and not node.labels:
            self.emit("CALL_VARIABLE", node.variable, node.name, len(node.args))
        elif node.labels:
            self.emit("CALL_NAMED", node.name, len(node.args), node.labels)
        else:
            self.emit("CALL", node.name, len(node.args))

    def expression_CallValue(self, node):
        if node.function:
            self.expression(method_call(node))
            return
        dynamic = chosen_at_run_time(node, self.methods)
        if node.labels and not dynamic:
            raise SourceError("argumentos nomeados exigem função ou estrutura declarada", node.token)
        if dynamic:
            self.expression(node.callee.value)
            self.emit("METHOD", node.callee.name)
        else:
            self.expression(node.callee)
        for arg in node.args:
            self.expression(arg)
        if dynamic:
            self.emit("CALL_METHOD", len(node.args), node.labels)
        else:
            self.emit("CALL_VALUE", len(node.args))

    def expression_FunctionName(self, node):
        self.emit("FUNCTION", node.name)

    def expression_Lambda(self, node):
        """Emit a function whose first parameters receive the values that it keeps."""
        for name in node.captures:
            self.emit("LOAD", name)
        child = self.child()
        child.statements(node.body)
        params = [*((name, None) for name in node.captures), *node.params]
        self.emit("LAMBDA", FunctionCode(params, node.result_type or None, child.code), len(node.captures))

    def statements(self, nodes):
        for node in nodes:
            self.token = node.token
            self.visit_node("statement_", node)

    def block(self, nodes):
        self.emit("ENTER")
        self.scope_depth += 1
        self.statements(nodes)
        self.scope_depth -= 1
        self.emit("LEAVE")

    def statement_Assign(self, node):
        self.expression(node.value)
        declares = node.declared or getattr(node, "undeclared", False)
        op = "CONST" if node.constant else "DECLARE" if declares else "STORE"
        self.emit(op, node.name, node.type_name)

    def statement_Unpack(self, node):
        """Leave the elements on the stack, with the first on top, for the target of each one."""
        self.expression(node.value)
        if node.structure and (problem := structure_problem(node, self.structs)):
            raise SourceError(problem, node.token)
        self.emit("UNPACK", len(node.targets), *([node.structure] if node.structure else []))
        for target in node.targets:
            if isinstance(target, (SetIndex, SetField)):
                self.token = target.token
                self.block(store(target))
            else:
                self.statements([target])

    def expression_Item(self, node):
        """The element is already on the stack."""

    def statement_SetIndex(self, node):
        self.expression(node.target.value)
        self.expression(node.target.index)
        self.expression(node.value)
        root = node.target.value
        while isinstance(root, (Index, Member)):
            root = root.value
        self.emit("SET_INDEX", root.name if isinstance(root, Variable) else None)

    def statement_SetField(self, node):
        self.expression(node.target.value)
        self.expression(node.value)
        self.emit("SET_FIELD", node.target.name)

    def statement_Update(self, node):
        nodes = update(node)
        if len(nodes) == 1:
            self.statements(nodes)
        else:
            self.block(nodes)

    def statement_ExpressionStatement(self, node):
        self.expression(node.value)
        self.emit("POP")

    def statement_Print(self, node):
        self.expression(node.value)
        self.emit("PRINT")

    def statement_If(self, node):
        self.expression(node.condition)
        branch = self.emit("JUMP_IF_FALSE", None)
        self.block(node.body)
        end = self.emit("JUMP", None)
        self.patch(branch)
        self.block(node.otherwise)
        self.patch(end)

    def expression_If(self, node):
        """Run the statement, whose blocks leave their value on the stack."""
        # No exit leaves the value, so the loops around it do not matter to what is inside.
        loops, self.loops = self.loops, []
        self.visit_node("statement_", node)
        self.loops = loops

    expression_Match = expression_If

    def statement_BlockValue(self, node):
        self.expression(node.value)

    def statement_Match(self, node):
        if not getattr(node, "checked", False):
            Cases(self.enums, self.structs).check(node)
        self.emit("ENTER")
        self.scope_depth += 1
        self.statement_Assign(subject(node))
        ends = []
        for condition, names, guard, body in branches(node):
            other = self.jump_unless(condition)
            self.emit("ENTER")
            self.scope_depth += 1
            self.statements(names)
            refused = self.jump_unless(guard)
            self.statements(body)
            self.scope_depth -= 1
            self.emit("LEAVE")
            if other is not None or refused is not None:
                ends.append(self.emit("JUMP", None))
            if refused is not None:
                self.patch(refused)
                self.emit("LEAVE")
            if other is not None:
                self.patch(other)
        self.patch(*ends)
        self.scope_depth -= 1
        self.emit("LEAVE")

    def jump_unless(self, condition):
        """Emit a jump for when the condition is false and return its position, or None without a condition."""
        if condition is None:
            return None
        self.expression(condition)
        return self.emit("JUMP_IF_FALSE", None)

    def statement_Try(self, node):
        parts, reached = [], 0
        for body in (node.body, node.handler, node.final):
            child = self.child(self.in_function, protected=True)
            child.statements(body)
            parts.append(child.code)
            self.escapes = max(self.escapes, child.escapes - len(self.loops))
            reached = max(reached, child.escapes)
        self.emit("TRY", parts[0], node.name, parts[1], parts[2])
        if self.loops:
            loop = self.loops[-1]
            loop.breaks.append(self.emit("LOOP_DISPATCH", None, loop.start, self.scope_depth - loop.depth))
            self.dispatch_outer(min(reached, len(self.loops)))

    def dispatch_outer(self, count):
        """Emit where an exit from a try goes when it leaves more than the nearest loop."""
        exits = [self.emit("LOOP_DISPATCH", None, None, 0) for _ in range(1, count)]
        if not exits:
            return
        end = self.emit("JUMP", None)
        for levels, index in enumerate(exits, 1):
            after_break = len(self.code)
            self.leave(levels, True)
            self.code[index] = "LOOP_DISPATCH", after_break, len(self.code), 0
            self.leave(levels, False)
        self.patch(end)

    def statement_While(self, node):
        start = len(self.code)
        self.expression(node.condition)
        self.loop(node, start, self.emit("JUMP_IF_FALSE", None))

    def statement_For(self, node):
        self.expression(node.iterable)
        self.emit("ITER_PAIRS" if node.value_name else "ITER_INIT")
        self.loop(node, len(self.code), self.emit("ITER_NEXT", None))
        self.emit("ITER_END")

    def loop(self, node, start, end):
        loop = Loop(self.scope_depth, start, isinstance(node, For))
        self.loops.append(loop)
        self.emit("ENTER")
        self.scope_depth += 1
        if isinstance(node, For):
            self.emit("DECLARE", node.name, None)
            if node.value_name:
                self.emit("ITER_VALUE")
                self.emit("DECLARE", node.value_name, None)
        self.statements(node.body)
        self.scope_depth -= 1
        self.emit("LEAVE")
        self.loops.pop()
        self.emit("JUMP", start)
        self.patch(end, *loop.breaks)

    def statement_Break(self, node):
        leaving = isinstance(node, Break)
        outside = node.levels - len(self.loops)
        if outside < 0:
            self.leave(node.levels, leaving)
        elif self.protected:
            self.escapes = max(self.escapes, outside + 1)
            self.emit("ESCAPE", "break" if leaving else "continue", *([outside] if outside else []))
        else:
            raise SourceError("comando fora de laço", node.token)

    statement_Continue = statement_Break

    def leave(self, levels, leaving):
        """Emit the jump to the end or to the next turn of a loop, from inside this many others."""
        inner = self.loops[len(self.loops) - levels:]
        loop = self.loops[-1 - levels]
        self.emit("UNWIND", self.scope_depth - loop.depth)
        for other in inner:
            if other.iterates:
                self.emit("ITER_END")
        jump = self.emit("JUMP", None if leaving else loop.start)
        if leaving:
            loop.breaks.append(jump)

    def statement_Return(self, node):
        if not self.in_function:
            raise SourceError("return fora de função", node.token)
        if node.value is None:
            self.emit("RETURN_NOTHING")
            return
        self.expression(node.value)
        self.emit("RETURN")

    def program(self, nodes):
        names = set(RESERVED_BUILTINS)
        self.enums = collect(nodes)
        resolve(nodes)
        fill_defaults(nodes)
        self.structs = {node.name: dict(node.fields) for node in nodes if isinstance(node, Struct)}
        self.methods, self.gives_defaults = method_names(nodes), needs_defaults(nodes)
        # Types come first, then functions, and only then what the program runs.
        for kinds, declare in (((Struct, Enum), self.declare_type), ((Function, Extern), self.declare_function)):
            for node in nodes:
                if isinstance(node, kinds):
                    self.token = node.token
                    declare(node, names)
                    names.add(node.name)
        self.statements([node for node in nodes if not isinstance(node, DECLARATIONS)])
        return self.code

    def declare_type(self, node, names):
        type_params = [node.type_params] if node.type_params else []
        if isinstance(node, Enum):
            if node.name in names:
                raise ValueError(f"Enum duplicado ou reservado: {node.name}")
            self.emit("ENUM", node.name, node.variants, *type_params)
            return
        if node.name in names or repeated(node.fields):
            raise ValueError(f"Estrutura ou campo duplicado: {node.name}")
        self.emit("STRUCT", node.name, node.fields, *type_params)

    def declare_function(self, node, names):
        if node.name in names:
            raise ValueError(f"Função duplicada ou reservada: {node.name}")
        if repeated(node.params):
            raise ValueError(f"Parâmetro duplicado em {node.name}")
        if isinstance(node, Extern):
            self.emit("EXTERN", node.name, node.params, node.result_type, node.library, node.symbol)
            return
        self.define(node.name, node.params, node.result_type, node.body, node.type_params)
        if node.method and self.gives_defaults:
            kinds = dict(node.params)
            for name, value in node.defaults:
                self.define(default_function(node.name, name), [], kinds[name], [at(value.token, Return(value))], node.type_params)

    def define(self, name, params, result_type, body, type_params):
        child = self.child()
        child.statements(body)
        self.emit("DEF", name, FunctionCode(params, result_type, child.code, type_params))


def repeated(pairs):
    """Tell whether two parameters or fields have the same name."""
    return len({name for name, _ in pairs}) != len(pairs)


def parse_source(source, source_name=None, type_names=None):
    """Return the nodes of a program and add the tokens of the types that it mentions to a list, if given."""
    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise ValueError("Código fonte excede o limite de 2 MB")
    try:
        parser = Parser(tokenize(source, source_name))
        nodes = parser.parse()
        validate_tree(nodes)
        if type_names is not None:
            type_names.extend(parser.type_names)
        return nodes
    except RecursionError:
        raise ValueError("Código fonte excede a profundidade máxima") from None
