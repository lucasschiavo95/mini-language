"""Regular expressions whose time grows with the text, never exponentially.

A pattern becomes a small program. The matcher follows every alternative at the
same time, one character after another, in the order a backtracking engine would
try them. The first alternative that matches wins, as in most languages.
"""
from functools import lru_cache

MAX_PATTERN = 1000  # Characters of a pattern and instructions of its program.
MAX_GROUPS = 50
MAX_DEPTH = 50
MATCH, START, END, EDGE, INSIDE = "match", "^", "$", "b", "B"
CONTROLS = {"n": "\n", "t": "\t", "r": "\r"}
TOO_LARGE = "Expressão regular grande demais; diminua as repetições"


def is_word(char):
    return char.isalnum() or char == "_"


CLASSES = {"d": lambda char: "0" <= char <= "9", "w": is_word, "s": str.isspace}


class CharacterSet(dict):
    """Tell which characters an instruction accepts and remember the answers."""

    def __init__(self, ranges=(), tests=(), negated=False):
        self.ranges, self.tests, self.negated = ranges, tests, negated

    def __missing__(self, char):
        found = any(low <= char <= high for low, high in self.ranges) or any(test(char) for test in self.tests)
        found = bool(found) != self.negated
        if len(self) < 4096:
            self[char] = found
        return found


def named_class(letter):
    test = CLASSES[letter.lower()]
    return (lambda char: not test(char)) if letter.isupper() else test


class PatternError(ValueError):
    pass


class PatternParser:
    """Read a pattern into nested tuples: (kind, ...)."""

    def __init__(self, pattern):
        self.pattern, self.index, self.groups, self.depth = pattern, 0, 0, 0

    def error(self, message, index=None):
        raise PatternError(f"Expressão regular inválida na posição {(self.index if index is None else index) + 1}: {message}")

    @property
    def current(self):
        return self.pattern[self.index:self.index + 1]

    def accept(self, text):
        found = self.pattern.startswith(text, self.index)
        self.index += len(text) if found else 0
        return found

    def parse(self):
        if len(self.pattern) > MAX_PATTERN:
            raise PatternError(f"Expressão regular com mais de {MAX_PATTERN} caracteres")
        node = self.alternatives()
        if self.current:
            self.error("')' sem '('")
        return node

    def alternatives(self):
        options = [self.sequence()]
        while self.accept("|"):
            options.append(self.sequence())
        return options[0] if len(options) == 1 else ("options", options)

    def sequence(self):
        items = []
        while self.current and self.current not in "|)":
            items.append(self.repeated(self.atom()))
        return "sequence", items

    def repeated(self, node):
        start = self.index
        if self.accept("*"):
            low, high = 0, None
        elif self.accept("+"):
            low, high = 1, None
        elif self.accept("?"):
            low, high = 0, 1
        elif self.accept("{"):
            low = high = self.number()
            if self.accept(","):
                high = None if self.current == "}" else self.number()
            if not self.accept("}"):
                self.error("esperado '}'")
            if high is not None and high < low:
                self.error("o máximo de repetições é menor que o mínimo", start)
        else:
            return node
        if node[0] == "check":
            self.error("não há o que repetir", start)
        lazy = self.accept("?")
        if self.current and self.current in "*+?{":
            self.error("repetição de uma repetição; use (?:...)")
        return "repeat", node, low, high, lazy

    def number(self):
        start = self.index
        while self.current and self.current in "0123456789":
            self.index += 1
        digits = self.pattern[start:self.index]
        if not digits:
            self.error("esperada a quantidade de repetições; para o texto '{', use \\\\{")
        if len(digits) > 4 or int(digits) > MAX_PATTERN:
            self.error(f"mais de {MAX_PATTERN} repetições", start)
        return int(digits)

    def atom(self):
        start, char = self.index, self.current
        self.index += 1
        if char == "(":
            return self.group(start)
        if char == "[":
            return self.character_set(start)
        if char == ".":
            return "char", CharacterSet([("\n", "\n")], negated=True)
        if char in (START, END):
            return "check", char
        if char == "\b":
            self.error("a string trocou \\b por outro caractere; para o limite de uma palavra, escreva \\\\b", start)
        if char in "*+?":
            self.error("não há o que repetir", start)
        if char == "{":
            self.error("para o texto '{', use \\\\{", start)
        if char != "\\":
            return "char", CharacterSet([(char, char)])
        if self.current in (EDGE, INSIDE) and self.current:
            self.index += 1
            return "check", self.pattern[self.index - 1]
        value = self.escape(start)
        return "char", CharacterSet([(value, value)]) if type(value) is str else CharacterSet(tests=[value])

    def escape(self, start):
        """Return the character after a backslash, or the test of a class such as \\d."""
        char = self.current
        self.index += 1
        if char and char.lower() in CLASSES:
            return named_class(char)
        if char in CONTROLS:
            return CONTROLS[char]
        if not char:
            self.error("falta o caractere depois de '\\'", start)
        if char.isalnum():
            self.error("referência a um grupo não é aceita" if char.isdigit() else f"escape desconhecido: \\{char}", start)
        return char

    def group(self, start):
        number = None
        if self.accept("?"):
            if not self.accept(":"):
                self.error("esperado (?:...); outras formas de (? não são aceitas", start)
        else:
            self.groups += 1
            number = self.groups
            if number > MAX_GROUPS:
                self.error(f"mais de {MAX_GROUPS} grupos", start)
        self.depth += 1
        if self.depth > MAX_DEPTH:
            self.error("grupos demais uns dentro dos outros", start)
        node = self.alternatives()
        self.depth -= 1
        if not self.accept(")"):
            self.error("'(' sem ')'", start)
        return node if number is None else ("group", number, node)

    def character_set(self, start):
        negated = self.accept("^")
        ranges, tests, first = [], [], True
        while first or self.current != "]":
            if not self.current:
                self.error("'[' sem ']'", start)
            position, low = self.index, self.set_item(start)
            first = False
            if self.current == "-" and self.pattern[self.index + 1:self.index + 2] not in ("]", ""):
                self.index += 1
                high = self.set_item(start)
                if type(low) is not str or type(high) is not str or high < low:
                    self.error("intervalo inválido", position)
                ranges.append((low, high))
            elif type(low) is str:
                ranges.append((low, low))
            else:
                tests.append(low)
        self.index += 1
        return "char", CharacterSet(ranges, tests, negated)

    def set_item(self, start):
        char = self.current
        self.index += 1
        return self.escape(self.index - 1) if char == "\\" else char or self.error("'[' sem ']'", start)


