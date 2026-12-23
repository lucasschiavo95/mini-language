"""Grammar for types, parameters and declarations."""
from mini_runtime.frontend.ast_nodes import Enum, Extern, Function, Import, Struct
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.semantics.type_algebra import generic


class DeclarationParser:
    def type_name(self):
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

    def members(self, parse_item, label):
        """Parse the body of a declaration, separated by line breaks, commas or semicolons."""
        self.separators()
        self.expect("{")
        result = []
        self.separators()
        while not self.accept("}"):
            result.append(parse_item())
            if not self.accept(",") and self.current.value not in ("}", ";") and self.current.kind != "NEWLINE":
                self.error(f"esperada separação de {label}")
            self.separators()
        return result

    def function_statement(self):
        name = self.identifier()
        type_params = self.items("]", self.name, required=True) if self.accept("[") else []
        self.expect("(")
        params, defaults, tokens = self.parameters()
        result_type = self.result_type()
        self.separators()
        node = Function(name.value, params, result_type, self.block(), type_params, defaults)
        node.name_token, node.param_tokens = name, tokens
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

    def struct_statement(self):
        name, tokens, defaults = self.identifier(), [], []

        def field():
            tokens.append(self.current)
            pair = self.typed_name()
            self.default(tokens[-1], defaults, "campo")
            return pair

        node = Struct(name.value, self.members(field, "campos"), defaults)
        node.name_token, node.field_tokens = name, tokens
        return node

    def enum_statement(self):
        name, tokens = self.identifier(), []

        def field():
            tokens[-1].append(self.current)
            return self.typed_name()

        def variant():
            tokens.append([self.current])
            return self.name(), self.items(")", field) if self.accept("(") else []

        variants = self.members(variant, "variantes")
        if not variants:
            self.error("enum exige ao menos uma variante")
        node = Enum(name.value, variants)
        node.name_token = name
        node.variant_tokens = tokens  # For each variant, its name and those of its fields.
        return node
