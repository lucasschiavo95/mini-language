from dataclasses import dataclass, field
from mini_runtime.frontend.lexer import tokenize
from mini_runtime.frontend.parser import (
    Literal, Variable, Unary, Binary, Call, ListLiteral, DictLiteral, Index, Member, Struct, Assign, SetIndex, Print,
    If, While, For, Break, Continue, Function, Extern, Return, ExpressionStatement, Parser, Try,
)
from mini_runtime.semantics.typesystem import BUILTINS
from mini_runtime.frontend.diagnostics import SourceError


OPERATIONS = {
    "+": "ADD", "-": "SUB", "*": "MUL", "/": "DIV",
    "==": "EQ", "!=": "NE", "<": "LT", "<=": "LE", ">": "GT", ">=": "GE",
}


class Code(list):
    def __init__(self):
        super().__init__()
        self.locations = []


@dataclass
class FunctionCode:
    params: list
    result_type: str | None
    code: list
    type_params: list = field(default_factory=list)


class Compiler:
    def __init__(self, in_function=False, protected=False):
        self.code = Code()
        self.token = None
        self.in_function = in_function
        self.scope_depth = 0
        self.loops = []
        self.protected = protected

    def emit(self, *instruction):
        self.code.append(instruction)
        self.code.locations.append(self.token)
        return len(self.code) - 1

    def patch(self, index, target):
        op, _, *rest = self.code[index]
        self.code[index] = (op, target, *rest)

    def expression(self, node):
        previous = self.token
        self.token = node.token
        try:
            self._expression(node)
        finally:
            self.token = previous

    def _expression(self, node):
        if isinstance(node, Literal):
            self.emit("PUSH", node.value)
        elif isinstance(node, Variable):
            self.emit("LOAD", node.name)
        elif isinstance(node, Unary):
            self.expression(node.operand)
            if node.op == "?":
                if not self.in_function:
                    raise SourceError("? fora de função", node.token)
                self.emit("PROPAGATE")
            else:
                self.emit("NOT" if node.op == "not" else "NEG")
        elif isinstance(node, Binary) and node.op in ("and", "or"):
            self.expression(node.left)
            branch = self.emit("JUMP_IF_FALSE", None)
            if node.op == "and":
                self.expression(node.right)
                self.emit("CHECK_BOOL")
                end = self.emit("JUMP", None)
                self.patch(branch, len(self.code))
                self.emit("PUSH", False)
            else:
                self.emit("PUSH", True)
                end = self.emit("JUMP", None)
                self.patch(branch, len(self.code))
                self.expression(node.right)
                self.emit("CHECK_BOOL")
            self.patch(end, len(self.code))
        elif isinstance(node, Binary):
            self.expression(node.left)
            self.expression(node.right)
            self.emit(OPERATIONS[node.op])
        elif isinstance(node, DictLiteral):
            for key, value in node.items:
                self.expression(key)
                self.expression(value)
            self.emit("DICT", len(node.items))
        elif isinstance(node, ListLiteral):
            for item in node.items:
                self.expression(item)
            self.emit("LIST", len(node.items))
        elif isinstance(node, Member):
            self.expression(node.value)
            self.emit("FIELD", node.name)
        elif isinstance(node, Index):
            self.expression(node.value)
            self.expression(node.index)
            self.emit("INDEX")
        elif isinstance(node, Call):
            for arg in node.args:
                self.expression(arg)
            if node.labels:
                self.emit("CALL_NAMED", node.name, len(node.args), node.labels)
            else:
                self.emit("CALL", node.name, len(node.args))
        else:
            raise TypeError("Expressão desconhecida")

    def block(self, nodes):
        self.emit("ENTER")
        self.scope_depth += 1
        self.statements(nodes)
        self.scope_depth -= 1
        self.emit("LEAVE")

    def statements(self, nodes):
        for node in nodes:
            self.token = node.token
            if isinstance(node, Assign):
                self.expression(node.value)
                op = "CONST" if node.constant else "DECLARE" if node.declared else "STORE"
                self.emit(op, node.name, node.type_name)
            elif isinstance(node, SetIndex):
                self.expression(node.target.value)
                self.expression(node.target.index)
                self.expression(node.value)
                root = node.target.value
                while isinstance(root, (Index, Member)):
                    root = root.value
                self.emit("SET_INDEX", root.name if isinstance(root, Variable) else None)
            elif isinstance(node, ExpressionStatement):
                self.expression(node.value)
                self.emit("POP")
            elif isinstance(node, Print):
                self.expression(node.value)
                self.emit("PRINT")
            elif isinstance(node, If):
                self.expression(node.condition)
                branch = self.emit("JUMP_IF_FALSE", None)
                self.block(node.body)
                end = self.emit("JUMP", None)
                self.patch(branch, len(self.code))
                self.block(node.otherwise)
                self.patch(end, len(self.code))
            elif isinstance(node, Try):
                parts = []
                for body in (node.body, node.handler, node.final):
                    child = Compiler(self.in_function, protected=True)
                    child.statements(body)
                    parts.append(child.code)
                self.emit("TRY", parts[0], node.name, parts[1], parts[2])
                if self.loops:
                    loop = self.loops[-1]
                    dispatch = self.emit("LOOP_DISPATCH", None, loop["start"], self.scope_depth - loop["depth"])
                    loop["breaks"].append(dispatch)
            elif isinstance(node, (While, For)):
                if isinstance(node, For):
                    self.expression(node.iterable)
                    self.emit("ITER_INIT")
                start = len(self.code)
                if isinstance(node, For):
                    end = self.emit("ITER_NEXT", None)
                else:
                    self.expression(node.condition)
                    end = self.emit("JUMP_IF_FALSE", None)
                loop = {"depth": self.scope_depth, "start": start, "breaks": []}
                self.loops.append(loop)
                if isinstance(node, For):
                    self.emit("ENTER")
                    self.scope_depth += 1
                    self.emit("DECLARE", node.name, None)
                    self.statements(node.body)
                    self.scope_depth -= 1
                    self.emit("LEAVE")
                else:
                    self.block(node.body)
                self.loops.pop()
                self.emit("JUMP", start)
                target = len(self.code)
                self.patch(end, target)
                for jump in loop["breaks"]:
                    self.patch(jump, target)
                if isinstance(node, For):
                    self.emit("ITER_END")
            elif isinstance(node, (Break, Continue)):
                if not self.loops:
                    if self.protected:
                        self.emit("ESCAPE", "break" if isinstance(node, Break) else "continue")
                        continue
                    token = node.token
                    raise SourceError("comando fora de laço", token)
                loop = self.loops[-1]
                self.emit("UNWIND", self.scope_depth - loop["depth"])
                if isinstance(node, Break):
                    loop["breaks"].append(self.emit("JUMP", None))
                else:
                    self.emit("JUMP", loop["start"])
            elif isinstance(node, Return):
                if not self.in_function:
                    token = node.token
                    raise SourceError("return fora de função", token)
                self.expression(node.value)
                self.emit("RETURN")
            elif isinstance(node, Function):
                raise ValueError("Funções só podem ser declaradas no nível principal")
            else:
                raise TypeError("Comando desconhecido")

    def program(self, nodes):
        names = set(BUILTINS)
        for node in nodes:
            if isinstance(node, Struct):
                self.token = node.token
                if node.name in names or len({name for name, _ in node.fields}) != len(node.fields):
                    raise ValueError(f"Estrutura ou campo duplicado: {node.name}")
                names.add(node.name)
                self.emit("STRUCT", node.name, node.fields)
        for node in nodes:
            if isinstance(node, (Function, Extern)):
                self.token = node.token
                if node.name in names:
                    raise ValueError(f"Função duplicada ou reservada: {node.name}")
                names.add(node.name)
                params = [name for name, _ in node.params]
                if len(set(params)) != len(params):
                    raise ValueError(f"Parâmetro duplicado em {node.name}")
                if isinstance(node, Extern):
                    self.emit("EXTERN", node.name, node.params, node.result_type, node.library, node.symbol)
                    continue
                child = Compiler(in_function=True)
                child.statements(node.body)
                self.emit("DEF", node.name, FunctionCode(node.params, node.result_type, child.code, node.type_params))
        self.statements([node for node in nodes if not isinstance(node, (Function, Extern, Struct))])
        return self.code


def parse_source(source, source_name=None):
    from mini_runtime.frontend.source import MAX_SOURCE_BYTES, validate_tree
    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise ValueError("Código fonte excede o limite de 2 MB")
    try:
        nodes = Parser(tokenize(source, source_name)).parse()
        validate_tree(nodes)
        return nodes
    except RecursionError:
        raise ValueError("Código fonte excede a profundidade máxima") from None


def compile_source(source):
    return Compiler().program(parse_source(source))











