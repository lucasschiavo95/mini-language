"""Function values in the C backend."""
from dataclasses import dataclass

from mini_runtime.frontend.ast_nodes import CallValue, Variable
from mini_runtime.frontend.lowering import at, method_call
from mini_runtime.native.types import box, c_string, ctype, member_field, order_text, unbox
from mini_runtime.semantics.typesystem import list_type, split_type


@dataclass
class Closure:
    """An anonymous function, which receives its own value to find the variables that it keeps."""
    params: list
    result_type: str | None
    body: list
    captures: dict


@dataclass
class Reference:
    """A function of the program used as a value, which ignores the value that calls pass first."""
    params: list
    result_type: str | None
    symbol: str
    label: str


class NativeFunctions:
    def expr_FunctionName(self, node, kind, scope, symbols):
        fn = self.checker.functions[node.name]
        *params, result = split_type(kind)[1]
        symbol = self.specialize(node.name, params, result) if fn.type_params else self.functions[node.name]
        if symbol not in self.references:
            name = self.references[symbol] = f"value_{len(self.references)}"
            label = "fn " + node.name.rpartition(".")[2]
            self.pending.append((f"call_{name}", Reference([("", item) for item in params], result or None, symbol, label)))
        return self.temp(kind, f"&{self.references[symbol]}")

    def expr_Lambda(self, node, kind, scope, symbols):
        captures = {name: scope.lookup(name) for name in node.captures}
        symbol = f"lambda_{len(self.pending)}"
        self.pending.append((symbol, Closure(node.params, node.result_type or None, node.body, captures)))
        result = self.temp(kind, f"function_new((MiniCode){symbol}, {len(captures)})")
        for i, (name, item) in enumerate(captures.items()):
            self.line(f"{result}->captures[{i}].{member_field(item)} = {symbols[name][0]};")
        return result

    def emit_reference(self, name, fn):
        args = ", ".join(f"p_{i}" for i in range(len(fn.params)))
        with self.braces(f"static {signature(name, fn, named=True)} {{"):
            self.line("(void)self;")
            self.line(f"{'return ' if fn.result_type else ''}{fn.symbol}({args});")

    def emit_captures(self, fn):
        """Read the variables that an anonymous function keeps and return the C name of each one."""
        symbols = {}
        self.line("(void)self;")
        for i, (name, kind) in enumerate(fn.captures.items()):
            self.line(f"{ctype(kind)} volatile c_{i} = {unbox(kind, f'self->captures[{i}]')};")
            self.root_pointer(f"c_{i}", kind)
            symbols[name] = f"c_{i}", None
        return symbols

    def call_function(self, kind, function, args):
        """Return the C call of a function value."""
        *params, result = split_type(kind)[1]
        types = ", ".join(["MiniFunction *", *map(ctype, params)])
        return f"(({ctype(result) if result else 'void'} (*)({types})){function}->code)({', '.join([function, *args])})"

    def value_call(self, node, scope, symbols):
        """Return the C call of a method or of the function that a variable or expression holds, or None for others."""
        if isinstance(node, CallValue) and node.function:
            return self.function_call(method_call(node), scope, symbols)
        if isinstance(node, CallValue):
            kind = self.kind(node.callee, scope)
            function = self.expr(node.callee, scope, symbols)
        else:
            kind = self.checker.called_variable(node, scope)
            if kind is None:
                return None
        args = [self.expr(arg, scope, symbols) for arg in node.args]
        if not isinstance(node, CallValue):
            function = self.expr(at(node.token, Variable(node.variable)), scope, symbols)
        return self.call_function(kind, function, args)

    def expr_CallValue(self, node, kind, scope, symbols):
        return self.temp(kind, self.value_call(node, scope, symbols))

    def functional_call(self, name, kind, types, args):
        """Emit the loop of a built-in that calls a function for each element of a list."""
        element = split_type(types[0])[1][0]
        items = self.temp(types[0], f"list_copy({args[0]})")
        produced = split_type(types[-1])[1][-1]
        if name == "reduce":
            result = self.temp(kind, args[1])
        elif name in ("any", "all"):
            result = self.temp(kind, "false" if name == "any" else "true")
        elif name == "count":
            result = self.temp(kind, "0")
        else:
            result = self.temp(kind, f"list_new({'0' if name == 'filter' else f'{items}->len'})")
        keys = self.temp(list_type(produced), f"list_new({items}->len)") if name == "sort_by" else None
        index = self.unique("idx")
        with self.braces(f"for (size_t {index} = 0; {index} < {items}->len; ++{index}) {{"):
            item = self.temp(element, unbox(element, f"{items}->items[{index}]"))
            given = [result, item] if name == "reduce" else [item]
            value = self.temp(produced, self.call_function(types[-1], args[-1], given))
            if name == "reduce":
                self.line(f"{result} = {value};")
                self.root_pointer(result, kind)
            elif name in ("any", "all"):
                with self.braces(f"if ({value if name == 'any' else '!' + value}) {{"):
                    self.line(f"{result} = {value};")
                    self.line("break;")
            elif name == "count":
                self.line(f"if ({value}) ++{result};")
            elif name == "filter":
                self.line(f"if ({value}) list_append({result}, {box(element, item)});")
            else:
                self.line(f"{keys or result}->items[{index}].{member_field(produced)} = {value};")
        if keys:
            self.line(f"list_arrange({result}, {items}, {keys}, {order_text(produced)});")
        self.line(f"list_discard({items});")
        return result


def parameters(fn, named=False):
    names = [f" volatile p_{i}" if named else "" for i in range(len(fn.params))]
    own = ["MiniFunction *self" if named else "MiniFunction *"] if isinstance(fn, (Closure, Reference)) else []
    return ", ".join([*own, *(ctype(kind) + name for (_, kind), name in zip(fn.params, names))]) or "void"


def signature(name, fn, named=False):
    return f"{ctype(fn.result_type) if fn.result_type else 'void'} {name}({parameters(fn, named)})"


def reference_object(name, fn):
    """Return the C object of a function of the program, which needs no memory at run time."""
    return f"static MiniFunction {name.removeprefix('call_')} = {{(MiniCode){name}, {c_string(fn.label)}}};"