class Pattern:
    """The program of a pattern.

    Each instruction is a CharacterSet, ("split", targets), ("save", slot),
    ("check", kind) or ("match",). Slots 2n and 2n + 1 hold where group n starts and ends.
    """

    def __init__(self, source):
        parser = PatternParser(source)
        node = parser.parse()
        self.groups = parser.groups
        self.program = []
        self.emitted = 0
        self.emit(("group", 0, node))
        self.add((MATCH,))
        self.first = self.first_characters()

    def add(self, instruction):
        if len(self.program) >= MAX_PATTERN * 2:
            raise PatternError(TOO_LARGE)
        self.program.append(instruction)
        return len(self.program) - 1

    def emit(self, node):
        kind, *parts = node
        # Repeating something empty adds no instruction, but it takes time.
        self.emitted += 1
        if self.emitted > MAX_PATTERN * 10:
            raise PatternError(TOO_LARGE)
        if kind == "char":
            self.add(parts[0])
        elif kind == "check":
            self.add(node)
        elif kind == "sequence":
            for item in parts[0]:
                self.emit(item)
        elif kind == "group":
            self.add(("save", 2 * parts[0]))
            self.emit(parts[1])
            self.add(("save", 2 * parts[0] + 1))
        elif kind == "options":
            self.emit_options(parts[0])
        else:
            self.emit_repeat(*parts)

    def emit_options(self, options):
        ends = []
        for option in options[:-1]:
            split = self.add(None)
            self.emit(option)
            ends.append(self.add(None))
            self.program[split] = ("split", (split + 1, len(self.program)))
        self.emit(options[-1])
        for end in ends:
            self.program[end] = ("split", (len(self.program),))

    def emit_repeat(self, node, low, high, lazy):
        for _ in range(low):
            self.emit(node)
        if high is None:
            split = self.add(None)
            self.emit(node)
            self.add(("split", (split,)))
            splits = [split]
        else:
            splits = []
            for _ in range(high - low):
                splits.append(self.add(None))
                self.emit(node)
        end = len(self.program)
        for split in splits:
            self.program[split] = ("split", (end, split + 1) if lazy else (split + 1, end))

    def first_characters(self):
        """Return the characters that can start a match, or None if it can be empty or depend on the position."""
        sets, seen, pending = [], set(), [0]
        while pending:
            at = pending.pop()
            if at in seen:
                continue
            seen.add(at)
            instruction = self.program[at]
            if type(instruction) is CharacterSet:
                sets.append(instruction.__getitem__)
            elif instruction[0] == "split":
                pending.extend(instruction[1])
            elif instruction[0] == "save":
                pending.append(at + 1)
            else:
                return None
        return CharacterSet(tests=sets)

    def search(self, text, position, spend):
        """Return the slots of the first match from the position, or None. Slots without a value are -1."""
        first, size = self.first, len(text)
        threads, best, empty = [], None, (-1,) * (2 * self.groups + 2)
        while True:
            if not threads and first is not None:
                start = position
                while position < size and not first[text[position]]:
                    position += 1
                spend((position - start) // 16)
                if position == size:
                    return None
            if best is None:
                threads.append((0, empty))
            threads, found = self.step(threads, text, position, spend)
            best = found or best
            if position == size or best is not None and not threads:
                return best
            position += 1

    def step(self, threads, text, position, spend):
        """Follow the threads, best first, up to the character at the position.

        Return the threads that accept it and the slots of a match found here, which
        ends the threads after it. Each instruction runs at most once.
        """
        program, seen, following = self.program, set(), []
        char = text[position] if position < len(text) else None
        pending = threads[::-1]
        while pending:
            at, slots = pending.pop()
            if at in seen:
                continue
            seen.add(at)
            instruction = program[at]
            if type(instruction) is CharacterSet:
                if char is not None and instruction[char]:
                    following.append((at + 1, slots))
                continue
            kind = instruction[0]
            if kind == "split":
                pending.extend([(target, slots) for target in reversed(instruction[1])])
            elif kind == "save":
                slot = instruction[1]
                pending.append((at + 1, (*slots[:slot], position, *slots[slot + 1:])))
            elif kind == MATCH:
                spend(len(seen))
                return following, slots
            elif holds(instruction[1], text, position):
                pending.append((at + 1, slots))
        spend(len(seen))
        return following, None

    def matches(self, text, spend):
        """Yield the slots of every match, from left to right and without overlap."""
        position = 0
        while position <= len(text):
            slots = self.search(text, position, spend)
            if slots is None:
                return
            yield slots
            position = slots[1] + (slots[0] == slots[1])


def holds(check, text, position):
    if check == START:
        return position == 0
    if check == END:
        return position == len(text)
    before = position > 0 and is_word(text[position - 1])
    after = position < len(text) and is_word(text[position])
    return (before != after) == (check == EDGE)


@lru_cache(maxsize=32)
def compile_pattern(source):
    return Pattern(source)
