"""Static checks for statements and control flow."""
from dataclasses import dataclass

from mini_runtime.frontend.ast_nodes import Break, Call, CallValue, Continue, For, Function, Lambda, ListLiteral, Literal, Return, While
from mini_runtime.frontend.block_values import LABELS
from mini_runtime.frontend.defaults import children
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.lowering import ITEM, branches, structure_problem, subject, update
from mini_runtime.frontend.matching import Cases
from mini_runtime.runtime.collections_ops import NOT_A_LIST, TUPLE_CHANGE, wrong_size
from mini_runtime.semantics.checker_scope import Scope
from mini_runtime.semantics.checker_types import key_problem
from mini_runtime.semantics.typesystem import ENDING_BUILTINS, collection, described_type, is_key, is_tuple, merge_types, split_type, unwrapping

# The result type of a function that only runs its statements. Outside functions it is None.
NO_VALUE = ""
# The result type of an anonymous function that left it out.
UNKNOWN = "?"


@dataclass
class Branches:
    """The blocks of an if or match used as a value, with the type found so far."""
    label: str
    expected: str | None
    type_name: str | None = None


def has_break(node, loops=0):
    """Tell whether a break inside the body of a loop, and of this many others inside it, leaves the loop."""
    if isinstance(node, (Function, Lambda)):
        return False
    if isinstance(node, Break):
        return node.levels >= loops
    inner = loops + isinstance(node, (For, While))
    return any(has_break(child, inner) for child in children(node))


def returns_value(node):
    """Tell whether a function has a return with a value."""
    if isinstance(node, Return):
        return node.value is not None
    return not isinstance(node, Lambda) and any(map(returns_value, children(node)))


