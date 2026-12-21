"""Static checks for statements and control flow."""
from mini_runtime.frontend.parser import (
    Struct, Assign, SetIndex, Print, If, While, For, Break, Continue, Function,
    Extern, Return, ExpressionStatement, Try,
)
from mini_runtime.semantics.typesystem import split_type, frozen_element


from mini_runtime.semantics.checker_scope import Scope


class StatementChecks:
    def statements(self, nodes, scope, result_type=None):
        if not self.collect_errors:
            return self._statements(nodes, scope, result_type)
        from mini_runtime.frontend.diagnostics import SourceError
        returns = False
        for node in nodes:
            try:
                returns = self._statements([node], scope, result_type) or returns
            except SourceError as error:
                self.errors.append(error)
        return returns

    def _statements(self, nodes, scope, result_type=None):
        returns = False
        for node in nodes:
            if isinstance(node, Assign):
                expected = node.type_name if node.declared else scope.lookup(node.name)
                actual = self.contextual(node.value, scope, expected)
                if node.declared:
                    if node.name in scope.types:
                        self.error(node, f"variável já declarada: {node.name}")
                    if node.type_name:
                        self.validate_type(node, node.type_name, self.type_vars)
                        self.require(node.value, actual, node.type_name)
                    elif "?" in actual:
                        self.error(node, "declare o tipo da coleção ou variante incompleta")
                    scope.types[node.name] = node.type_name or actual
                    if node.constant:
                        scope.constants.add(node.name)
                else:
                    expected = scope.lookup(node.name)
                    if expected is None:
                        self.error(node, f"use let para declarar {node.name}")
                    if scope.is_constant(node.name):
                        self.error(node, f"constante não pode ser reatribuída: {node.name}")
                    self.require(node.value, actual, expected)
            elif isinstance(node, SetIndex):
                container = self.expression(node.target.value, scope)
                index = self.expression(node.target.index, scope)
                value = self.expression(node.value, scope)
                base, args = split_type(container)
                if base == "list":
                    self.require(node.target.index, index, "int")
                    self.require(node.value, value, args[0])
                elif base == "dict":
                    self.require(node.target.index, index, args[0])
                    self.require(node.value, value, args[1])
                else:
                    self.error(node, "atribuição por índice exige lista ou dicionário")
            elif isinstance(node, ExpressionStatement):
                self.expression(node.value, scope)
            elif isinstance(node, Print):
                self.expression(node.value, scope)
            elif isinstance(node, If):
                self.require(node.condition, self.expression(node.condition, scope), "bool")
                yes = self.statements(node.body, Scope(scope), result_type)
                no = self.statements(node.otherwise, Scope(scope), result_type)
                returns = returns or (yes and no)
            elif isinstance(node, Try):
                body_returns = self.statements(node.body, Scope(scope), result_type)
                handler_scope = Scope(scope)
                if node.name:
                    handler_scope.types[node.name] = "string"
                catch_returns = self.statements(node.handler, handler_scope, result_type)
                final_returns = self.statements(node.final, Scope(scope), result_type)
                returns = returns or final_returns or (body_returns and (not node.name or catch_returns))
            elif isinstance(node, (While, For)):
                inner = Scope(scope)
                if isinstance(node, While):
                    self.require(node.condition, self.expression(node.condition, scope), "bool")
                else:
                    iterable = self.expression(node.iterable, scope)
                    base, args = split_type(iterable)
                    frozen = base == "Frozen"
                    if frozen:
                        base, args = split_type(args[0])
                    if iterable == "string":
                        item_type = "string"
                    elif base in ("list", "dict"):
                        item_type = args[0]
                        if frozen:
                            item_type = frozen_element(item_type)
                    else:
                        self.error(node, "for exige lista, dicionário ou string")
                    if item_type == "?":
                        self.error(node, "declare o tipo da coleção antes de iterar")
                    inner.types[node.name] = item_type
                self.loop_depth += 1
                try:
                    self.statements(node.body, inner, result_type)
                finally:
                    self.loop_depth -= 1
            elif isinstance(node, (Break, Continue)):
                if not self.loop_depth:
                    self.error(node, "comando fora de laço")
            elif isinstance(node, Return):
                if result_type is None:
                    self.error(node, "return fora de função")
                self.require(node, self.contextual(node.value, scope, result_type), result_type)
                returns = True
            elif isinstance(node, (Function, Extern, Struct)):
                self.error(node, "funções e estruturas devem ser declaradas no nível principal")
            else:
                raise TypeError("Comando desconhecido")
        return returns
