import subprocess
import tempfile
from pathlib import Path
from shutil import which

from checker import Checker, Scope
from parser import Assign, Binary, Call, Function, Extern, If, For, Break, Continue, Literal, Print, Return, Struct, Unary, Variable, While


PRELUDE = r"""
#include <stdint.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <limits.h>
#include <string.h>

static void fail(const char *message) { fprintf(stderr, "%s\n", message); exit(1); }
static int64_t add_i(int64_t a, int64_t b) {
    if ((b > 0 && a > INT64_MAX - b) || (b < 0 && a < INT64_MIN - b)) fail("integer overflow");
    return a + b;
}
static int64_t sub_i(int64_t a, int64_t b) {
    if ((b < 0 && a > INT64_MAX + b) || (b > 0 && a < INT64_MIN + b)) fail("integer overflow");
    return a - b;
}
static int64_t mul_i(int64_t a, int64_t b) {
    if (a > 0 ? (b > 0 ? a > INT64_MAX / b : b < INT64_MIN / a) :
        (a < 0 ? (b > 0 ? a < INT64_MIN / b : b < 0 && a < INT64_MAX / b) : false))
        fail("integer overflow");
    return a * b;
}
static double divide(double a, double b) { if (b == 0) fail("division by zero"); return a / b; }
static int64_t text_len(const char *s) {
    int64_t n = 0;
    for (const unsigned char *p = (const unsigned char *)s; *p; ++p)
        if ((*p & 0xc0) != 0x80) ++n;
    return n;
}
static const char *text_add(const char *a, const char *b) {
    size_t n = strlen(a), m = strlen(b);
    if (m > SIZE_MAX - n - 1) fail("string overflow");
    char *out = malloc(n + m + 1);
    if (!out) fail("out of memory");
    memcpy(out, a, n);
    memcpy(out + n, b, m + 1);
    return out;
}
static double root(double a) { if (a < 0) fail("negative square root"); return sqrt(a); }
"""


def ctype(name):
    types = {"int": "int64_t", "float": "double", "bool": "bool", "string": "const char *"}
    if name not in types:
        raise ValueError(f"Backend C aceita apenas int, float, bool e string; recebeu {name}")
    return types[name]


