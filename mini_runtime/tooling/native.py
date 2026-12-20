from mini_runtime.tooling.native_build import build
from mini_runtime.tooling.native_equality import EqualityHelpers
from mini_runtime.tooling.native_clone import CloneHelpers
from mini_runtime.tooling.native_runtime import PRELUDE, FFI_PRELUDE
from copy import deepcopy
from dataclasses import fields as dataclass_fields, is_dataclass

from mini_runtime.semantics.checker import Checker, Scope
from mini_runtime.frontend.parser import Assign, Binary, Call, Function, Extern, If, For, Break, Continue, Literal, Print, Return, Struct, Unary, Variable, While, ListLiteral, DictLiteral, Index, Member, SetIndex, ExpressionStatement, Try
from mini_runtime.semantics.typesystem import split_type, bind_type, substitute





def c_string(value):
    if "\0" in value:
        raise ValueError("Nome de biblioteca ou símbolo contém byte nulo")
    return '"' + "".join(f"\\{b:03o}" for b in value.encode("utf-8")) + '"'


def ctype(name):
    if name == "any":
        raise ValueError("Tipo desconhecido: any")
    types = {"int": "int64_t", "float": "double", "bool": "bool", "string": "const char *"}
    base, args = split_type(name)
    if base == "Frozen" and len(args) == 1:
        return ctype(args[0])
    if base == "list" and len(args) == 1:
        return "MiniList *"
    if base == "dict" and len(args) == 2:
        return "MiniDict *"
    if base in ("Option", "Result"):
        return "MiniVariant *"
    if not args and base.isidentifier() and base not in types and base not in ("json",):
        return f"mini_{base} *"
    if name not in types:
        raise ValueError(f"Tipo não suportado pelo backend C: {name}")
    return types[name]


def member_field(kind):
    return {"int": "i", "float": "f", "bool": "b", "string": "s"}.get(kind, "p")


def unbox(kind, expression):
    return f"(({ctype(kind)})({expression}.{member_field(kind)}))"


def box(kind, expression):
    return f"((MiniValue){{.{member_field(kind)} = {expression}}})"


