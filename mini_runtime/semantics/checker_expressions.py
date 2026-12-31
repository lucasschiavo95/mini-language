"""Static checks for expressions."""
from mini_runtime.frontend.ast_nodes import Formatted, Literal, Unary, Variable
from mini_runtime.frontend.diagnostics import SourceError, suggestion
from mini_runtime.frontend.enums import constant_variant
from mini_runtime.frontend.hints import FUNCTIONS, VALUES, advice
from mini_runtime.frontend.lowering import ITEM
from mini_runtime.runtime.conversions import format_problem
from mini_runtime.runtime.numeric import check_number
from mini_runtime.semantics.checker_types import key_problem
from mini_runtime.semantics.typesystem import (
    BUILTINS, PRIMITIVES, collection, compatible, generic, is_key, is_list, is_ordered, is_tuple, list_type, split_type, unwrapping,
    value_type,
)

NUMBERS = ("int", "float")
ORDER = ("<", "<=", ">", ">=")

# The operators of bits and what to use in their place with other types.
BIT_HINTS = {
    "&": {"bool": "and", "set": "intersection(a, b)"}, "|": {"bool": "or", "set": "union(a, b)"},
    "^": {"bool": "!=", "float": "pow(base, expoente) para potências"}, "<<": {"list": "append(lista, valor)"}, ">>": {},
}


def float_advice(node, place=""):
    """Tell how to turn an int into a float. A number written in the program only needs its decimal part."""
    sign, number = ("-", node.operand) if isinstance(node, Unary) and node.token.value == "-" else ("", node)
    # The value of a constant stands at the name of the constant.
    if isinstance(number, Literal) and number.token.kind == "NUMBER":
        return f"escreva {sign}{number.value}.0"
    return f"use as_float(...){place}"


