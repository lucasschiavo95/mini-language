"""Statement emission for the C backend."""
from mini_runtime.frontend.parser import Assign, Call, If, For, Break, Continue, Print, Return, While, SetIndex, ExpressionStatement, Try
from mini_runtime.semantics.checker import Scope
from mini_runtime.semantics.typesystem import split_type
from mini_runtime.tooling.native_types import ctype, member_field, unbox, box


class NativeStatements:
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