class NativeEmitter:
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

    def pure_text(self, node, scope):
        if isinstance(node, (Literal, Variable)):
            return self.checker.expression(node, scope) == "string"
        return (isinstance(node, Binary) and node.op == "+"
                and self.pure_text(node.left, scope) and self.pure_text(node.right, scope))

    def display(self, kind, value, quoted=False):
        base, args = split_type(kind)
        if kind == "int":
            self.line(f'printf("%" PRId64, {value});')
        elif kind == "float":
            self.line(f"print_float_inline({value});")
        elif kind == "bool":
            self.line(f'fputs({value} ? "True" : "False", stdout);')
        elif kind == "string":
            self.line(f"print_repr_text({value});" if quoted else f"fputs({value}, stdout);")
        elif base == "Frozen" and not quoted:
            self.line('fputs("Frozen(", stdout);')
            self.display(args[0], value)
            self.line("putchar(')');")
        elif base in ("list", "dict"):
            i = f"display_{self.counter}"
            self.counter += 1
            self.line(f"putchar('{ '[' if base == 'list' else '{' }');")
            self.line(f"for (size_t {i} = 0; {i} < {value}->len; ++{i}) {{")
            self.indent += 1
            self.line(f'if ({i}) fputs(", ", stdout);')
            if base == "list":
                item = self.temp(args[0], unbox(args[0], f"{value}->items[{i}]"))
                self.display(args[0], item, True)
            else:
                key = self.temp(args[0], unbox(args[0], f"{value}->items[{i}].key"))
                item = self.temp(args[1], unbox(args[1], f"{value}->items[{i}].value"))
                self.display(args[0], key, True)
                self.line('fputs(": ", stdout);')
                self.display(args[1], item, True)
            self.indent -= 1
            self.line("}")
            self.line(f"putchar('{ ']' if base == 'list' else '}' }');")
        elif base in ("Option", "Result") and not quoted:
            self.line(f'if ({value}->tag == 0) fputs("Nothing", stdout);')
            tags = [(1, "Some", args[0])] if base == "Option" else [(2, "Ok", args[0]), (3, "Err", args[1])]
            for tag, label, inner in tags:
                self.line(f"else if ({value}->tag == {tag}) {{")
                self.indent += 1
                self.line(f'fputs("{label}(", stdout);')
                if inner == "?":
                    self.line('fail("unknown variant type");')
                else:
                    item = self.temp(inner, unbox(inner, f"{value}->value"))
                    self.display(inner, item)
                self.line("putchar(')');")
                self.indent -= 1
                self.line("}")
            self.line('else fail("invalid variant");')
        elif kind in self.checker.structs and not quoted:
            self.line(f'fputs("{kind}(", stdout);')
            for i, (field, field_type) in enumerate(self.checker.structs[kind].items()):
                self.line(f'fputs("{", " if i else ""}{field}=", stdout);')
                self.display(field_type, f"{value}->f_{field}")
            self.line("putchar(')');")
        else:
            raise ValueError(f"Impressão nativa de {kind} neste contexto não suportada")

    def expr(self, node, scope, symbols, expected=None):
        kind = self.checker.expression(node, scope)
        if expected and ((isinstance(node, ListLiteral) and not node.items)
                         or (isinstance(node, DictLiteral) and not node.items)):
            kind = expected
        ctype(kind)
        if isinstance(node, ListLiteral):
            _, types = split_type(kind)
            result = self.temp(kind, f"list_new({len(node.items)})")
            for i, item in enumerate(node.items):
                value = self.expr(item, scope, symbols)
                self.line(f"{result}->items[{i}].{member_field(types[0])} = {value};")
            return result
        if isinstance(node, DictLiteral):
            _, (key_type, value_type) = split_type(kind)
            result = self.temp(kind, f"dict_new('{member_field(key_type)}')")
            for key, value in node.items:
                k = self.expr(key, scope, symbols)
                v = self.expr(value, scope, symbols)
                self.line(f"dict_put({result}, {box(key_type, k)}, {box(value_type, v)});")
            return result
        if isinstance(node, Index):
            value = self.expr(node.value, scope, symbols)
            index = self.expr(node.index, scope, symbols)
            base, types = split_type(self.checker.expression(node.value, scope))
            if base == "Frozen":
                base, types = split_type(types[0])
            if base == "string":
                return self.temp(kind, f"text_at({value}, {index})")
            if base == "dict":
                raw = f"dict_get({value}, {box(types[0], index)})"
                return self.temp(kind, f"(({ctype(kind)})({raw}.{member_field(kind)}))")
            if base != "list":
                raise ValueError("Índice nativo exige lista ou dicionário")
            return self.temp(kind, unbox(kind, f"{value}->items[list_index({value}, {index})]"))
        if isinstance(node, Member):
            value = self.expr(node.value, scope, symbols)
            return self.temp(kind, f"{value}->f_{node.name}")
        if isinstance(node, Literal):
            if type(node.value) is str:
                if "\0" in node.value:
                    raise ValueError("String com byte nulo não é suportada no backend C")
                value = '"' + "".join(f"\\{b:03o}" for b in node.value.encode("utf-8")) + '"'
            elif type(node.value) is bool:
                value = "true" if node.value else "false"
            elif type(node.value) is int:
                if node.value == -(1 << 63):
                    value = "INT64_MIN"
                elif not 0 <= node.value <= 9223372036854775807:
                    raise ValueError("Inteiro fora do intervalo de 64 bits do backend C")
                else:
                    value = f"INT64_C({node.value})"
            else:
                import math
                if not math.isfinite(node.value):
                    raise ValueError("Float não finito no backend C")
                value = repr(node.value)
            return self.temp(kind, value)
        if isinstance(node, Variable):
            name, flag = symbols[node.name]
            if flag:
                self.line(f'if (!{flag}) fail("uninitialized global");')
            return self.temp(kind, name)
        if isinstance(node, Unary):
            value = self.expr(node.operand, scope, symbols)
            if node.op == "not":
                expression = f"!{value}"
            elif kind == "int":
                expression = f"sub_i(0, {value})"
            else:
                expression = f"-{value}"
            return self.temp(kind, expression)
        if isinstance(node, Binary):
            left_type = self.checker.expression(node.left, scope)
            left = self.expr(node.left, scope, symbols)
            if node.op in ("and", "or"):
                result = self.temp("bool", left)
                self.line(f"if ({'' if node.op == 'and' else '!'}{result}) {{")
                self.indent += 1
                right = self.expr(node.right, scope, symbols)
                self.line(f"{result} = {right};")
                self.indent -= 1
                self.line("}")
                return result
            right = self.expr(node.right, scope, symbols)
            if node.op in ("==", "!=") and left_type not in ("int", "float", "bool", "string"):
                right_type = self.checker.expression(node.right, scope)
                from mini_runtime.semantics.typesystem import merge_types
                common = merge_types(left_type, right_type)
                if common is None:
                    raise ValueError("Tipos incompatíveis na comparação nativa")
                equal = self.equality.compare(common, left, right, "NULL")
                expression = f"(!{equal})" if node.op == "!=" else equal
            elif self.checker.expression(node.left, scope) == "string" and node.op in ("==", "!="):
                expression = f"(strcmp({left}, {right}) {node.op} 0)"
            elif kind == "string" and node.op == "+":
                expression = f"text_add({left}, {right})"
            elif node.op == "/":
                expression = f"divide({left}, {right})"
            elif kind == "int" and node.op in ("+", "-", "*"):
                op = {"+": "add_i", "-": "sub_i", "*": "mul_i"}[node.op]
                expression = f"{op}({left}, {right})"
            elif kind == "float" and node.op in ("+", "-", "*"):
                expression = f"checked_f({left} {node.op} {right})"
            else:
                expression = f"({left} {node.op} {right})"
            result = self.temp(kind, expression)
            if kind == "string" and node.op == "+" and self.text_temporaries is not None:
                self.text_temporaries.append(result)
            return result
        if isinstance(node, Call):
            args = [self.expr(arg, scope, symbols) for arg in node.args]
            arg_types = [self.checker.expression(arg, scope) for arg in node.args]
            if node.labels:
                from mini_runtime.frontend.callargs import argument_order
                params = (self.checker.functions[node.name].params if node.name in self.checker.functions
                          else list(self.checker.structs[node.name].items()))
                order = argument_order(params, node.labels)
                args = [args[i] for i in order]
                arg_types = [arg_types[i] for i in order]
            if node.name in self.checker.structs:
                expression = f"new_{node.name}({', '.join(args)})"
            elif node.name in ("freeze", "thaw"):
                source = self.checker.expression(node.args[0], scope)
                if node.name == "thaw":
                    source = split_type(source)[1][0]
                expression = self.clones.copy(source, args[0])
            elif node.name in ("Some", "Nothing", "Ok", "Err"):
                tag = {"Nothing": 0, "Some": 1, "Ok": 2, "Err": 3}[node.name]
                value = (box(self.checker.expression(node.args[0], scope), args[0])
                         if args else "(MiniValue){0}")
                expression = f"variant_new({tag}, {value})"
            elif node.name in ("is_some", "is_ok"):
                expression = f"({args[0]}->tag == {1 if node.name == 'is_some' else 2})"
            elif node.name in ("unwrap", "unwrap_err"):
                raw = f"variant_value({args[0]}, {3 if node.name == 'unwrap_err' else 0})"
                expression = unbox(kind, raw)
            elif node.name == "value_or":
                raw = f"{args[0]}->value"
                expression = f"({args[0]}->tag == 1 || {args[0]}->tag == 2 ? {unbox(kind, raw)} : {args[1]})"
            elif node.name == "get":
                _, types = split_type(self.checker.expression(node.args[0], scope))
                expression = f"dict_get_option({args[0]}, {box(types[0], args[1])})"
            elif node.name == "keys":
                expression = f"dict_key_list({args[0]})"
            elif node.name in ("starts_with", "ends_with"):
                helper = "text_starts_with" if node.name == "starts_with" else "text_ends_with"
                expression = f"{helper}({args[0]}, {args[1]})"
            elif node.name == "range":
                start, end = ("INT64_C(0)", args[0]) if len(args) == 1 else args
                expression = f"range_list({start}, {end})"
            elif node.name == "assert":
                expression = f"({args[0]} ? true : (fail_assert(), false))"
            elif node.name == "append":
                _, (item_type,) = split_type(self.checker.expression(node.args[0], scope))
                expression = f"list_append({args[0]}, {box(item_type, args[1])})"
            elif node.name == "len" and split_type(self.checker.expression(node.args[0], scope))[0] in ("list", "dict", "Frozen"):
                expression = f"((int64_t){args[0]}->len)"
            elif node.name == "len" and self.checker.expression(node.args[0], scope) == "string":
                expression = f"text_len({args[0]})"
            elif node.name == "sqrt":
                expression = f"root({args[0]})"
            elif node.name == "abs":
                expression = f"sub_i(0, {args[0]})" if kind == "int" else f"fabs({args[0]})"
                if kind == "int":
                    expression = f"({args[0]} < 0 ? {expression} : {args[0]})"
            elif node.name in self.checker.functions:
                cname = (self.specialize(node.name, arg_types) if self.checker.functions[node.name].type_params
                         else self.functions[node.name])
                expression = f"{cname}({', '.join(args)})"
            else:
                raise ValueError(f"Função não suportada no backend C: {node.name}")
            return self.temp(kind, expression)
        raise ValueError("Expressão não suportada no backend C")

    def statements(self, nodes, scope, symbols, main=False):
        for node in nodes:
            if isinstance(node, ExpressionStatement):
                self.expr(node.value, scope, symbols)
            elif isinstance(node, SetIndex):
                container = self.expr(node.target.value, scope, symbols)
                index = self.expr(node.target.index, scope, symbols)
                value = self.expr(node.value, scope, symbols)
                kind = self.checker.expression(node.value, scope)
                base, types = split_type(self.checker.expression(node.target.value, scope))
                if base == "dict":
                    self.line(f"dict_put({container}, {box(types[0], index)}, {box(types[1], value)});")
                else:
                    self.line(f"{container}->items[list_index({container}, {index})].{member_field(kind)} = {value};")
            elif isinstance(node, Assign):
                kind = self.checker.expression(node.value, scope)
                value = self.expr(node.value, scope, symbols, node.type_name)
                if node.declared:
                    scope.types[node.name] = node.type_name or kind
                    if main:
                        name, flag = self.globals[node.name]
                    else:
                        name, flag = f"v_{self.counter}", None
                        self.counter += 1
                        self.line(f"{ctype(node.type_name or kind)} volatile {name};")
                    symbols[node.name] = (name, flag)
                name, flag = symbols[node.name]
                self.line(f"{name} = {value};")
                self.root_pointer(name, node.type_name or kind)
                if flag:
                    self.line(f"{flag} = true;")
            elif isinstance(node, Print):
                kind = self.checker.expression(node.value, scope)
                self.text_temporaries = [] if kind == "string" and self.pure_text(node.value, scope) else None
                value = self.expr(node.value, scope, symbols)
                if kind == "int":
                    self.line(f'printf("%" PRId64 "\\n", {value});')
                elif kind == "string":
                    self.line(f'puts({value});')
                elif kind == "float":
                    self.line(f"print_float({value});")
                elif kind == "bool":
                    self.line(f'puts({value} ? "true" : "false");')
                else:
                    self.display(kind, value)
                    self.line("putchar('\\n');")
                for temporary in reversed(self.text_temporaries or []):
                    self.line(f"mini_free((void *){temporary});")
                self.text_temporaries = None
            elif isinstance(node, If):
                condition = self.expr(node.condition, scope, symbols)
                self.line(f"if ({condition}) {{")
                self.indent += 1
                self.statements(node.body, Scope(scope), symbols.copy())
                self.indent -= 1
                self.line("} else {")
                self.indent += 1
                self.statements(node.otherwise, Scope(scope), symbols.copy())
                self.indent -= 1
                self.line("}")
            elif isinstance(node, Try):
                ident = self.counter
                self.counter += 1
                frame, phase, error = f"h_{ident}", f"phase_{ident}", f"error_{ident}"
                self.line("{")
                self.indent += 1
                self.line(f"MiniHandler {frame}; {frame}.prev = mini_handler; {frame}.scratch_mark = mini_scratch_mark(); {frame}.roots = mini_roots; mini_handler = &{frame};")
                self.line(f"volatile int {phase} = 0; const char * volatile {error} = NULL;")
                self.line(f"if (setjmp({frame}.env) != 0) {{")
                self.indent += 1
                if node.name:
                    self.line(f"if ({phase} == 0) {phase} = 1; else {phase} = 3;")
                else:
                    self.line(f"{phase} = 3;")
                self.indent -= 1
                self.line("}")
                cleanup = (frame, node.final, scope, symbols.copy(), self.loop_depth)
                self.cleanups.append(cleanup)
                self.line(f"if ({phase} == 0) {{")
                self.indent += 1
                self.statements(node.body, Scope(scope), symbols.copy())
                self.line(f"{phase} = 2;")
                self.indent -= 1
                self.line("}")
                if node.name:
                    self.line(f"if ({phase} == 1) {{")
                    self.indent += 1
                    local = Scope(scope)
                    local.types[node.name] = "string"
                    name = f"caught_{ident}"
                    self.line(f"const char * volatile {name} = mini_error;")
                    self.root_pointer(name, "string")
                    local_symbols = symbols.copy()
                    local_symbols[node.name] = (name, None)
                    self.statements(node.handler, local, local_symbols)
                    self.line(f"{phase} = 2;")
                    self.indent -= 1
                    self.line("}")
                self.cleanups.pop()
                self.line(f"if ({phase} == 3) {error} = mini_error;")
                self.line(f"mini_handler = {frame}.prev;")
                self.statements(node.final, Scope(scope), symbols.copy())
                self.line(f"if ({phase} == 3) fail({error});")
                self.indent -= 1
                self.line("}")
            elif isinstance(node, For):
                call = node.iterable
                if not (isinstance(call, Call) and call.name == "range") and split_type(self.checker.expression(call, scope))[0] in ("list", "dict", "string", "Frozen"):
                    seq = self.expr(call, scope, symbols)
                    base, types = split_type(self.checker.expression(call, scope))
                    frozen = base == "Frozen"
                    if frozen:
                        base, types = split_type(types[0])
                    item_type = "string" if base == "string" else types[0]
                    if frozen and split_type(item_type)[0] in ("list", "dict"):
                        item_type = f"Frozen[{item_type}]"
                    if base == "string":
                        seq = self.temp("list[string]", f"text_chars({seq})")
                    elif base == "dict":
                        seq = self.temp(f"list[{item_type}]", f"dict_keys({seq})")
                    else:
                        seq = self.temp(f"list[{item_type}]", f"list_copy({seq})")
                    i = f"idx_{self.counter}"
                    self.counter += 1
                    self.line(f"for (size_t {i} = 0; {i} < {seq}->len; ++{i}) {{")
                    self.indent += 1
                    self.line("mini_collect();")
                    value = self.temp(item_type, unbox(item_type, f"{seq}->items[{i}]"))
                    inner = Scope(scope)
                    inner.types[node.name] = item_type
                    local = symbols.copy()
                    local[node.name] = (value, None)
                    self.loop_depth += 1
                    self.loop_resources.append(seq)
                    self.statements(node.body, inner, local)
                    self.loop_resources.pop()
                    self.loop_depth -= 1
                    self.indent -= 1
                    self.line("}")
                    self.line(f"list_discard({seq});")
                    continue
                if not isinstance(call, Call) or call.name != "range" or call.labels:
                    raise ValueError("Backend C aceita for sobre listas ou range")
                bounds = [self.expr(arg, scope, symbols) for arg in call.args]
                start, end = ("INT64_C(0)", bounds[0]) if len(bounds) == 1 else bounds
                self.line(f'if ({end} > {start} && (uint64_t){end} - (uint64_t){start} > UINT64_C(100000)) fail("range too large");')
                name = f"v_{self.counter}"
                self.counter += 1
                self.line(f"for (volatile int64_t {name} = {start}; {name} < {end}; {name} = add_i({name}, 1)) {{")
                self.indent += 1
                self.line("mini_collect();")
                inner = Scope(scope)
                inner.types[node.name] = "int"
                local = symbols.copy()
                local[node.name] = (name, None)
                self.loop_depth += 1
                self.statements(node.body, inner, local)
                self.loop_depth -= 1
                self.indent -= 1
                self.line("}")
            elif isinstance(node, (Break, Continue)):
                self.finalizers(loop_exit=True)
                self.line("break;" if isinstance(node, Break) else "continue;")
            elif isinstance(node, While):
                self.line("while (true) {")
                self.indent += 1
                self.line("mini_collect();")
                condition = self.expr(node.condition, scope, symbols)
                self.line(f"if (!{condition}) break;")
                self.loop_depth += 1
                self.statements(node.body, Scope(scope), symbols.copy())
                self.loop_depth -= 1
                self.indent -= 1
                self.line("}")
            elif isinstance(node, Return):
                value = self.expr(node.value, scope, symbols)
                self.finalizers()
                for resource in reversed(self.loop_resources):
                    self.line(f"list_discard({resource});")
                self.line("mini_roots = root_frame.prev;")
                self.line(f"return {value};")
            else:
                raise ValueError("Comando não suportado no backend C")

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
            self.statements(fn.body, scope, symbols)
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









