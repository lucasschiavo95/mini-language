"""Recursive-descent parser for Mini statements."""
from mini_runtime.frontend.ast_nodes import (
    Assign, Block, Break, Call, Case, Clause, Collect, Constant, Continue, Enum, ExpressionStatement, For, Function, If, Index, Item, ListLiteral, Literal,
    Match, Member, Print, Return, SetField, SetIndex, Shape, Struct, Try, Unpack, Update, Variable, While,
)
from mini_runtime.frontend.cursor import KEYWORDS, TokenCursor
from mini_runtime.frontend.declarations import DeclarationParser, tuple_structure
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.expressions import ExpressionParser
from mini_runtime.frontend.hints import STATEMENTS as STATEMENTS_ELSEWHERE, advice, syntax_advice
from mini_runtime.frontend.lowering import ELEMENT, PAIR
from mini_runtime.frontend.matching import VARIANTS, literal
from mini_runtime.semantics.type_algebra import RESERVED_TYPES, collection, described_type, is_tuple, split_type

DECLARATIONS = {
    "import": "importações só podem aparecer",
    **dict.fromkeys(("fn", "extern", "struct", "enum", "type"), "funções, estruturas, enums e tipos devem ser declarados"),
    "test": "os blocos de teste devem ficar",
}

ASSIGNMENTS = ("=", "+=", "-=", "*=", "/=", "//=", "%=", "&=", "|=", "^=", "<<=", ">>=")