class StatementChecks:
    def statements(self, nodes, scope, result_type=None):
        """Check statements in order and tell whether they always return."""
        returns, last = False, None
        for node in nodes:
            # A return may only be there to show that the function always gives a value.
            if (returns is True or isinstance(last, (Break, Continue))) and (isinstance(last, Return) or not isinstance(node, Return)):
                self.warn(node, "este comando nunca é executado, porque o anterior sempre sai antes dele")
                returns = "warned"
            last = node
            try:
                returns = bool(self.visit_node("check_", node, scope, result_type)) or returns
            except SourceError as error:
                if not self.collect_errors:
                    raise
                self.errors.append(error)
        return bool(returns)

    def check_Assign(self, node, scope, result_type):
        if node.declared:
            self.declaration(node, scope)
            return
        expected = None if getattr(node, "undeclared", False) else scope.lookup(node.name)
        actual = self.contextual(node.value, scope, expected)
        if expected is None:
            self.error(node, f"use let para declarar {node.name}")
        if scope.is_constant(node.name):
            self.error(node, f"constante não pode ser reatribuída: {node.name}")
        self.require(node.value, actual, expected)

    def declaration(self, node, scope):
        outer, self.declaring = self.declaring, node.name
        try:
            actual = self.contextual(node.value, scope, node.type_name)
        finally:
            self.declaring = outer
        if getattr(node, "unused", False):
            self.warn(node, f"{node.name} nunca é usada; apague-a ou, se só importa executar o valor, escreva let _ = ...")
        if node.name in scope.types:
            self.error(node, f"variável já declarada: {node.name}")
        if node.type_name:
            self.validate_type(node, node.type_name, self.type_vars)
        elif "?" in actual:
            known = actual.replace("?", "int")
            self.error(node, f"declare o tipo da coleção ou variante incompleta, como em let {node.name}: {known}")
        scope.types[node.name] = node.type_name or actual
        if node.constant:
            scope.constants.add(node.name)
        # A wrong value does not make later uses of an annotated name wrong.
        self.require(node.value, actual, scope.types[node.name])

    def check_Unpack(self, node, scope, result_type):
        if node.structure:
            self.check_fields(node, scope, result_type)
            return
        kind = self.contextual(node.value, scope, node.type_name)
        if node.type_name:
            self.validate_type(node, node.type_name, self.type_vars)
            self.require(node.value, kind, node.type_name)
            kind = node.type_name
        base, args = collection(kind)
        if base != "list":
            hint = "; para uma tupla, use (a, b)" if is_tuple(kind) else ""
            self.error(node.value, f"{NOT_A_LIST}, recebido {kind}{hint}")
        if isinstance(node.value, ListLiteral) and len(node.value.items) != len(node.targets):
            self.error(node.value, wrong_size(len(node.targets), len(node.value.items)))
        with scope.holding(ITEM, args[0]):
            self.statements(node.targets, scope, result_type)

    def check_fields(self, node, scope, result_type):
        """Check let Point(x, y) = point."""
        if problem := structure_problem(node, self.structs):
            hint = "" if node.structure in self.structs else self.suggestion(node, node.structure, self.structs)
            self.error(node, f"{node.structure} não é uma estrutura{hint}" if hint else problem)
        kind = self.contextual(node.value, scope, node.type_name)
        if node.type_name:
            self.validate_type(node, node.type_name, self.type_vars)
            self.require(node.value, kind, node.type_name)
            kind = node.type_name
        if self.declared_type(kind) != node.structure:
            hint = "; para uma lista, use [a, b]" if is_tuple(node.structure) and collection(kind)[0] == "list" else ""
            self.error(node.value, f"esperado {described_type(node.structure)}, recebido {kind}{hint}")
        for target, field in zip(node.targets, self.fields_of(kind).values()):
            with scope.holding(ITEM, field):
                self.statements([target], scope, result_type)

    def check_SetIndex(self, node, scope, result_type):
        container = self.expression(node.target.value, scope)
        index = self.expression(node.target.index, scope)
        base, args = split_type(container)
        value = self.contextual(node.value, scope, args[-1] if base in ("list", "dict") else None)
        if base not in ("list", "dict"):
            hint = "; para um conjunto, use add(conjunto, valor)" if base == "set" else TUPLE_CHANGE if is_tuple(base) else ""
            self.error(node, f"atribuição por índice exige lista ou dicionário{hint}")
        self.require(node.target.index, index, "int" if base == "list" else args[0])
        self.require(node.value, value, args[-1])

    def check_SetField(self, node, scope, result_type):
        expected = self.expression(node.target, scope)
        self.require(node.value, self.contextual(node.value, scope, expected), expected)

    def check_Update(self, node, scope, result_type):
        self.statements(update(node), Scope(scope), result_type)

    def check_ExpressionStatement(self, node, scope, result_type):
        call = node.value
        if node.discarded:
            self.expression(call, scope)
            return False
        if isinstance(call, Lambda):
            self.error(call, "função sem nome: guarde-a em uma variável ou passe-a a outra função")
        if not isinstance(call, (Call, CallValue)):
            self.refuse_silence(call, self.expression(call, scope))
            return False
        kind = self.call_type(call, scope)
        node.gives_value = kind is not None
        self.refuse_silence(call, kind)
        return self.ends_program(call, scope)

    def refuse_silence(self, node, kind):
        """Warn about a failure that nobody would notice."""
        if kind and kind.startswith(("Result[", "list[Result[")):
            name = getattr(getattr(node, "callee", node), "name", None)
            advice = "use unwrap(...) para parar, match para tratar" if kind.startswith("Result[") else "confira cada um com for"
            self.warn(node, f"o resultado{f' de {name}' if name and isinstance(node, (Call, CallValue)) else ''} é ignorado, e uma "
                            f"falha passaria em silêncio; {advice} ou let _ = ... para ignorar")

    def ends_program(self, call, scope):
        return (isinstance(call, Call) and call.name in ENDING_BUILTINS and call.name not in self.functions
                and not self.called_variable(call, scope))

    def branches_type(self, node, scope, expected=None):
        """Return the type of an if or match used as a value, which every block shares."""
        label = LABELS[type(node)]
        outer, self.branches = (self.branches, self.collect_errors), Branches(label, expected)
        self.collect_errors = False  # The statement around the expression reports its first error.
        try:
            self.visit_node("check_", node, scope, None)
            if self.branches.type_name is None:
                self.error(node, f"nenhum bloco do {label} dá um valor")
            return self.branches.type_name
        finally:
            self.branches, self.collect_errors = outer

    def check_BlockValue(self, node, scope, result_type):
        branches = self.branches
        if self.ends_program(node.value, scope):
            self.call_type(node.value, scope)
            return
        kind = self.contextual(node.value, scope, branches.expected)
        merged = kind if branches.type_name is None else merge_types(branches.type_name, kind)
        if merged is None:
            self.error(node, f"os blocos do {branches.label} dão tipos diferentes: {branches.type_name} e {kind}"
                             + (unwrapping(kind) or unwrapping(branches.type_name)))
        branches.type_name = merged

    def check_Collect(self, node, scope, result_type):
        expected = self.collected
        key = [] if node.key is None else [self.expression(node.key, scope)]
        if key and expected:
            self.require(node.key, key[0], expected[0])
        elif key and not is_key(key[0], *self.type_vars):
            self.error(node.key, key_problem("dict", key[0]))
        if expected and expected[-1] == "json":
            node.value = self.json_item(node.value, scope)
        value = self.contextual(node.value, scope, expected[-1] if expected else None)
        if expected:
            self.require(node.value, value, expected[-1])
        self.collected = (*key, value)

    def check_Print(self, node, scope, result_type):
        self.expression(node.value, scope)

    def check_If(self, node, scope, result_type):
        self.require(node.condition, self.expression(node.condition, scope), "bool")
        yes = self.statements(node.body, Scope(scope), result_type)
        no = self.statements(node.otherwise, Scope(scope), result_type)
        return yes and no

    def check_Match(self, node, scope, result_type):
        kind = self.expression(node.value, scope)
        try:
            Cases(self.enums, self.structs, self.variants_of, self.fields_of, self.used).check(node, kind)
        except SourceError as error:
            raise SourceError(self.written(node, str(error.message)), error.token) from None
        node.checked = True
        outer = Scope(scope)
        outer.types[subject(node).name] = kind
        returns = True
        for _, names, guard, body in branches(node):
            inner = Scope(outer)
            for name in names:
                self.declaration(name, inner)
            if guard is not None:
                self.require(guard, self.expression(guard, inner), "bool")
            returns = self.statements(body, inner, result_type) and returns
        return returns

    def check_Try(self, node, scope, result_type):
        body_returns = self.statements(node.body, Scope(scope), result_type)
        handler_scope = Scope(scope)
        if node.name:
            handler_scope.types[node.name] = "string"
        catch_returns = self.statements(node.handler, handler_scope, result_type)
        final_returns = self.statements(node.final, Scope(scope), result_type)
        return final_returns or (body_returns and (not node.name or catch_returns))

    def check_While(self, node, scope, result_type):
        self.require(node.condition, self.expression(node.condition, scope), "bool")
        self.loop(node, Scope(scope), result_type)
        # What comes after while true only runs if a break leaves it.
        return isinstance(node.condition, Literal) and node.condition.value is True and not has_break(node.body)

    def check_For(self, node, scope, result_type):
        iterable = self.expression(node.iterable, scope)
        inner = Scope(scope)
        if node.value_name:
            inner.types[node.name], inner.types[node.value_name] = self.pair_types(node, iterable)
        else:
            inner.types[node.name] = self.item_type(node, iterable)
        self.loop(node, inner, result_type)

    def item_type(self, node, iterable):
        base, args = collection(iterable)
        if iterable == "string":
            return "string"
        if base not in ("list", "dict", "set"):
            self.error(node.iterable, f"for exige lista, dicionário, conjunto ou string, recebido {iterable}{unwrapping(iterable)}")
        if args[0] == "?":
            self.error(node, "declare o tipo da coleção antes de iterar")
        return args[0]

    def pair_types(self, node, iterable):
        """Return the types of the two names of a loop."""
        item = self.item_type(node, iterable)
        base, args = collection(iterable)
        return (item, args[1]) if base == "dict" else ("int", item)

    def loop(self, node, scope, result_type):
        self.loop_depth += 1
        try:
            self.statements(node.body, scope, result_type)
        finally:
            self.loop_depth -= 1

    def check_Break(self, node, scope, result_type):
        if not self.loop_depth:
            self.error(node, "comando fora de laço")

    check_Continue = check_Break

    def check_Return(self, node, scope, result_type):
        if result_type is None:
            self.error(node, "return fora de função")
        if result_type == UNKNOWN:
            self.infer_return(node, scope)
            return True
        if node.value is None:
            if result_type:
                self.error(node, f"return exige um valor {result_type}")
        elif not result_type:
            self.error(node.value, "um teste não retorna valor; use assert para conferir" if self.in_test
                       else "a função não declara retorno; escreva -> e o tipo depois dos parâmetros")
        else:
            self.require(node, self.contextual(node.value, scope, result_type), result_type)
        return True
