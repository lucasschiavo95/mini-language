from mini_runtime.frontend.parser import (
    Literal, Variable, Unary, Binary, Call, ListLiteral, DictLiteral, Index, Member,
    Struct, Assign, SetIndex, Print, If, While, For, Break, Continue, Function, Extern, Return, ExpressionStatement, Try,
)
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.semantics.typesystem import (
    BUILTINS, bind_type, builtin_type, compatible, generic, is_list, list_type,
    element_type, split_type, substitute, merge_types, freezable, frozen_element,
)


def suggestion(name, candidates):
    from difflib import get_close_matches
    matches = get_close_matches(name, candidates, n=1, cutoff=0.65)
    return f"; você quis dizer '{matches[0]}'?" if matches else ""


class Scope:
    def __init__(self, parent=None):
        self.parent = parent
        self.types = {}
        self.constants = set()

    def lookup(self, name):
        if name in self.types:
            return self.types[name]
        return self.parent.lookup(name) if self.parent else None

    def is_constant(self, name):
        if name in self.types:
            return name in self.constants
        return self.parent.is_constant(name) if self.parent else False


class Checker:
    def __init__(self):
        self.functions = {}
        self.structs = {}
        self.global_scope = Scope()
        self.type_vars = set()
        self.loop_depth = 0

    def error(self, node, message):
        token = node.token
        raise SourceError(message, token)

    def require(self, node, actual, expected):
        if not compatible(actual, expected):
            hint = ""
            if (actual, expected) in (("int", "float"), ("float", "int")):
                hint = f"; use to_{expected} e trate o Result"
            self.error(node, f"esperado {expected}, recebido {actual}{hint}")

    def validate_type(self, node, name, variables=()):
        if name is None:
            return
        base, args = split_type(name)
        arities = {"list": 1, "dict": 2, "Option": 1, "Result": 2, "Task": 1, "Frozen": 1}
        if base in arities:
            if len(args) != arities[base]:
                self.error(node, f"quantidade incorreta de tipos em {name}")
            if base == "dict" and args[0] not in {"int", "bool", "string", *variables}:
                self.error(node, "chaves de dicionário devem ser string, int ou bool")
            if base == "Frozen" and (split_type(args[0])[0] not in ("list", "dict") or not freezable(args[0])):
                self.error(node, "Frozen exige coleção de valores primitivos")
            for arg in args:
                self.validate_type(node, arg, variables)
        elif args or base not in {"int", "float", "bool", "string", "json", *self.structs, *variables}:
            candidates = {"int", "float", "bool", "string", "json", *arities, *self.structs, *variables}
            self.error(node, f"tipo desconhecido: {name}" + suggestion(name, candidates))

    def common(self, node, types, label):
        result = "?"
        for actual in types:
            merged = merge_types(result, actual)
            if merged is None:
                self.error(node, f"{label} exige tipos iguais: {result} e {actual}")
            result = merged
        return result

    def ordered(self, node, params):
        if not node.labels:
            return node.args
        from mini_runtime.frontend.callargs import argument_order
        try:
            return [node.args[i] for i in argument_order(params, node.labels)]
        except ValueError as error:
            self.error(node, str(error))

    def contextual(self, node, scope, expected):
        """Check collection literals against an explicit annotation."""
        base, args = split_type(expected) if expected else ("", [])
        if isinstance(node, ListLiteral) and base == "list":
            for item in node.items:
                self.require(item, self.contextual(item, scope, args[0]), args[0])
            return expected
        if isinstance(node, DictLiteral) and base == "dict":
            for key, value in node.items:
                self.require(key, self.expression(key, scope), args[0])
                self.require(value, self.contextual(value, scope, args[1]), args[1])
            return expected
        return self.expression(node, scope)

    def expression(self, node, scope):
        if isinstance(node, Literal):
            from mini_runtime.runtime.numeric import check_number
            try:
                check_number(node.value)
            except ValueError as error:
                self.error(node, str(error))
            return "string" if type(node.value) is str else type(node.value).__name__
        if isinstance(node, Variable):
            found = scope.lookup(node.name)
            if found is None:
                names = set()
                current = scope
                while current:
                    names.update(current.types)
                    current = current.parent
                self.error(node, f"variável não declarada: {node.name}" + suggestion(node.name, names))
            return found
        if isinstance(node, ListLiteral):
            return list_type(self.common(node, [self.expression(x, scope) for x in node.items], "lista"))
        if isinstance(node, DictLiteral):
            keys = [self.expression(k, scope) for k, _ in node.items]
            values = [self.expression(v, scope) for _, v in node.items]
            key = self.common(node, keys, "chaves")
            if key not in ("string", "int", "bool", "?"):
                self.error(node, "chaves devem ser string, int ou bool")
            return generic("dict", key, self.common(node, values, "valores"))
        if isinstance(node, Member):
            value = self.expression(node.value, scope)
            fields = self.structs.get(value)
            if fields is None or node.name not in fields:
                self.error(node, f"campo {node.name} não existe em {value}" + suggestion(node.name, fields or ()))
            return fields[node.name]
        if isinstance(node, Index):
            value = self.expression(node.value, scope)
            index = self.expression(node.index, scope)
            base, args = split_type(value)
            frozen = base == "Frozen"
            if frozen:
                base, args = split_type(args[0])
            if base == "dict":
                self.require(node.index, index, args[0])
                return frozen_element(args[1]) if frozen else args[1]
            self.require(node.index, index, "int")
            if value == "string":
                return "string"
            if base == "list":
                return frozen_element(args[0]) if frozen else args[0]
            self.error(node, "índice exige string, lista ou dicionário")
        if isinstance(node, Unary):
            value = self.expression(node.operand, scope)
            if node.op == "not":
                self.require(node, value, "bool")
                return "bool"
            if value not in ("int", "float"):
                self.error(node, "negação aritmética exige número")
            return value
        if isinstance(node, Binary):
            left = self.expression(node.left, scope)
            right = self.expression(node.right, scope)
            if node.op in ("and", "or"):
                self.require(node.left, left, "bool")
                self.require(node.right, right, "bool")
                return "bool"
            numeric = left in ("int", "float") and right in ("int", "float")
            if numeric and left != right:
                self.error(node, "números de tipos diferentes exigem conversão explícita")
            if node.op in ("==", "!="):
                if not numeric and not (compatible(left, right) or compatible(right, left)):
                    self.error(node, f"não é possível comparar {left} e {right}")
                return "bool"
            if node.op == "+" and left == right == "string":
                return "string"
            if not numeric:
                self.error(node, "operação exige números ou duas strings para +")
            if node.op in ("<", "<=", ">", ">="):
                return "bool"
            return "float" if node.op == "/" or "float" in (left, right) else "int"
        if isinstance(node, Call):
            if node.labels and node.name in BUILTINS:
                self.error(node, "argumentos nomeados exigem função ou estrutura declarada")
            if node.name == "spawn":
                if len(node.args) != 2 or not isinstance(node.args[0], Literal) or type(node.args[0].value) is not str:
                    self.error(node, "spawn exige nome literal de função e argumento")
                fn = self.functions.get(node.args[0].value)
                if not isinstance(fn, Function) or len(fn.params) != 1:
                    self.error(node, "spawn exige função Mini com um parâmetro")
                bindings = {}
                actual = self.expression(node.args[1], scope)
                if not bind_type(actual, fn.params[0][1], fn.type_params, bindings):
                    self.error(node, "argumento incompatível com a função")
                for variable in fn.type_params:
                    bindings.setdefault(variable, "?")
                return generic("Task", substitute(fn.result_type, bindings))
            if node.name == "parallel_map":
                if len(node.args) != 2 or not isinstance(node.args[0], Literal) or type(node.args[0].value) is not str:
                    self.error(node, "parallel_map exige nome literal de função e lista")
                name = node.args[0].value
                fn = self.functions.get(name)
                if not isinstance(fn, Function) or len(fn.params) != 1:
                    self.error(node, "parallel_map exige função Mini com um parâmetro")
                sequence = self.expression(node.args[1], scope)
                if not is_list(sequence):
                    self.error(node, "parallel_map exige lista")
                bindings = {}
                if not bind_type(element_type(sequence), fn.params[0][1], fn.type_params, bindings):
                    self.error(node, "tipo da lista incompatível com a função")
                for variable in fn.type_params:
                    bindings.setdefault(variable, "?")
                return list_type(substitute(fn.result_type, bindings))
            if node.name in self.structs:
                fields = self.structs[node.name]
                if len(node.args) != len(fields):
                    self.error(node, f"{node.name} espera {len(fields)} campos")
                for arg, expected in zip(self.ordered(node, list(fields.items())), fields.values()):
                    self.require(arg, self.contextual(arg, scope, expected), expected)
                return node.name
            if node.name in BUILTINS:
                types = [self.expression(arg, scope) for arg in node.args]
                try:
                    return builtin_type(node.name, types)
                except ValueError as error:
                    self.error(node, str(error))
            if node.name not in self.functions:
                candidates = {*self.functions, *self.structs, *BUILTINS}
                self.error(node, f"função não definida: {node.name}" + suggestion(node.name, candidates))
            fn = self.functions[node.name]
            if len(node.args) != len(fn.params):
                self.error(node, f"quantidade incorreta de argumentos em {node.name}")
            bindings = {}
            for arg, (_, expected) in zip(self.ordered(node, fn.params), fn.params):
                actual = self.contextual(arg, scope, expected)
                if not bind_type(actual, expected, fn.type_params, bindings):
                    self.error(arg, f"esperado {substitute(expected, bindings)}, recebido {actual}")
            for variable in fn.type_params:
                bindings.setdefault(variable, "?")
            return substitute(fn.result_type, bindings)
        raise TypeError("Expressão desconhecida")

    def statements(self, nodes, scope, result_type=None):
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

    def check(self, nodes):
        for node in nodes:
            if isinstance(node, Struct):
                if node.name in self.structs or node.name in BUILTINS or node.name in (
                    "int", "float", "bool", "string", "json", "any", "list", "dict", "Option", "Result", "Task", "Frozen"
                ):
                    self.error(node, f"estrutura duplicada ou reservada: {node.name}")
                fields = dict(node.fields)
                if len(fields) != len(node.fields):
                    self.error(node, "campo duplicado")
                self.structs[node.name] = fields
        for node in nodes:
            if isinstance(node, Struct):
                for _, annotation in node.fields:
                    self.validate_type(node, annotation)
            if isinstance(node, (Function, Extern)):
                if node.name in self.functions or node.name in self.structs or node.name in BUILTINS:
                    self.error(node, f"função duplicada ou reservada: {node.name}")
                if not node.result_type or any(t is None for _, t in node.params):
                    self.error(node, "tipagem estática exige tipos nos parâmetros e no retorno")
                if len({name for name, _ in node.params}) != len(node.params):
                    self.error(node, "parâmetro duplicado")
                if len(set(node.type_params)) != len(node.type_params) or set(node.type_params) & (
                    {"int", "float", "bool", "string", "json", "any", "list", "dict", "Option", "Result", "Task", "Frozen"} | set(self.structs)
                ):
                    self.error(node, "parâmetro de tipo duplicado ou reservado")
                if isinstance(node, Extern) and (not node.library or not node.symbol or any(
                    t not in ("int", "float", "bool", "string") for t in [node.result_type, *(t for _, t in node.params)]
                )):
                    self.error(node, "extern exige tipos primitivos e biblioteca e símbolo válidos")
                self.validate_type(node, node.result_type, node.type_params)
                for _, annotation in node.params:
                    self.validate_type(node, annotation, node.type_params)
                self.functions[node.name] = node
        self.statements([n for n in nodes if not isinstance(n, (Function, Extern, Struct))], self.global_scope)
        for fn in self.functions.values():
            if isinstance(fn, Extern):
                continue
            self.type_vars = set(fn.type_params)
            scope = Scope(self.global_scope)
            scope.types.update(fn.params)
            if not self.statements(fn.body, scope, fn.result_type):
                self.error(fn, f"a função {fn.name} precisa retornar em todos os caminhos")
        self.type_vars = set()


def check(nodes):
    Checker().check(nodes)