class ExpressionChecks:
    def expression(self, node, scope):
        """Return the type of an expression or report why it is invalid."""
        return getattr(node, "full_type", None) or self.visit_node("type_of_", node, scope)

    def type_of_Literal(self, node, scope):
        try:
            check_number(node.value)
        except ValueError as error:
            self.error(node, str(error))
        return value_type(node.value)

    def type_of_Variable(self, node, scope):
        found = scope.lookup(node.name)
        if found is None:
            self.error(node, f"variável não declarada: {node.name}{self.undeclared_hint(node, scope)}")
        return found

    def undeclared_hint(self, node, scope):
        name = node.name
        if name in BUILTINS or name in self.functions:
            return f"; para chamar a função, escreva {name}(...)"
        if name in self.enums:
            return f"; {name} é um enum, escreva {name}.{next(iter(self.enums[name]))}"
        if name in self.structs:
            return f"; {name} é uma estrutura, escreva {name}({', '.join(self.structs[name])})"
        enum = next((enum for enum, variants in self.enums.items() if name in variants), None)
        if enum:
            return f"; escreva {enum}.{name}"
        return advice(VALUES, name) or self.suggestion(node, name, scope.visible().union(self.functions))

    def type_of_ListLiteral(self, node, scope):
        return list_type(self.common(node, [self.expression(item, scope) for item in node.items], "lista exige"))

    def type_of_CollectionLoop(self, node, scope, expected=()):
        outer = self.collected, self.collect_errors
        self.collected, self.collect_errors = expected, False  # The statement around the expression reports its first error.
        try:
            self.visit_node("check_", node.loop, scope, None)
            return generic(node.base, *self.collected)
        finally:
            self.collected, self.collect_errors = outer

    def type_of_DictLiteral(self, node, scope):
        keys = [self.expression(key, scope) for key, _ in node.items]
        values = [self.expression(value, scope) for _, value in node.items]
        key = self.common(node, keys, "as chaves exigem")
        if not is_key(key, "?", *self.type_vars):
            self.error(node, key_problem("dict", key))
        return generic("dict", key, self.common(node, values, "os valores exigem"))

    def type_of_IsVariant(self, node, scope):
        return "bool"

    def type_of_VariantField(self, node, scope):
        fields = self.variants_of(self.expression(node.value, scope))[node.variant]
        return list(fields.values())[node.position]

    def type_of_Member(self, node, scope):
        name = constant_variant(node, self.enums)
        if name:
            kind, fields = self.constructor(node, name)
            self.used(kind, (node.name,), node.name_token)
            if fields:
                self.error(node, f"{node.name} tem campos; escreva {name}({', '.join(fields)})")
            return self.with_arguments(kind, {})
        value = self.expression(node.value, scope)
        owner = self.declared_type(value)
        if owner and f"{owner}.{node.name}" in self.functions:
            self.error(node, f"{node.name} é um método de {owner}; para chamá-lo, escreva {node.name}(...)")
        if owner in self.enums:
            self.error(node, f"{owner} é um enum; use match para ler os campos de cada variante")
        return self.field_type(node, value)

    def field_type(self, node, value):
        """Return the type of a field, given that of the structure that has it."""
        fields = self.fields_of(value)
        if fields is None or node.name not in fields:
            hint = suggestion(node.name, fields or ()) or unwrapping(value) or advice(FUNCTIONS, node.name)
            if split_type(value)[0] == "dict":
                hint = f'; use dicionario["{node.name}"]'
            self.error(node, f"campo {node.name} não existe em {value}{hint}")
        if node.name_token:
            self.used(self.declared_type(value), (node.name,), node.name_token)
        return fields[node.name]

    def type_of_Index(self, node, scope):
        name = getattr(node.value, "name", None)
        if name in self.type_params and isinstance(node.value, Variable) and scope.lookup(name) is None:
            self.error(node, f"os tipos de {name} vêm dos valores ou da variável, como em let nome: {name}[...] = {name}(...)")
        value = self.expression(node.value, scope)
        if is_tuple(value):
            return self.tuple_item(node, value)
        index = self.expression(node.index, scope)
        base, args = collection(value)
        self.require(node.index, index, args[0] if base == "dict" else "int")
        if value == "string":
            return "string"
        if base not in ("list", "dict"):
            self.error(node, f"índice exige string, lista ou dicionário, recebido {value}{unwrapping(value)}")
        return args[-1]

    def type_of_If(self, node, scope):
        return self.branches_type(node, scope)

    type_of_Match = type_of_If

    def type_of_Item(self, node, scope):
        return scope.lookup(ITEM)

    def tuple_item(self, node, kind):
        """Return the type of a value of a tuple, whose position must be known before the program runs."""
        args = split_type(kind)[1]
        position = node.index.value if isinstance(node.index, Literal) else None
        if type(position) is not int or not 0 <= position < len(args):
            self.error(node.index, f"a posição em {kind} é um número escrito no código, de 0 a {len(args) - 1}")
        return args[position]

    def type_of_Slice(self, node, scope):
        value = self.expression(node.value, scope)
        if value != "string" and not is_list(value):
            self.error(node, f"fatia exige lista ou string, recebido {value}")
        for position in (node.start, node.end):
            self.require(position, self.expression(position, scope), "int")
        return value

    def type_of_Unary(self, node, scope):
        value = self.expression(node.operand, scope)
        if node.op == "?":
            if self.in_test:
                self.error(node, "um teste não aceita ?; use unwrap(valor), que falha se não houver o que extrair")
            base, args = split_type(value)
            enclosing, result = split_type(self.return_type) if self.return_type else ("", ())
            if base == "Option":
                if enclosing != "Option":
                    self.error(node, "? de uma Option exige função que retorne Option")
                return args[0]
            if base != "Result" or enclosing != "Result" or not compatible(args[1], result[1]):
                self.error(node, "? exige Result ou Option, e função que retorne o mesmo, com o mesmo tipo de erro")
            return args[0]
        if node.op == "not":
            self.require(node, value, "bool")
        elif node.op == "~":
            if value != "int":
                self.error(node, f"~ exige int, recebido {value}" + ("; use not" if value == "bool" else ""))
        elif value not in NUMBERS:
            self.error(node, "negação aritmética exige número")
        return value

    def type_of_Binary(self, node, scope):
        left = self.expression(node.left, scope)
        right = self.expression(node.right, scope)
        if node.op in ("and", "or"):
            self.require(node.left, left, "bool")
            self.require(node.right, right, "bool")
        elif node.op == "in":
            self.membership(node, left, right)
        elif node.op in ("==", "!="):
            self.equality(node, left, right)
        elif node.op in BIT_HINTS:
            return self.bits(node, left, right)
        elif node.op in ORDER:
            self.arithmetic(node, left, right)
        else:
            return self.arithmetic(node, left, right)
        return "bool"

    def bits(self, node, left, right):
        wrong = left if left != "int" else right
        if wrong != "int":
            hint = BIT_HINTS[node.op].get(split_type(wrong)[0], "")
            self.error(node, f"{node.op} exige int, recebido {wrong}{hint and f'; use {hint}' or unwrapping(wrong)}")
        return "int"

    def numbers(self, node, left, right):
        """Tell whether both sides are numbers, which must have the same type."""
        numeric = left in NUMBERS and right in NUMBERS
        if numeric and left != right:
            hint = float_advice(node.left if left == "int" else node.right, " no valor int")
            self.error(node, f"números de tipos diferentes exigem conversão explícita; {hint}")
        return numeric

    def equality(self, node, left, right):
        if not self.numbers(node, left, right) and not (compatible(left, right) or compatible(right, left)):
            self.error(node, f"não é possível comparar {left} e {right}")
        self.refuse_functions(node, left)

    def arithmetic(self, node, left, right):
        """Check an operator of numbers, some of which also accept texts or lists, and return the type of the result."""
        if left == right == "string" and node.op in ("+", *ORDER) or left == right and node.op in ORDER and is_tuple(left) and is_ordered(left):
            return left
        if node.op == "+" and is_list(left) and is_list(right):
            return self.common(node, (left, right), "+ exige")
        if not self.numbers(node, left, right):
            self.error(node, f"{node.op} não aceita {left} e {right}{self.operand_hint(node.op, left, right)}")
        if node.op == "//" and left != "int":
            self.error(node, "// exige int; use floor(a / b) para float")
        return "float" if node.op == "/" else left

    def operand_hint(self, op, left, right):
        if op == "+" and "string" in (left, right) and left in PRIMITIVES and right in PRIMITIVES:
            return '; use $"{valor}" para formar o texto'
        if op == "+" and is_list(left) and compatible(right, split_type(left)[1][0]):
            return "; use [valor] para juntar um elemento"
        if op in ORDER and left == right and is_tuple(left):
            return "; só têm ordem as tuplas de int, float, string e outras tuplas com eles"
        return unwrapping(left) or unwrapping(right)

    def membership(self, node, item, container):
        base, args = collection(container)
        if container != "string" and base not in ("list", "dict", "set"):
            self.error(node, f"in exige string, lista, dicionário ou conjunto, recebido {container}")
        expected = "string" if container == "string" else args[0]
        if not (compatible(item, expected) or compatible(expected, item)):
            self.error(node, f"{container} não contém {item}")
        self.refuse_functions(node, item)

    def type_of_Interpolation(self, node, scope):
        for part in node.parts:
            formatted = isinstance(part, Formatted)
            kind = self.expression(part.value if formatted else part, scope)
            if kind not in PRIMITIVES:
                self.error(part, f"texto aceita int, float, bool e string entre chaves, recebido {kind}")
            problem = format_problem(kind, part.align, part.places, part.marks) if formatted else None
            if problem:
                raise SourceError(self.written(part, problem), part.format_token)
        return "string"
