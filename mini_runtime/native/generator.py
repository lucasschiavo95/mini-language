"""Coordinate C backend generation and specialization."""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import re

from mini_runtime.frontend.ast_nodes import DECLARATIONS, NODE_FIELDS, Assign, Extern, FunctionName, Lambda, NodeVisitor, Unpack
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.semantics.checker import Checker, Scope
from mini_runtime.semantics.typesystem import bind_type, split_type, substitute, type_variables
from mini_runtime.native.build import build  # noqa: F401 (part of this module's interface)
from mini_runtime.native.clone import CloneHelpers
from mini_runtime.native.builtins import OPTIONAL
from mini_runtime.native.equality import EqualityHelpers
from mini_runtime.native.expressions import NativeExpressions
from mini_runtime.native.functions import Closure, NativeFunctions, Reference, parameters, reference_object, signature
from mini_runtime.native.json_values import JsonHelpers, JsonReaders
from mini_runtime.native.runtime import PRELUDE, FFI_PRELUDE
from mini_runtime.native.runtime_case import SOURCE as CASE_SOURCE
from mini_runtime.native.runtime_dates import SOURCE as DATE_SOURCE
from mini_runtime.native.runtime_files import SOURCE as FILE_SOURCE
from mini_runtime.native.runtime_folders import SOURCE as FOLDER_SOURCE
from mini_runtime.native.runtime_json import SOURCE as JSON_SOURCE
from mini_runtime.native.runtime_process import SOURCE as PROCESS_SOURCE
from mini_runtime.native.runtime_program import SOURCE as PROGRAM_SOURCE
from mini_runtime.native.runtime_regex import SOURCE as REGEX_SOURCE
from mini_runtime.native.statements import NativeStatements
from mini_runtime.native.types import box, c_name, c_string, ctype, each_pending, unbox


# A generic function that calls itself with ever larger types would need endless copies.
MAX_SPECIALIZATIONS = 5000
MAX_TYPE_LENGTH = 1000


CALLED = re.compile(r"\w+(?=\()")
VOLATILE_NUMBER = re.compile(r"\b(int64_t|double|bool) volatile(?= \w+(?:;| =|,|\)))")
RECURSIVE = re.compile(r"\b(?:fn|show|mini_equal)_\d+\(|->code\)\(")  # Calls that may take all of the stack.


def failing_functions(source):
    """Return the names of the functions of a C source that may call fail, directly or through others."""
    bodies = dict(re.findall(r"^static [^\n(]*?(\w+)\([^\n]*\) \{(.*?)(?=^static|\Z)", source, re.MULTILINE | re.DOTALL))
    calls = {name: set(CALLED.findall(body)) for name, body in bodies.items()}
    found, size = {"fail", "fail_reported"}, 0
    while size < len(found):
        size = len(found)
        found |= {name for name, called in calls.items() if called & found}
    return found


FALLIBLE = failing_functions(PRELUDE + REGEX_SOURCE + CASE_SOURCE + DATE_SOURCE + FILE_SOURCE + FOLDER_SOURCE + JSON_SOURCE + PROCESS_SOURCE + PROGRAM_SOURCE)


def position(token):
    """Return the text that comes before an error, without the folder of the module."""
    return f"{Path(token.source).name + ': ' if token.source else ''}Linha {token.line}, coluna {token.col}: "


@contextmanager
def located(token):
    """Tell the position of what C cannot do."""
    try:
        yield
    except SourceError:
        raise
    except ValueError as error:
        raise SourceError(str(error), token) if token else error


def substitute_annotations(value, bindings):
    """Replace type parameters in the declarations of a copied function body."""
    if hasattr(value, "full_type"):
        value.full_type = substitute(value.full_type, bindings)
    if isinstance(value, (Assign, FunctionName, Unpack)):
        value.type_name = substitute(value.type_name, bindings)
    if isinstance(value, Lambda):
        value.params = [(name, substitute(kind, bindings)) for name, kind in value.params]
        value.result_type = substitute(value.result_type, bindings)
    if isinstance(value, (list, tuple)):
        for item in value:
            substitute_annotations(item, bindings)
    else:
        for name in NODE_FIELDS[type(value)] or ():
            substitute_annotations(getattr(value, name), bindings)