class NativeEmitter:
    def __init__(self, nodes):
        self.checker = Checker()
        self.checker.check(nodes)
        if any(isinstance(n, Extern) for n in nodes):
            raise ValueError("Backend C ainda não aceita declarações extern")
        if any(isinstance(n, Struct) for n in nodes):
            raise ValueError("Backend C ainda não aceita estruturas")
        self.nodes = nodes
        self.functions = {name: f"fn_{i}" for i, name in enumerate(self.checker.functions)}
        self.globals = {name: (f"g_{i}", f"init_{i}")
                        for i, name in enumerate(self.checker.global_scope.types)}
        self.lines = []
        self.counter = 0
        self.indent = 0

    def line(self, text):
        self.lines.append("    " * self.indent + text)

    def temp(self, kind, expression):
        name = f"t_{self.counter}"
        self.counter += 1
        self.line(f"{ctype(kind)} {name} = {expression};")
        return name

    def expr(self, node, scope, symbols):
        kind = self.checker.expression(node, scope)
        ctype(kind)
        if isinstance(node, Literal):
            if type(node.value) is str:
                if "\0" in node.value:
                    raise ValueError("String com byte nulo não é suportada no backend C")
                value = '"' + "".join(f"\\{b:03o}" for b in node.value.encode("utf-8")) + '"'
            elif type(node.value) is bool:
                value = "true" if node.value else "false"
            elif type(node.value) is int:
                if not 0 <= node.value <= 9223372036854775807:
                    raise ValueError("Inteiro fora do intervalo de 64 bits do backend C")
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
            if self.checker.expression(node.left, scope) == "string" and node.op in ("==", "!="):
                expression = f"(strcmp({left}, {right}) {node.op} 0)"
            elif kind == "string" and node.op == "+":
                expression = f"text_add({left}, {right})"
            elif node.op == "/":
                expression = f"divide({left}, {right})"
            elif kind == "int" and node.op in ("+", "-", "*"):
                op = {"+": "add_i", "-": "sub_i", "*": "mul_i"}[node.op]
                expression = f"{op}({left}, {right})"
            else:
                expression = f"({left} {node.op} {right})"
            return self.temp(kind, expression)
        if isinstance(node, Call):
            args = [self.expr(arg, scope, symbols) for arg in node.args]
            if node.labels:
                if node.name not in self.checker.functions:
                    raise ValueError("Argumentos nomeados exigem função declarada")
                from callargs import argument_order
                order = argument_order(self.checker.functions[node.name].params, node.labels)
                args = [args[i] for i in order]
            if node.name == "len" and self.checker.expression(node.args[0], scope) == "string":
                expression = f"text_len({args[0]})"
            elif node.name == "sqrt":
                expression = f"root({args[0]})"
            elif node.name == "abs":
                expression = f"sub_i(0, {args[0]})" if kind == "int" else f"fabs({args[0]})"
                if kind == "int":
                    expression = f"({args[0]} < 0 ? {expression} : {args[0]})"
            elif node.name in self.functions:
                expression = f"{self.functions[node.name]}({', '.join(args)})"
            else:
                raise ValueError(f"Função não suportada no backend C: {node.name}")
            return self.temp(kind, expression)
        raise ValueError("Expressão não suportada no backend C")

    def statements(self, nodes, scope, symbols, main=False):
        for node in nodes:
            if isinstance(node, Assign):
                kind = self.checker.expression(node.value, scope)
                value = self.expr(node.value, scope, symbols)
                if node.declared:
                    scope.types[node.name] = node.type_name or kind
                    if main:
                        name, flag = self.globals[node.name]
                    else:
                        name, flag = f"v_{self.counter}", None
                        self.counter += 1
                        self.line(f"{ctype(kind)} {name};")
                    symbols[node.name] = (name, flag)
                name, flag = symbols[node.name]
                self.line(f"{name} = {value};")
                if flag:
                    self.line(f"{flag} = true;")
            elif isinstance(node, Print):
                kind = self.checker.expression(node.value, scope)
                value = self.expr(node.value, scope, symbols)
                if kind == "int":
                    self.line(f'printf("%" PRId64 "\\n", {value});')
                elif kind == "string":
                    self.line(f'puts({value});')
                elif kind == "float":
                    self.line(f'printf("%.17g\\n", {value});')
                else:
                    self.line(f'puts({value} ? "true" : "false");')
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
            elif isinstance(node, For):
                call = node.iterable
                if not isinstance(call, Call) or call.name != "range" or call.labels:
                    raise ValueError("Backend C aceita for apenas sobre range")
                bounds = [self.expr(arg, scope, symbols) for arg in call.args]
                start, end = ("INT64_C(0)", bounds[0]) if len(bounds) == 1 else bounds
                self.line(f'if ({end} > {start} && (uint64_t){end} - (uint64_t){start} > UINT64_C(100000)) fail("range too large");')
                name = f"v_{self.counter}"
                self.counter += 1
                self.line(f"for (int64_t {name} = {start}; {name} < {end}; {name} = add_i({name}, 1)) {{")
                self.indent += 1
                inner = Scope(scope)
                inner.types[node.name] = "int"
                local = symbols.copy()
                local[node.name] = (name, None)
                self.statements(node.body, inner, local)
                self.indent -= 1
                self.line("}")
            elif isinstance(node, (Break, Continue)):
                self.line("break;" if isinstance(node, Break) else "continue;")
            elif isinstance(node, While):
                self.line("while (true) {")
                self.indent += 1
                condition = self.expr(node.condition, scope, symbols)
                self.line(f"if (!{condition}) break;")
                self.statements(node.body, Scope(scope), symbols.copy())
                self.indent -= 1
                self.line("}")
            elif isinstance(node, Return):
                value = self.expr(node.value, scope, symbols)
                self.line(f"return {value};")
            else:
                raise ValueError("Comando não suportado no backend C")

    def emit(self):
        self.line(PRELUDE)
        for name, (symbol, flag) in self.globals.items():
            self.line(f"static {ctype(self.checker.global_scope.types[name])} {symbol};")
            self.line(f"static bool {flag} = false;")
        for name, fn in self.checker.functions.items():
            params = ", ".join(ctype(t) for _, t in fn.params) or "void"
            self.line(f"static {ctype(fn.result_type)} {self.functions[name]}({params});")
        for name, fn in self.checker.functions.items():
            params = ", ".join(f"{ctype(t)} p_{i}" for i, (_, t) in enumerate(fn.params)) or "void"
            self.line(f"static {ctype(fn.result_type)} {self.functions[name]}({params}) {{")
            self.indent += 1
            scope = Scope(self.checker.global_scope)
            scope.types.update(fn.params)
            symbols = self.globals.copy()
            symbols.update({p: (f"p_{i}", None) for i, (p, _) in enumerate(fn.params)})
            self.statements(fn.body, scope, symbols)
            self.indent -= 1
            self.line("}")
        self.line("int main(void) {")
        self.indent += 1
        self.statements([n for n in self.nodes if not isinstance(n, Function)], Scope(), {}, main=True)
        self.line("return 0;")
        self.indent -= 1
        self.line("}")
        return "\n".join(self.lines) + "\n"


def emit_c(nodes):
    return NativeEmitter(nodes).emit()


def build(c_source, output):
    compiler = next((p for name in ("clang", "gcc", "cc", "cl") if (p := which(name))), None)
    if not compiler:
        raise ValueError("Nenhum compilador C encontrado. Use --emit-c para salvar o código C.")
    output = Path(output).resolve()
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / "mini.c"
        source.write_text(c_source, encoding="utf-8")
        if Path(compiler).stem.lower() == "cl":
            command = [compiler, "/nologo", "/std:c11", str(source), f"/Fe:{output}"]
        else:
            command = [compiler, "-std=c11", str(source), "-o", str(output), "-lm"]
        result = subprocess.run(command, cwd=temp, capture_output=True, text=True)
        if result.returncode:
            raise ValueError("Falha no compilador C:\n" + result.stderr + result.stdout)







