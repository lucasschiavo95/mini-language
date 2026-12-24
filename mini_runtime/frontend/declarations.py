"""Grammar for types, parameters and declarations."""
from mini_runtime.frontend.ast_nodes import Enum, Extern, Function, Import, Struct, TypeAlias
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.methods import short_name
from mini_runtime.semantics.type_algebra import MAX_TUPLE, generic, tuple_name


def tuple_structure(size, token):
    """Declare the structure of the tuples with a size."""
    params = [f"({chr(ord('a') + position)})" for position in range(size)]
    node = Struct(tuple_name(size), [(str(position), param) for position, param in enumerate(params)], type_params=params)
    node.token = node.name_token = token
    node.field_tokens, node.methods, node.resolved = [token] * size, [], True
    return node


class DeclarationParser:
    def tuple_of(self, size, token):
        """Return the name of the structure of a tuple."""
        if not 2 <= size <= MAX_TUPLE:
            raise SourceError(f"uma tupla tem de 2 a {MAX_TUPLE} valores; para mais, use uma struct" if size > MAX_TUPLE
                              else f"uma tupla tem de 2 a {MAX_TUPLE} valores", token)
        self.tuples.setdefault(size, token)
        return tuple_name(size)

    def type_name(self):
        if self.accept("("):
            token = self.previous
            args = self.items(")", self.type_name)
            return generic(self.tuple_of(len(args), token), *args)
        if self.current.kind != "NAME":
            self.expected("nome de tipo")
        token = self.advance()
        name = token.value
        if name == "fn":
            self.expect("(")
            return generic("fn", *self.items(")", self.type_name), self.result_type() or "")
        if self.accept("."):
            member = self.identifier()
            self.type_names.append((token, member))
            name += "." + member.value
        else:
            self.type_names.append((token,))
        if self.accept("["):
            return name + "[" + ", ".join(self.items("]", self.type_name, required=True)) + "]"
        return name

    def result_type(self):
        """Parse the optional result type of a function."""
        if not self.accept("-"):
            return None
        self.expect(">")
        return self.type_name()

    def typed_name(self):
        name = self.name()
        self.expect(":")
        return name, self.type_name()

    def parameters(self):
        """Parse the parameters of a function and return them, their defaults and the tokens of their names."""
        defaults, tokens = [], []

        def parameter():
            token = self.identifier()
            tokens.append(token)
            annotation = self.type_name() if self.accept(":") else None
            self.default(token, defaults, "parâmetro")
            return token.value, annotation

        return self.items(")", parameter), defaults, tokens

    def default(self, token, defaults, label):
        """Parse the optional default of a parameter or field, which those after it must also have."""
        if self.accept("="):
            defaults.append((token.value, self.expression()))
        elif defaults:
            raise SourceError(f"{token.value} precisa de um valor padrão, como o {label} anterior", token)

    def type_parameters(self):
        """Parse the optional names between brackets that stand for types."""
        return self.items("]", self.name, required=True) if self.accept("[") else []

    def members(self, owner, type_params, parse_item, label, used):
        """Parse the body of a type and return its items, separated by line breaks, commas or semicolons, and its methods.

        The items add their names to those used, which no method can repeat.
        """
        self.separators()
        self.expect("{")
        result, methods = [], []
        self.separators()
        while not self.accept("}"):
            if self.accept("fn"):
                methods.append(self.method(owner, type_params))
                self.accept(",")
            else:
                result.append(parse_item())
                if not self.accept(",") and self.current.value not in ("}", ";") and self.current.kind != "NEWLINE":
                    self.error(f"esperada separação de {label}")
            self.separators()
        for method in methods:
            name = short_name(method)
            if name in used:
                raise SourceError(f"{owner} já tem {name}; escolha outro nome para o método", method.name_token)
            used.add(name)
        return result, methods

    def method(self, owner, type_params):
        """Parse a method as a function whose first parameter has the type that it belongs to."""
        token = self.tokens[self.index - 1]
        node = self.mark(self.function_statement(), token)
        if not node.params:
            raise SourceError(f"o método {node.name} precisa de um primeiro parâmetro, sem tipo, que recebe o valor antes "
                              f"do ponto, como em fn {node.name}({owner[0].lower()})", node.name_token)
        receiver, kind = node.params[0]
        if kind or receiver in dict(node.defaults):
            raise SourceError(f"{receiver} recebe o valor antes do ponto; escreva só o nome, sem tipo nem valor padrão",
                              node.param_tokens[0])
        repeated = next((name for name in node.type_params if name in type_params), None)
        if repeated:
            raise SourceError(f"{owner} já tem o tipo {repeated}; o método pode usá-lo sem declarar", node.name_token)
        node.params[0] = receiver, generic(owner, *type_params) if type_params else owner
        node.type_params = [*type_params, *node.type_params]
        node.name, node.method = f"{owner}.{node.name}", True
        return node

    def function_statement(self):
        name = self.identifier()
        type_params = self.type_parameters()
        self.expect("(")
        params, defaults, tokens = self.parameters()
        result_type = self.result_type()
        self.separators()
        node = Function(name.value, params, result_type, self.block(), type_params, defaults)
        node.name_token, node.param_tokens = name, tokens
        return node

    def test_statement(self):
        """Parse a test block as a function without parameters, whose name no other can have."""
        token = self.current
        title = self.string_value() if token.kind == "STRING" else ""
        if not title.strip() or not title.isprintable():
            raise SourceError('dê ao teste um nome simples entre aspas, como em test "soma" { ... }', token)
        if title in self.tests:
            raise SourceError(f"já existe um teste com o nome {title}", token)
        self.tests.add(title)
        self.separators()
        node = Function(f'teste "{title}"', [], None, self.block(), test=title)
        node.name_token, node.param_tokens = token, []
        return node

    def extern_statement(self):
        self.expect("fn")
        name = self.identifier()
        self.expect("(")
        params = self.items(")", self.typed_name)
        self.expect("-")
        self.expect(">")
        result_type = self.type_name()
        self.expect("from")
        library = self.string_value()
        symbol = self.string_value() if self.accept("as") else name.value
        node = Extern(name.value, params, result_type, library, symbol)
        node.name_token = name
        return node

    def import_statement(self):
        name = self.name()
        alias = self.identifier() if self.accept("as") else None
        node = Import(name, alias.value if alias else None)
        node.alias_token = alias
        return node

    def type_statement(self):
        name = self.identifier()
        if self.current.value == "[":
            self.error("type não aceita parâmetros de tipo; use uma struct genérica")
        self.expect("=")
        node = TypeAlias(name.value, self.type_name())
        node.name_token = name
        return node

    def struct_statement(self):
        name, type_params, tokens, defaults, used = self.identifier(), self.type_parameters(), [], [], set()

        def field():
            tokens.append(self.current)
            pair = self.typed_name()
            self.default(tokens[-1], defaults, "campo")
            used.add(pair[0])
            return pair

        items, methods = self.members(name.value, type_params, field, "campos", used)
        node = Struct(name.value, items, defaults, type_params)
        node.name_token, node.field_tokens, node.methods = name, tokens, methods
        return node

    def enum_statement(self):
        name, type_params, tokens, used = self.identifier(), self.type_parameters(), [], set()

        def field():
            tokens[-1].append(self.current)
            return self.typed_name()

        def variant():
            tokens.append([self.current])
            used.add(self.current.value)
            return self.name(), self.items(")", field) if self.accept("(") else []

        variants, methods = self.members(name.value, type_params, variant, "variantes", used)
        if not variants:
            self.error("enum exige ao menos uma variante")
        node = Enum(name.value, variants, type_params)
        node.name_token, node.methods = name, methods
        node.variant_tokens = tokens  # For each variant, its name and those of its fields.
        return node
