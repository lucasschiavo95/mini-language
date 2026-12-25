"""Statement emission for the C backend."""
from contextlib import contextmanager
from dataclasses import dataclass, field

from mini_runtime.frontend.ast_nodes import Break, Call, CallValue
from mini_runtime.frontend.lowering import BLOCK_VALUE, COLLECTED, ITEM, branches, subject, update
from mini_runtime.native.types import box, ctype, key_field, member_field, unbox
from mini_runtime.semantics.checker import Scope
from mini_runtime.semantics.typesystem import collection, split_type


@dataclass(eq=False)
class Loop:
    copies: list  # The lists that whoever leaves the loop early has to discard.
    labels: dict = field(default_factory=dict)  # Where a goto continues, for the exits that need one.


PRINTERS = {
    "int": 'printf("%" PRId64 "\\n", {0});',
    "string": "puts({0});",
    "float": "print_float({0});",
    "bool": 'puts({0} ? "true" : "false");',
}


class NativeStatements:
    def statements(self, nodes, scope, symbols):
        for node in nodes:
            with self.at(node.token):
                self.visit_node("emit_", node, scope, symbols)

    def nested(self, nodes, scope, symbols):
        """Emit statements in a new lexical scope."""
        self.statements(nodes, Scope(scope), symbols.copy())

    def emit_ExpressionStatement(self, node, scope, symbols):
        call = node.value
        if isinstance(call, (Call, CallValue)) and self.checker.call_type(call, scope) is None:
            self.line(f"{self.value_call(call, scope, symbols) or self.function_call(call, scope, symbols)};")
        else:
            self.expr(call, scope, symbols)

    def emit_Update(self, node, scope, symbols):
        nodes = update(node)
        if len(nodes) == 1:
            self.statements(nodes, scope, symbols)
        else:
            with self.braces("{"):
                self.nested(nodes, scope, symbols)

    def emit_Unpack(self, node, scope, symbols):
        kind = node.type_name or self.kind(node.value, scope)
        value = self.expr(node.value, scope, symbols)
        if node.structure:
            items = [(item, self.read_field(kind, item, f"{value}->f_{name}")) for name, item in self.checker.fields_of(kind).items()]
        else:
            item = collection(kind)[1][0]
            items = [(item, unbox(item, f"{value}->items[{position}]")) for position in range(len(node.targets))]
            self.line(f"check_size({value}, {len(node.targets)});")
        # A target may change the list, so every element is read first.
        for position, (item, place) in enumerate(items):
            symbols[f"{ITEM}{position}"] = self.temp(item, place)
        for target, (item, _) in zip(node.targets, items):
            with scope.holding(ITEM, item):
                self.statements([target], scope, symbols)

    def emit_SetField(self, node, scope, symbols):
        record = self.expr(node.target.value, scope, symbols)
        value = self.expr(node.value, scope, symbols)
        owner = self.kind(node.target.value, scope)
        self.refuse_cycle(owner, record, value)
        self.line(f"{record}->f_{node.target.name} = {self.field_value(owner, self.kind(node.target, scope), value)};")

    def emit_SetIndex(self, node, scope, symbols):
        container = self.expr(node.target.value, scope, symbols)
        index = self.expr(node.target.index, scope, symbols)
        value = self.expr(node.value, scope, symbols)
        kind = self.kind(node.target.value, scope)
        self.refuse_cycle(kind, container, value)
        base, types = split_type(kind)
        if base == "dict":
            self.line(f"dict_put({container}, '{key_field(types[0])}', {box(types[0], index)}, {box(types[1], value)});")
        else:
            field = member_field(self.kind(node.value, scope))
            self.line(f"{container}->items[list_index({container}, {index})].{field} = {value};")

    def refuse_cycle(self, kind, container, value):
        """Fail if a new element or field holds its own container, which only recursive structures allow."""
        reached, pending = set(), [kind]
        while pending:
            for inner in self.checker.held_types(pending.pop()):
                if inner == kind:
                    self.line(f'if (mini_holds({value}, {container})) fail("Coleções cíclicas não são permitidas");')
                    return
                if inner not in reached:
                    reached.add(inner)
                    pending.append(inner)

    def emit_Assign(self, node, scope, symbols):
        kind = node.type_name or self.kind(node.value, scope)
        value = self.expr(node.value, scope, symbols)
        if node.declared:
            scope.types[node.name] = kind
            if scope is self.main_scope:
                symbols[node.name] = self.globals[node.name]
            else:
                name = self.unique("v")
                self.line(f"{ctype(kind)} volatile {name};")
                symbols[node.name] = (name, None)
        name, flag = symbols[node.name]
        self.line(f"{name} = {value};")
        self.root_pointer(name, kind)
        if flag:
            self.line(f"{flag} = true;")

    def emit_Print(self, node, scope, symbols):
        kind = self.kind(node.value, scope)
        self.text_temporaries = [] if kind == "string" and self.pure_text(node.value, scope) else None
        value = self.expr(node.value, scope, symbols)
        if kind in PRINTERS:
            self.line(PRINTERS[kind].format(value))
        else:
            self.display(kind, value)
            self.line("putchar('\\n');")
        for temporary in reversed(self.text_temporaries or []):
            self.line(f"mini_free((void *){temporary});")
        self.text_temporaries = None

    def emit_If(self, node, scope, symbols):
        condition = self.expr(node.condition, scope, symbols)
        with self.braces(f"if ({condition}) {{", "} else {"):
            self.nested(node.body, scope, symbols)
        with self.braces():
            self.nested(node.otherwise, scope, symbols)

    def emit_BlockValue(self, node, scope, symbols):
        if self.checker.ends_program(node.value, scope):
            self.emit_ExpressionStatement(node, scope, symbols)
            return
        self.line(f"{symbols[BLOCK_VALUE]} = {self.expr(node.value, scope, symbols)};")

    def emit_Collect(self, node, scope, symbols):
        result, types = symbols[COLLECTED]
        key = node.key and box(types[0], self.expr(node.key, scope, symbols))
        value = box(types[-1], self.expr(node.value, scope, symbols))
        self.line(f"dict_put({result}, '{key_field(types[0])}', {key}, {value});" if key else f"list_append({result}, {value});")

    def emit_Match(self, node, scope, symbols):
        inner, symbols = Scope(scope), symbols.copy()
        end = self.unique("match_end")
        with self.braces("{"):
            self.statements([subject(node)], inner, symbols)
            for condition, names, guard, body in branches(node):
                test = "{" if condition is None else f"if ({self.expr(condition, inner, symbols)}) {{"
                with self.braces(test):
                    own, own_symbols = Scope(inner), symbols.copy()
                    self.statements(names, own, own_symbols)
                    with self.braces("{" if guard is None else f"if ({self.expr(guard, own, own_symbols)}) {{"):
                        self.statements(body, own, own_symbols)
                        if condition is not None or guard is not None:
                            self.line(f"goto {end};")
        self.line(f"{end}: ;")

    def emit_Try(self, node, scope, symbols):
        """Emit phases 0 (body), 1 (handler), 2 (completed) and 3 (failed)."""
        ident = self.counter
        self.counter += 1
        frame, phase, error, place = f"h_{ident}", f"phase_{ident}", f"error_{ident}", f"place_{ident}"
        with self.braces("{"):
            self.line(f"MiniHandler {frame}; {frame}.prev = mini_handler; {frame}.scratch_mark = mini_scratch_mark(); "
                      f"{frame}.roots = mini_roots; mini_handler = &{frame};")
            self.line(f"volatile int {phase} = 0; const char * volatile {error} = NULL, * volatile {place} = NULL;")
            with self.braces(f"if (setjmp({frame}.env) != 0) {{"):
                self.line(f"if ({phase} == 0 && mini_error) {phase} = 1; else {phase} = 3;" if node.name else f"{phase} = 3;")
            self.cleanups.append((frame, node.final, scope, symbols.copy(), self.loops))
            with self.braces(f"if ({phase} == 0) {{"):
                self.nested(node.body, scope, symbols)
                self.line(f"{phase} = 2;")
            if node.name:
                with self.braces(f"if ({phase} == 1) {{"):
                    self.catch_body(node, f"caught_{ident}", scope, symbols)
                    self.line(f"{phase} = 2;")
            self.cleanups.pop()
            self.line(f"if ({phase} == 3) {{ {error} = mini_error; {place} = mini_error_place; }}")
            self.root_pointer(error, "string")
            self.line(f"mini_handler = {frame}.prev;")
            self.nested(node.final, scope, symbols)
            self.line(f"if ({phase} == 3) mini_raise({place}, {error});")

    def catch_body(self, node, name, scope, symbols):
        self.line(f"const char * volatile {name} = mini_error;")
        self.root_pointer(name, "string")
        self.with_names(node.handler, scope, symbols, {node.name: ("string", name)})

    def with_names(self, nodes, scope, symbols, names):
        """Emit statements in a scope that declares more names, given as {name: (type, C name)}."""
        inner = Scope(scope)
        inner.types.update({name: kind for name, (kind, _) in names.items()})
        self.statements(nodes, inner, {**symbols, **{name: (symbol, None) for name, (_, symbol) in names.items()}})

    def emit_For(self, node, scope, symbols):
        call = node.iterable
        if (isinstance(call, Call) and call.name == "range" and len(call.args) < 3 and not node.value_name
                and not self.checker.called_variable(call, scope)):
            self.range_loop(node, scope, symbols)
        else:
            self.collection_loop(node, scope, symbols)

    def collection_loop(self, node, scope, symbols):
        iterable = self.kind(node.iterable, scope)
        source = self.expr(node.iterable, scope, symbols)
        base, types = collection(iterable)
        kind = "string" if base == "string" else types[0]
        first, second = self.checker.pair_types(node, iterable) if node.value_name else (kind, None)
        copy = {"string": "text_chars", "dict": "dict_keys", "set": "dict_keys", "list": "list_copy"}[base]
        items = self.temp(f"list[{kind}]", f"{copy}({source})")
        copies, index = [items], self.unique("idx")
        item = unbox(kind, f"{items}->items[{index}]")
        names = {node.name: (kind, item)}
        if second and base == "dict":
            copies.append(self.temp(f"list[{second}]", f"dict_values({source})"))
            names[node.value_name] = second, unbox(second, f"{copies[1]}->items[{index}]")
        elif second:
            names = {node.name: (first, f"(int64_t){index}"), node.value_name: (second, item)}
        with self.braces(f"for (size_t {index} = 0; {index} < {items}->len; ++{index}) {{"):
            self.line("mini_collect();")
            names = {name: (kind, self.temp(kind, value)) for name, (kind, value) in names.items()}
            with self.loop(copies) as loop:
                self.with_names(node.body, scope, symbols, names)
        self.loop_end(loop)
        for copied in reversed(copies):
            self.line(f"list_discard({copied});")

    def range_loop(self, node, scope, symbols):
        bounds = [self.expr(arg, scope, symbols) for arg in node.iterable.args]
        start, end = bounds if len(bounds) == 2 else ("INT64_C(0)", *bounds)
        with self.at(node.iterable.token):
            self.line(f'if ({end} > {start} && (uint64_t){end} - (uint64_t){start} > UINT64_C(100000)) fail("range excede 100000 elementos");')
        name = self.unique("v")
        with self.braces(f"for (volatile int64_t {name} = {start}; {name} < {end}; {name} = add_i({name}, 1)) {{"):
            self.line("mini_collect();")
            with self.loop() as loop:
                self.with_names(node.body, scope, symbols, {node.name: ("int", name)})
        self.loop_end(loop)

    @contextmanager
    def loop(self, copies=()):
        """Emit the body of a loop, which ends where a continue from an inner loop goes."""
        loops, loop = self.loops, Loop(copies)
        self.loops = [*loops, loop]
        self.open_loops.append(loop)
        yield loop
        self.open_loops.pop()
        self.loops = loops
        if "continue" in loop.labels:
            self.line(f"{loop.labels['continue']}: ;")

    def loop_end(self, loop):
        if "break" in loop.labels:
            self.line(f"{loop.labels['break']}: ;")

    def emit_While(self, node, scope, symbols):
        with self.braces("while (true) {"):
            self.line("mini_collect();")
            condition = self.expr(node.condition, scope, symbols)
            self.line(f"if (!{condition}) break;")
            with self.loop() as loop:
                self.nested(node.body, scope, symbols)
        self.loop_end(loop)

    def emit_Break(self, node, scope, symbols):
        loop = self.loops[-1 - node.levels]
        self.finalizers(loop)
        word = "break" if isinstance(node, Break) else "continue"
        if loop is self.open_loops[-1]:
            self.line(f"{word};")
            return
        self.discard_copies(self.open_loops[self.open_loops.index(loop) + 1:])
        self.line(f"goto {loop.labels.setdefault(word, self.unique(f'after_{word}'))};")

    emit_Continue = emit_Break

    def emit_Return(self, node, scope, symbols):
        self.leave_function("" if node.value is None else self.expr(node.value, scope, symbols))

    def discard_copies(self, loops):
        for copied in reversed([name for loop in loops for name in loop.copies]):
            self.line(f"list_discard({copied});")

    def leave_function(self, value):
        self.finalizers()
        self.discard_copies(self.open_loops)
        self.line("mini_roots = root_frame.prev;")
        self.line(f"return {value};")