class Parser(TokenCursor, ExpressionParser, DeclarationParser):
    def parse(self):
        result = self.statements()
        if self.current.kind != "EOF":
            self.error("esperado fim do programa")
        return [*(tuple_structure(size, token) for size, token in sorted(self.tuples.items())), *result]

    def statements(self):
        result = []
        self.separators()
        while self.current.kind != "EOF" and self.current.value != "}":
            start = self.current
            node = self.statement()
            result.append(node)
            result.extend(getattr(node, "methods", ()))  # They are functions like the others from here on.
            if (self.current.kind not in ("NEWLINE", "EOF")
                    and self.current.value not in (";", "}")
                    and not isinstance(node, (If, Match, While, For, Function, Struct, Enum, Try))):
                self.error("esperada quebra de linha ou ';'"
                           + (advice(STATEMENTS_ELSEWHERE, start.value) or syntax_advice(self.tokens, self.index)))
            self.separators()
        return result

    def block(self):
        start = self.current
        self.expect("{")
        outer = self.open(joined=False)
        self.depth += 1
        body = self.statements()
        self.depth -= 1
        end = self.current
        self.close("}", outer)
        return Block(body, start, end)

    def statement(self):
        name = self.loop_name()
        token, types = self.current, len(self.type_names)
        if self.current.value in STATEMENTS and self.starts_statement():
            if self.depth and token.value in DECLARATIONS:
                self.error(DECLARATIONS[token.value] + " no nível principal")
            self.advance()
            node = STATEMENTS[token.value](self, name) if name else STATEMENTS[token.value](self)
        elif self.current.value in ("let", "const") or (
            self.current.kind == "NAME" and self.tokens[self.index + 1].value == "="
        ):
            node = self.assignment()
        else:
            node = self.expression_statement()
        node.type_names = self.type_names[types:]
        return self.mark(node, token)

    def loop_name(self):
        """Parse the name in name: for ... or name: while ..., if there is one."""
        if (self.current.kind != "NAME" or self.current.value in KEYWORDS or self.tokens[self.index + 1].value != ":"
                or self.tokens[self.index + 2].value not in ("for", "while")):
            return None
        name = self.identifier()
        if any(outer and outer.value == name.value for outer in self.loops):
            raise SourceError(f"o laço de fora já tem o nome {name.value}", name)
        self.expect(":")
        return name

    def loop_body(self, label, parse):
        self.loops.append(label)
        body = parse()
        self.loops.pop()
        return body

    def loop_exit(self, kind):
        """Parse the name of the loop that break or continue affects, which is the nearest one without a name."""
        word, token = self.previous.value, self.current
        if token.kind == "NUMBER":
            self.error(f"{word} usa o nome do laço, como em linhas: for linha in tabela {{ {word} linhas }}")
        if token.kind != "NAME" or token.value in KEYWORDS:
            return kind()
        self.advance()
        for levels, name in enumerate(reversed(self.loops)):
            if name and name.value == token.value:
                node = kind(levels)
                node.name_token, node.loop_token = token, name
                return node
        raise SourceError(f"nenhum laço em volta deste {word}, na mesma função, tem o nome {token.value}; "
                          f"dê o nome antes do laço, como em {token.value}: for ...", token)

    def optional_block(self, keyword):
        """Parse a block introduced by a keyword that may follow line breaks."""
        saved = self.index
        self.separators()
        if self.accept(keyword):
            self.separators()
            return self.block()
        self.index = saved
        return []

    def assignment(self):
        constant = self.accept("const")
        declared = constant or self.accept("let")
        names, structure = self.pattern() if declared else ([], None)
        if structure:
            if is_tuple(structure):
                return self.unpacked_tuple(names, structure, constant)
            self.expect("=")
            return Unpack(self.expression(), self.declared_targets(names, constant=constant), structure=structure)
        if names:
            return self.unpacking(names, constant)
        name = self.identifier()
        annotation = self.type_name() if declared and self.accept(":") else None
        self.expect("=")
        if name.value == "_" and not constant and not annotation:
            return ExpressionStatement(self.expression(), True)
        node = Assign(name.value, self.expression(), declared, annotation, constant)
        node.name_token = name
        return node

    def unpacked_tuple(self, names, structure, constant):
        """Parse the rest of let (a, b) = tuple."""
        annotation, args = None, [None] * len(names)
        if self.accept(":"):
            start, annotation = self.current, self.type_name()
            base, given = split_type(annotation)
            args = given or args  # The name of a type may stand for a tuple, which only the checker knows.
            if base != structure and (given or base in RESERVED_TYPES):
                raise SourceError(f"o tipo depois dos nomes é o de {described_type(structure)}, como (int, string)", start)
        self.expect("=")
        targets = [target for name, kind in zip(names, args) for target in self.declared_targets([name], kind, constant)]
        return Unpack(self.expression(), self.placed(targets), annotation, structure)

    def placed(self, targets):
        """Give each target the element in its own position."""
        for position, target in enumerate(targets):
            target.value.position = position
        return targets

    def unpacking(self, names, constant):
        """Parse the rest of let [a, b] = list."""
        start, annotation = self.current, None
        if self.accept(":"):
            start, annotation = self.current, self.type_name()
        base, args = collection(annotation or "list[?]")
        if base != "list" or len(args) != 1:
            raise SourceError("o tipo depois de [a, b] é o da lista inteira, como list[int]", start)
        targets = self.declared_targets(names, annotation and args[0], constant)
        self.expect("=")
        return Unpack(self.expression(), targets, annotation)

    def pattern(self):
        """Parse the names of [a, b], (a, b) or Point(x, y), if one of them comes next, and return them and the structure."""
        structure = None
        if (self.current.kind == "NAME" and self.current.value not in KEYWORDS
                and self.tokens[self.index + 1].value in ("(", ".")):
            token, structure = self.current, self.type_name()
            if "[" in structure:
                raise SourceError("escreva só o nome da estrutura, sem os tipos", token)
            self.expect("(")
        elif self.accept("("):
            token = self.previous
            names = self.items(")", self.identifier)
            return names, self.tuple_of(len(names), token)
        elif not self.accept("["):
            return [], None
        names = self.items(")" if structure else "]", self.identifier)
        if not names:
            raise SourceError(f"esperado ao menos um nome entre {'parênteses' if structure else 'colchetes'}", self.previous)
        return names, structure

    def declared_targets(self, names, annotation=None, constant=False):
        """Return the statements that declare a variable for each element of a list."""
        targets = []
        for position, name in enumerate(names):
            item = self.mark(Item(position), name)
            # The name _ stands for an element that the program does not use.
            node = ExpressionStatement(item, True) if name.value == "_" else Assign(name.value, item, True, annotation, constant)
            node.name_token = name
            targets.append(self.mark(node, name))
        return targets

    def unpack_target(self, position, target):
        item = self.mark(Item(position), target.token)
        if isinstance(target, Variable):
            node = ExpressionStatement(item, True) if target.name == "_" else Assign(target.name, item)
        elif isinstance(target, (Index, Member)):
            node = (SetIndex if isinstance(target, Index) else SetField)(target, item)
        else:
            raise SourceError("atribuição exige variável, índice ou campo", target.token)
        return self.mark(node, target.token)

    def expression_statement(self):
        value = self.expression()
        operator = self.current.value
        if operator == "=" and isinstance(value, ListLiteral) and value.items:
            targets = [self.unpack_target(position, target) for position, target in enumerate(value.items)]
            self.advance()
            return Unpack(self.expression(), targets)
        if operator == "=" and isinstance(value, Call) and is_tuple(value.name):
            targets = [self.unpack_target(position, target) for position, target in enumerate(value.args)]
            self.advance()
            return Unpack(self.expression(), targets, structure=value.name)
        if operator not in ASSIGNMENTS:
            return ExpressionStatement(value)
        # A plain assignment to a name was already parsed; here the name is between parentheses.
        if not isinstance(value, (Index, Member) if operator == "=" else (Variable, Index, Member)):
            self.error("atribuição exige variável, índice ou campo")
        self.advance()
        if operator != "=":
            return Update(value, operator[:-1], self.expression())
        return (SetIndex if isinstance(value, Index) else SetField)(value, self.expression())

    def try_statement(self):
        self.separators()
        body = self.block()
        saved = self.index
        self.separators()
        name, handler = None, []
        if self.accept("catch"):
            if self.current.value == "{":
                self.error("dê um nome ao erro, como em catch erro { ... }")
            name = self.identifier()
            self.separators()
            handler = self.block()
        elif self.current.value == "finally":
            self.index = saved
        else:
            self.error("try exige catch ou finally")
        node = Try(body, name and name.value, handler, self.optional_block("finally"))
        node.name_token = name
        return node

    def return_statement(self):
        ends = self.current.kind in ("NEWLINE", "EOF") or self.current.value in (";", "}")
        return Return(None if ends else self.expression())

    def subject(self):
        """Parse the expression before a block."""
        outer, self.header = self.header, True
        value = self.expression()
        self.header = outer
        return value

    def if_statement(self):
        if self.accept("let"):
            return self.matching_block(self.previous, self.alternative)
        condition = self.subject()
        self.separators()
        return If(condition, self.block(), self.alternative())

    def matching_block(self, token, parse_otherwise):
        """Parse the rest of if let or while let as a match with one case and what runs when it does not fit."""
        patterns = self.case_patterns()
        self.expect("=")
        value = self.subject()
        self.separators()
        fits = self.mark(Case(patterns, self.block()), token)
        end = self.previous
        otherwise = parse_otherwise()
        complete = isinstance(otherwise, Block)
        node = Match(value, [fits, self.mark(Case([], otherwise if complete else Block([], end, end)), token)])
        node.lacks_else = not complete
        return self.mark(node, token)

    def alternative(self):
        """Parse else, which may be followed by a block or directly by another if."""
        saved = self.index
        self.separators()
        if self.current.value != "else" or self.tokens[self.index + 1].value != "if":
            self.index = saved
            return self.optional_block("else")
        self.advance()
        start = self.current
        return Block([self.statement()], start, self.previous)

    def starts_statement(self):
        """Tell the statement from an anonymous function and from a variable or function with the name match, enum, type or test."""
        following = self.tokens[self.index + 1]
        if self.current.value == "fn":
            return following.value != "(" or not self.depth
        if self.current.value in ("enum", "type"):
            return following.kind == "NAME" and following.value not in KEYWORDS
        if self.current.value == "test":
            return following.kind in ("STRING", "OPEN")
        return self.current.value != "match" or self.starts_match(following)

    def starts_match(self, following):
        if following.value == "[":
            return self.finds_block()
        if following.value != "(":
            return (following.kind in ("NAME", "NUMBER", "STRING", "OPEN") and following.value not in ("and", "or", "in")
                    or following.value in ("-", "~"))
        if self.finds_block():
            return True
        after = self.tokens[self.end_of_brackets(self.index + 1)]
        return after.kind not in ("NEWLINE", "EOF") and after.value not in (";", "}", "=", "[", ".", "?")

    def starts_match_value(self):
        """Tell a match used as a value from a variable or function with that name.

        In if match(x) { the block belongs to the if, so there a match needs a subject without brackets.
        """
        following = self.tokens[self.index + 1]
        if following.value in ("(", "["):
            return not self.header and self.finds_block()
        return following.value != "-" and self.starts_match(following)

    def finds_block(self):
        """Tell whether a block follows the expression after the current token."""
        index = self.index + 1
        while True:
            token, previous = self.tokens[index], self.tokens[index - 1]
            if token.kind == "NEWLINE":
                following = index
                while self.tokens[following].kind == "NEWLINE":
                    following += 1
                return self.tokens[following].value == "{"
            if token.kind == "EOF" or token.value in (";", ",", ":", ")", "]", "}") or token.value in ASSIGNMENTS:
                return False
            if token.value == "{":
                # After an operator the brace opens a dictionary.
                ends_value = previous.kind != "OP" or previous.value in (")", "]", "}", "?")
                if ends_value and previous.value not in ("and", "or", "in", "not"):
                    return True
            index = self.end_of_brackets(index)

    def end_of_brackets(self, index):
        """Return the position after the token, or after the bracket or string that it opens."""
        depth = 0
        while self.tokens[index].kind != "EOF":
            token = self.tokens[index]
            index += 1
            if token.kind == "OPEN" or token.kind == "OP" and token.value in ("(", "[", "{"):
                depth += 1
            elif token.kind == "CLOSE" or token.kind == "OP" and token.value in (")", "]", "}"):
                depth -= 1
            if depth <= 0:
                break
        return index

    def match_statement(self):
        token = self.previous
        value = self.subject()
        self.separators()
        self.expect("{")
        self.separators()
        cases = []
        while not self.accept("}"):
            start = self.current
            cases.append(self.mark(self.match_case(), start))
            self.separators()
        if not cases:
            raise SourceError("match exige ao menos um caso", token)
        for case in cases[:-1]:
            if not case.patterns:
                raise SourceError("else deve ser o último caso", case.token)
        return Match(value, cases)

    def case_patterns(self):
        patterns = [self.case_pattern()]
        while self.accept(","):
            patterns.append(self.case_pattern())
        return patterns

    def match_case(self):
        patterns, guard = [], None
        if self.accept("else"):
            if self.current.value == "if":
                self.error("else não aceita condição; use um if dentro do bloco")
        else:
            patterns = self.case_patterns()
            if self.accept("if"):
                guard = self.subject()
        self.separators()
        return Case(patterns, self.block(), guard)

    def case_pattern(self, inside=False):
        """Parse one of the values that a case accepts, which may be inside another."""
        token = self.current
        if token.kind in ("NUMBER", "STRING") or token.value in ("-", "true", "false"):
            return self.mark(self.constant_pattern(), token)
        if self.accept("("):
            parts = self.items(")", lambda: self.case_pattern(True))
            name = self.tuple_of(len(parts), token)
            node = Shape(name, parts, structure=name)
            node.member_token = None
            return self.mark(node, token)
        if token.kind != "NAME" or token.value in KEYWORDS:
            self.error("esperado caso: Some(nome), Nothing, Ok(nome), Err(nome), variante de enum, estrutura, constante ou else")
        name, member = self.name(), None
        if name in VARIANTS:
            return self.mark(Shape(name, self.variant_part(name)), token)
        if self.accept("."):
            member = self.identifier()
            if self.current.value != "(":
                raise SourceError(f"escreva só o nome da variante, sem {name}.", member)
            name = f"{name}.{member.value}"
        if name == "_" and not inside:
            raise SourceError("use else para aceitar os outros valores", token)
        parts = (self.items(")", lambda: self.case_pattern(True)) or None) if self.accept("(") else None
        node = Shape(name, parts, capture=inside and parts is None and self.previous is token, structure=name)
        node.member_token = member
        return self.mark(node, token)

    def variant_part(self, name):
        """Parse what is inside Some, Ok or Err. Nothing may have empty parentheses."""
        if name == "Nothing":
            if self.accept("("):
                self.close(")", self.open())
            return None
        self.expect("(")
        outer = self.open()
        part = self.case_pattern(True)
        self.close(")", outer)
        return [part]

    def constant_pattern(self):
        low = self.match_value()
        if not self.accept(".."):
            return Constant(low)
        token = self.current
        high = self.match_value()
        if type(low.value) is not int or type(high.value) is not int:
            raise SourceError("uma faixa como 1..5 exige dois valores int", token)
        if low.value > high.value:
            raise SourceError(f"a faixa {low.value}..{high.value} está vazia; o menor valor vem primeiro", token)
        return Constant(low, high)

    def match_value(self):
        token = self.current
        return literal(self.factor(), token)

    def for_statement(self, label=None):
        def body():
            self.separators()
            return self.loop_body(label, self.block)
        return self.for_loop(self.subject, body)

    def clause(self, item, value, start):
        """Parse the rest of [value for ... if ...] or {item: value for ...} as the statements that collect the values."""
        token = self.current

        def inner():
            return Clause([self.clause(item, value, start)], start, self.current)
        if self.accept("for"):
            node = self.for_loop(self.expression, inner)
        elif self.accept("if"):
            node = If(self.expression(), inner(), [])
        else:
            node, token = Collect(item, value), value.token
        return self.mark(node, token)

    def for_loop(self, parse_iterable, parse_body):
        names, variables, apart, seen = [], [], [], set()
        for hidden in (ELEMENT, PAIR):
            start = self.current
            parts, structure = self.pattern()
            if parts:
                # The body starts by taking apart what the loop gives, as let [a, b] does.
                apart.append((self.mark(Variable(hidden), start), parts, structure))
                variables.append(hidden)
            else:
                names.append(self.identifier())
                variables.append(names[-1].value)
            for name in parts or names[-1:]:
                if name.value in seen:
                    raise SourceError(f"nome repetido no for: {name.value}", name)
                if name.value != "_" or not parts:
                    seen.add(name.value)
            if hidden == PAIR or not self.accept(","):
                break
        self.expect("in")
        iterable = parse_iterable()
        body = parse_body()
        body[:0] = [self.mark(Unpack(value, self.declared_targets(parts), structure=structure), value.token)
                    for value, parts, structure in apart]
        node = For(variables[0], iterable, body, variables[1] if len(variables) == 2 else None)
        node.name_tokens = names
        return node

    def while_statement(self, label=None):
        token = self.previous
        if self.accept("let"):
            # The loop leaves in the case that accepts the other values.
            leave = Block([self.mark(Break(), token)], token, token)
            loop = self.loop_body(label, lambda: self.matching_block(self.previous, lambda: leave))
            return While(self.mark(Literal(True), token), Block([loop], loop.cases[0].body.start, self.previous))
        condition = self.subject()
        self.separators()
        return While(condition, self.loop_body(label, self.block))

    def break_statement(self):
        return self.loop_exit(Break)

    def continue_statement(self):
        return self.loop_exit(Continue)

    def print_statement(self):
        self.expect("(")
        outer = self.open()
        value = self.expression()
        if self.accept(",") and self.current.value != ")":
            self.error('esperado um só valor em print; para juntar vários, use $"{a} {b}"')
        self.close(")", outer)
        return Print(value)


STATEMENTS = {
    "extern": Parser.extern_statement,
    "import": Parser.import_statement,
    "struct": Parser.struct_statement,
    "enum": Parser.enum_statement,
    "type": Parser.type_statement,
    "fn": Parser.function_statement,
    "test": Parser.test_statement,
    "try": Parser.try_statement,
    "return": Parser.return_statement,
    "if": Parser.if_statement,
    "match": Parser.match_statement,
    "for": Parser.for_statement,
    "while": Parser.while_statement,
    "break": Parser.break_statement,
    "continue": Parser.continue_statement,
    "print": Parser.print_statement,
}
