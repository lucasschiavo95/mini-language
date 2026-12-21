"""Coordinate C backend generation and specialization."""
from copy import deepcopy
from dataclasses import fields as dataclass_fields, is_dataclass

from mini_runtime.frontend.parser import Assign, Function, Extern, Struct
from mini_runtime.semantics.checker import Checker, Scope
from mini_runtime.semantics.typesystem import bind_type, substitute
from mini_runtime.tooling.native_build import build
from mini_runtime.tooling.native_clone import CloneHelpers
from mini_runtime.tooling.native_equality import EqualityHelpers
from mini_runtime.tooling.native_expr import NativeExpressions
from mini_runtime.tooling.native_runtime import PRELUDE, FFI_PRELUDE
from mini_runtime.tooling.native_statements import NativeStatements
from mini_runtime.tooling.native_types import c_string, ctype, member_field, unbox, box


class NativeEmitter(NativeExpressions, NativeStatements):
    def __init__(self, nodes):
        self.checker = Checker()
        self.checker.check(nodes)
        self.nodes = nodes
        self.functions = {name: f"fn_{i}" for i, (name, fn) in enumerate(self.checker.functions.items())
                          if not fn.type_params}
        self.pending = [(self.functions[name], fn) for name, fn in self.checker.functions.items()
                        if name in self.functions]
        self.specializations = {}
        self.globals = {name: (f"g_{i}", f"init_{i}")
                        for i, name in enumerate(self.checker.global_scope.types)}
        self.lines = []
        self.counter = 0
        self.indent = 0
        self.cleanups = []
        self.loop_depth = 0
        self.loop_resources = []
        self.text_temporaries = None
        self.global_slots = {symbol: i for i, (symbol, _) in enumerate(
            pair for name, pair in self.globals.items()
            if self.checker.global_scope.types[name] not in ("int", "float", "bool"))}
        self.root_slots = {}
        self.root_header = None
        self.equality = EqualityHelpers(self.checker.structs, ctype, unbox)
        self.clones = CloneHelpers(ctype, box, unbox)

    def specialize(self, name, arg_types):
        fn = self.checker.functions[name]
        bindings = {}
        for actual, (_, expected) in zip(arg_types, fn.params):
            if not bind_type(actual, expected, fn.type_params, bindings):
                raise ValueError(f"Tipos incompatíveis em {name}")
        for param in fn.type_params:
            if param not in bindings or "?" in bindings[param]:
                raise ValueError(f"Tipo genérico não inferido em {name}: {param}")
        key = (name, tuple(sorted(bindings.items())))
        if key not in self.specializations:
            cname = f"spec_{len(self.specializations)}"
            self.specializations[key] = cname
            concrete = deepcopy(fn)
            concrete.params = [(p, substitute(t, bindings)) for p, t in fn.params]
            concrete.result_type = substitute(fn.result_type, bindings)
            concrete.type_params = []

            def rewrite(value):
                if isinstance(value, Assign):
                    value.type_name = substitute(value.type_name, bindings)
                if isinstance(value, (list, tuple)):
                    for item in value:
                        rewrite(item)
                elif is_dataclass(value):
                    for field in dataclass_fields(value):
                        rewrite(getattr(value, field.name))
            rewrite(concrete.body)
            self.pending.append((cname, concrete))
        return self.specializations[key]

    def begin_roots(self):
        self.root_slots = {}
        self.root_header = len(self.lines)
        self.line("/* root frame */")

    def end_roots(self):
        size = max(1, len(self.root_slots))
        indent = "    " * self.indent
        self.lines[self.root_header] = (indent + f"void * volatile root_slots[{size}] = {{0}}; "
            f"MiniRoots root_frame = {{mini_roots, root_slots, {len(self.root_slots)}}}; mini_roots = &root_frame;")

    def root_pointer(self, name, kind):
        if kind in ("int", "float", "bool"):
            return
        if name in self.global_slots:
            self.line(f"global_roots[{self.global_slots[name]}] = (void *){name};")
        else:
            slot = self.root_slots.setdefault(name, len(self.root_slots))
            self.line(f"root_slots[{slot}] = (void *){name};")

    def line(self, text):
        self.lines.append("    " * self.indent + text)

    def temp(self, kind, expression):
        name = f"t_{self.counter}"
        self.counter += 1
        self.line(f"{ctype(kind)} volatile {name} = {expression};")
        self.root_pointer(name, kind)
        return name

    def finalizers(self, loop_exit=False):
        saved = self.cleanups
        try:
            for i in range(len(saved) - 1, -1, -1):
                frame, final, scope, symbols, depth = saved[i]
                if loop_exit and depth < self.loop_depth:
                    break
                self.cleanups = saved[:i]
                self.line(f"mini_handler = {frame}.prev;")
                self.statements(final, Scope(scope), symbols.copy())
        finally:
            self.cleanups = saved

    def emit(self):
        self.line(PRELUDE)
        self.line(f"static void *global_roots[{max(1, len(self.global_slots))}] = {{0}};")
        if any(isinstance(fn, Extern) for fn in self.checker.functions.values()):
            self.line(FFI_PRELUDE)
        for name in self.checker.structs:
            self.line(f"typedef struct mini_{name} mini_{name};")
        for name, fields in self.checker.structs.items():
            self.line(f"struct mini_{name} {{")
            for field, kind in fields.items():
                self.line(f"    {ctype(kind)} f_{field};")
            self.line("};")
            params = ", ".join(f"{ctype(t)} p_{i}" for i, t in enumerate(fields.values())) or "void"
            self.line(f"static mini_{name} *new_{name}({params}) {{")
            self.line(f"    mini_{name} *v = mini_alloc(sizeof(*v));")
            for i, field in enumerate(fields):
                self.line(f"    v->f_{field} = p_{i};")
            self.line("    return v; }")
        equality_at = len(self.lines)
        for name, (symbol, flag) in self.globals.items():
            self.line(f"static {ctype(self.checker.global_scope.types[name])} {symbol};")
            self.line(f"static bool {flag} = false;")
        main_start = len(self.lines)
        self.line("int main(void) {")
        self.indent += 1
        self.begin_roots()
        self.line(f"mini_globals = global_roots; mini_global_count = {len(self.global_slots)};")
        self.statements([n for n in self.nodes if not isinstance(n, (Function, Struct, Extern))], Scope(), {}, main=True)
        self.line("mini_roots = root_frame.prev;")
        self.line("return 0;")
        self.end_roots()
        self.indent -= 1
        self.line("}")
        main_lines = self.lines[main_start:]
        del self.lines[main_start:]
        prototypes_at = len(self.lines)
        index = 0
        while index < len(self.pending):
            name, fn = self.pending[index]
            index += 1
            params = ", ".join(f"{ctype(t)} volatile p_{i}" for i, (_, t) in enumerate(fn.params)) or "void"
            self.line(f"static {ctype(fn.result_type)} {name}({params}) {{")
            self.indent += 1
            if isinstance(fn, Extern):
                types = ", ".join(ctype(t) for _, t in fn.params) or "void"
                args = ", ".join(f"p_{i}" for i in range(len(fn.params)))
                self.line(f"typedef {ctype(fn.result_type)} (*fn_type)({types});")
                self.line("static fn_type function = NULL;")
                self.line(f"if (!function) {{ union {{ void *p; fn_type f; }} u; u.p = mini_symbol({c_string(fn.library)}, {c_string(fn.symbol)}); function = u.f; }}")
                if fn.result_type == "string":
                    self.line(f'const char *result = function({args}); if (!result) fail("null string"); return text_copy(result);')
                elif fn.result_type == "float":
                    self.line(f"return checked_f(function({args}));")
                else:
                    self.line(f"return function({args});")
                self.indent -= 1
                self.line("}")
                continue
            self.begin_roots()
            for i, (_, kind) in enumerate(fn.params):
                self.root_pointer(f"p_{i}", kind)
            self.line("mini_collect();")
            scope = Scope(self.checker.global_scope)
            scope.types.update(fn.params)
            symbols = self.globals.copy()
            symbols.update({p: (f"p_{i}", None) for i, (p, _) in enumerate(fn.params)})
            self.checker.return_type = fn.result_type
            self.statements(fn.body, scope, symbols)
            self.checker.return_type = None
            self.line("mini_roots = root_frame.prev;")
            self.end_roots()
            self.indent -= 1
            self.line("}")
        prototypes = []
        for name, fn in self.pending:
            params = ", ".join(ctype(t) for _, t in fn.params) or "void"
            prototypes.append(f"static {ctype(fn.result_type)} {name}({params});")
        self.lines[prototypes_at:prototypes_at] = prototypes
        self.lines.extend(main_lines)
        self.lines[equality_at:equality_at] = self.equality.emit() + self.clones.emit()
        return "\n".join(self.lines) + "\n"


def emit_c(nodes):
    return NativeEmitter(nodes).emit()