class NativeEmitter(NodeVisitor, NativeExpressions, NativeFunctions, NativeStatements):
    def __init__(self, nodes):
        self.checker = Checker()
        self.checker.check(nodes)
        self.checker.trusted = True
        self.nodes = nodes
        self.functions = {name: f"fn_{i}" for i, (name, fn) in enumerate(self.checker.functions.items())
                          if not fn.type_params}
        self.pending = [(self.functions[name], fn) for name, fn in self.checker.functions.items()
                        if name in self.functions]
        self.specializations = {}
        self.field_defaults = {fn.name for fn in self.checker.field_defaults}
        self.references = {}  # Objects of the functions of the program used as values.
        self.globals = {name: (f"g_{i}", f"init_{i}")
                        for i, name in enumerate(self.checker.global_scope.types)}
        self.token = None
        self.parts = {}  # The optional parts of the runtime that the program needs, in order.
        # The functions of C that fail for some values.
        self.fallible = FALLIBLE | {self.functions[name] for name, fn in self.checker.functions.items() if isinstance(fn, Extern)}
        self.lines = []
        self.counter = 0
        self.indent = 0
        self.cleanups = []
        self.loops = []  # Those around the statement in the source.
        self.open_loops = []  # Those around it in the C code, which a finally copied to an exit may not see.
        self.text_temporaries = None
        self.building = False
        self.printers = {}  # Functions that print each structure or enum.
        self.main_scope = None
        self.global_slots = {symbol: i for i, (symbol, _) in enumerate(
            pair for name, pair in self.globals.items()
            if self.checker.global_scope.types[name] not in ("int", "float", "bool"))}
        self.root_slots = {}
        self.root_header = None
        self.equality = EqualityHelpers(self.checker, self.read_field, ctype, unbox)
        self.clones = CloneHelpers(ctype, box, unbox)
        self.json = JsonHelpers(self.checker, self.read_field, self.fallible)
        self.json_readers = JsonReaders(self)

    def specialize(self, name, arg_types, result_type=None):
        fn = self.checker.functions[name]
        bindings = {}
        formal = [kind for _, kind in fn.params]
        if result_type:
            arg_types, formal = [*arg_types, result_type], [*formal, fn.result_type]
        for actual, expected in zip(arg_types, formal):
            if not bind_type(actual, expected, fn.type_params, bindings):
                raise ValueError(f"Tipos incompatíveis em {name}")
        for param in fn.type_params:
            bindings[param] = self.type_argument(fn, param, bindings.get(param, "?"))
        key = (name, tuple(sorted(bindings.items())))
        if key not in self.specializations:
            if len(self.specializations) >= MAX_SPECIALIZATIONS or any(
                    len(kind) > MAX_TYPE_LENGTH for kind in bindings.values()):
                raise ValueError(f"{name} chama a si mesma com tipos cada vez maiores, o que o backend C não suporta")
            cname = f"spec_{len(self.specializations)}"
            self.specializations[key] = cname
            concrete = deepcopy(fn)
            concrete.params = [(p, substitute(t, bindings)) for p, t in fn.params]
            concrete.result_type = substitute(fn.result_type, bindings)
            concrete.type_params = []
            substitute_annotations(concrete.body, bindings)
            self.pending.append((cname, concrete))
        return self.specializations[key]

    def type_argument(self, fn, param, kind):
        """Return the type for a parameter that no argument determined, whose values cannot exist."""
        if "?" not in kind:
            return kind
        pending, seen = [fn.result_type or ""], set()
        while pending:
            current = pending.pop()
            if split_type(current)[0] == "fn" and type_variables(current, [param]):
                # The signature of a function changes with its types, unlike how other values are kept.
                raise ValueError(f"Tipo genérico não inferido em {fn.name}: {param}")
            if current not in seen:
                seen.add(current)
                pending.extend(self.checker.held_types(current))
        return kind.replace("?", "int")

    def begin_roots(self):
        self.root_slots = {}
        self.root_header = len(self.lines)
        self.line("/* root frame */")

    def end_roots(self):
        size = max(1, len(self.root_slots))
        indent = "    " * self.indent
        self.lines[self.root_header] = (indent + f"void * volatile root_slots[{size}] = {{0}}; "
            f"MiniRoots root_frame = {{mini_roots, root_slots, {len(self.root_slots)}}}; mini_roots = &root_frame;")
        start = self.root_header - 2  # The line that declares the function and its parameters.
        if not any("setjmp(" in line for line in self.lines[start:]):
            # Only a catch needs the numbers in memory. C runs a loop much faster with them in registers.
            self.lines[start:] = [VOLATILE_NUMBER.sub(r"\1", line) for line in self.lines[start:]]

    def root_pointer(self, name, kind):
        if kind in ("int", "float", "bool"):
            return
        if name in self.global_slots:
            self.line(f"global_roots[{self.global_slots[name]}] = (void *){name};")
        else:
            slot = self.root_slots.setdefault(name, len(self.root_slots))
            self.line(f"root_slots[{slot}] = (void *){name};")

    @contextmanager
    def at(self, token):
        """Tell the position of what is emitted next, which its errors show."""
        previous, self.token = self.token, token
        try:
            with located(token):
                yield
        finally:
            self.token = previous

    def line(self, text):
        if self.token and (not self.fallible.isdisjoint(CALLED.findall(text)) or RECURSIVE.search(text)):
            self.lines.append("    " * self.indent + f"mini_place = {c_string(position(self.token))};")
        self.lines.append("    " * self.indent + text)

    def collect(self):
        """Free what is out of reach, except while a value that only C knows is being built."""
        if not self.building:
            self.line("mini_collect();")

    def temp(self, kind, expression):
        name = self.unique("t")
        self.line(f"{ctype(kind)} volatile {name} = {expression};")
        self.root_pointer(name, kind)
        return name

    def finalizers(self, target=None):
        """Emit the finally blocks between the statement and the loop that it leaves, or all of them in a return."""
        saved, loops = self.cleanups, self.loops
        try:
            for i in range(len(saved) - 1, -1, -1):
                frame, final, scope, symbols, around = saved[i]
                if target and target not in around:
                    break
                self.cleanups, self.loops = saved[:i], around
                self.line(f"mini_handler = {frame}.prev;")
                self.statements(final, Scope(scope), symbols.copy())
        finally:
            self.cleanups, self.loops = saved, loops

    @contextmanager
    def braces(self, opening=None, closing="}"):
        """Indent the lines of a C block; use None to continue an open one."""
        if opening:
            self.line(opening)
        self.indent += 1
        yield
        self.indent -= 1
        self.line(closing)

    def unique(self, prefix):
        name = f"{prefix}_{self.counter}"
        self.counter += 1
        return name

    def capture(self, action, *args):
        """Run an action and return the lines it emits instead of keeping them."""
        saved, self.lines = self.lines, []
        try:
            action(*args)
            return self.lines
        finally:
            self.lines = saved

    def emit(self):
        header = self.capture(self.emit_header)
        # Specializations of generic functions are found while code is emitted.
        main = self.capture(self.emit_main)
        storage = self.capture(self.emit_globals)
        functions = []
        for name, fn in self.pending:
            emit = {Extern: self.emit_extern, Reference: self.emit_reference}.get(type(fn), self.emit_function)
            self.building = getattr(fn, "name", None) in self.field_defaults
            with located(getattr(fn, "token", None)):
                functions += self.capture(emit, name, fn)
        self.building = False
        prototypes = [f"static {signature(name, fn)};" for name, fn in self.pending]
        prototypes += [reference_object(name, fn) for name, fn in self.pending if isinstance(fn, Reference)]
        for kind, name in each_pending(self.printers):
            functions += self.capture(self.emit_printer, name, kind)
        prototypes += [f"static void {name}({ctype(kind)} value);" for kind, name in self.printers.items()]
        prototypes += self.json_readers.definitions
        helpers = self.equality.emit() + self.clones.emit() + self.json.emit()
        if self.equality.uses_json:
            self.parts.update(dict.fromkeys(OPTIONAL["json"]))
        header += [part() for part in self.parts]
        return "\n".join([*header, *helpers, *storage, *prototypes, *functions, *main]) + "\n"

    def emit_header(self):
        self.line(PRELUDE)
        self.line(f"static void *global_roots[{max(1, len(self.global_slots))}] = {{0}};")
        if any(isinstance(fn, Extern) for fn in self.checker.functions.values()):
            self.line(FFI_PRELUDE)
        for name in (*self.checker.structs, *self.checker.enums):
            self.line(f"typedef struct type{c_name(name)} type{c_name(name)};")
        for name, fields in self.checker.structs.items():
            self.emit_struct(name, fields)
        for name, variants in self.checker.enums.items():
            self.emit_enum(name, variants)

    def field_ctype(self, owner, kind):
        return "MiniValue" if self.is_generic(owner) else ctype(kind)

    def emit_struct(self, name, fields):
        self.line(f"struct type{c_name(name)} {{")
        for field, kind in fields.items():
            self.line(f"    {self.field_ctype(name, kind)} f_{field};")
        self.line("};")
        self.emit_constructor(name, f"new{c_name(name)}", fields, "v->")

    def emit_enum(self, name, variants):
        """Declare a tag and a union with the fields of each variant."""
        self.line(f"struct type{c_name(name)} {{ int64_t tag; union {{ int64_t none;")
        for tag, fields in enumerate(variants.values()):
            if fields:
                members = " ".join(f"{self.field_ctype(name, kind)} f_{field};" for field, kind in fields.items())
                self.line(f"    struct {{ {members} }} v_{tag};")
        self.line("} as; };")
        for tag, fields in enumerate(variants.values()):
            self.emit_constructor(name, f"variant{c_name(name)}_{tag}", fields, f"v->as.v_{tag}.", tag)

    def emit_constructor(self, name, function, fields, place, tag=None):
        params = ", ".join(f"{self.field_ctype(name, kind)} p_{i}" for i, kind in enumerate(fields.values())) or "void"
        self.line(f"static {ctype(name)}{function}({params}) {{")
        self.line(f"    {ctype(name)}v = mini_alloc(sizeof(*v));")
        if tag is not None:
            self.line(f"    v->tag = {tag};")
        for i, field in enumerate(fields):
            self.line(f"    {place}f_{field} = p_{i};")
        self.line("    return v; }")

    def emit_printer(self, name, kind):
        with self.braces(f"static void {name}({ctype(kind)} value) {{"):
            self.line("need_stack();")
            self.begin_roots()
            owner = self.checker.declared_type(kind)
            if owner in self.checker.structs:
                self.display_fields(kind, owner.rpartition(".")[2], self.checker.fields_of(kind), "value->")
            else:
                for tag, (variant, fields) in enumerate(self.checker.variants_of(kind).items()):
                    with self.braces(f"if (value->tag == {tag}) {{"):
                        self.display_fields(kind, variant, fields, f"value->as.v_{tag}.", bare=True)
            self.line("mini_roots = root_frame.prev;")
            self.end_roots()

    def emit_globals(self):
        for name, (symbol, flag) in self.globals.items():
            self.line(f"static {ctype(self.checker.global_scope.types[name])} {symbol};")
            self.line(f"static bool {flag} = false;")

    def emit_main(self):
        with self.braces("int main(int argc, char **argv) {"):
            self.begin_roots()
            self.line("find_stack(); mini_argc = argc; mini_argv = argv;")
            self.line(f"mini_globals = global_roots; mini_global_count = {len(self.global_slots)};")
            self.main_scope = Scope()
            self.statements([node for node in self.nodes if not isinstance(node, DECLARATIONS)],
                            self.main_scope, {})
            self.line("mini_roots = root_frame.prev;")
            self.line("return 0;")
            self.end_roots()

    def emit_function(self, name, fn):
        with self.braces(f"static {signature(name, fn, named=True)} {{"):
            self.line("need_stack();")
            self.begin_roots()
            for i, (_, kind) in enumerate(fn.params):
                self.root_pointer(f"p_{i}", kind)
            self.collect()
            scope, symbols = Scope(self.checker.global_scope), dict(self.globals)
            if isinstance(fn, Closure):
                scope.types.update(fn.captures)
                symbols.update(self.emit_captures(fn))
            scope.types.update(fn.params)
            symbols = {**symbols, **{param: (f"p_{i}", None) for i, (param, _) in enumerate(fn.params)}}
            self.checker.return_type = fn.result_type
            self.statements(fn.body, scope, symbols)
            self.checker.return_type = None
            self.line("mini_roots = root_frame.prev;")
            if fn.result_type:
                # Every path already returned or failed, but some compilers require this.
                self.line("return 0;")
            self.end_roots()

    def emit_extern(self, name, fn):
        args = ", ".join(f"p_{i}" for i in range(len(fn.params)))
        with self.braces(f"static {signature(name, fn, named=True)} {{"):
            self.line(f"typedef {ctype(fn.result_type)} (*fn_type)({parameters(fn)});")
            self.line("static fn_type function = NULL;")
            self.line("if (!function) { union { void *p; fn_type f; } u; "
                      f"u.p = mini_symbol({c_string(fn.library)}, {c_string(fn.symbol)}); function = u.f; }}")
            if fn.result_type == "string":
                self.line(f'const char *result = function({args}); if (!result) fail("Função C retornou ponteiro nulo"); return text_copy(result);')
            elif fn.result_type == "float":
                self.line(f"return checked_f(function({args}));")
            else:
                self.line(f"return function({args});")


def emit_c(nodes):
    return NativeEmitter(nodes).emit()
