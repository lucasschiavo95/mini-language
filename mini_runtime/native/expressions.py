"""Expression and display emission for the C backend."""
import math

from mini_runtime.frontend.ast_nodes import Binary, Literal, Variable
from mini_runtime.frontend.callargs import argument_order
from mini_runtime.frontend.enums import constant_variant
from mini_runtime.frontend.lowering import BLOCK_VALUE, COLLECTED, ITEM, joined
from mini_runtime.native.builtins import BUILTIN_CALLS, OPTIONAL, VARIANT_TAGS
from mini_runtime.native.types import box, c_name, c_string, ctype, key_field, member_field, order_text, unbox
from mini_runtime.runtime.errors import hide_module_prefix
from mini_runtime.runtime.numeric import INT_MAX, INT_MIN
from mini_runtime.semantics.builtin_catalog import COPY, JSON_READ, ZIP
from mini_runtime.semantics.builtin_signatures import JSON_WRITERS
from mini_runtime.semantics.checker_json import literal_type
from mini_runtime.semantics.typesystem import FUNCTIONAL, PRIMITIVES, collection, is_list, is_tuple, merge_types, split_type, tuple_name

SCALARS = ("int", "float", "bool")
INTEGER_HELPERS = {"+": "add_i", "-": "sub_i", "*": "mul_i", "%": "mod_i", "//": "idiv_i", "<<": "shl_i", ">>": "shr_i"}
BITS = ("&", "|", "^")


class NativeExpressions:
    def kind(self, node, scope):
        return self.checker.expression(node, scope)

    def pure_text(self, node, scope):
        if isinstance(node, (Literal, Variable)):
            return self.kind(node, scope) == "string"
        return (isinstance(node, Binary) and node.op == "+"
                and self.pure_text(node.left, scope) and self.pure_text(node.right, scope))

    def display(self, kind, value, quoted=False):
        """Print a value like the VM does, without a line break."""
        base, args = split_type(kind)
        if kind == "int":
            self.line(f"print_int_inline({value});")
        elif kind == "float":
            self.line(f"print_float_inline({value});")
        elif kind == "bool":
            self.line(f'put({value} ? "true" : "false");')
        elif kind == "string":
            self.line(f"print_repr_text({value});" if quoted else f"put({value});")
        elif kind == "json":
            self.parts.update(dict.fromkeys(OPTIONAL["json"]))
            self.line(f"put(json_text({value}));")
        elif base in ("list", "dict", "set"):
            self.display_collection(base, args, value)
        elif base == "Frozen" and not quoted:
            self.line('put("Frozen(");')
            self.display(args[0], value)
            self.line('put(")");')
        elif base in ("Option", "Result"):
            self.display_variant(base, args, value)
        elif base == "fn":
            self.line(f"put({value}->label);")
        elif kind == "?":
            self.line('stop("Valor inválido");')
        elif self.checker.declared_type(kind):
            # A function for each type lets a value hold others of the same type.
            self.line(f"{self.printers.setdefault(kind, f'show_{len(self.printers)}')}({value});")
        else:
            raise ValueError(f"Impressão nativa de {kind} neste contexto não suportada")

    def is_generic(self, kind):
        """Tell whether every use of a type shares one C structure, whose fields can hold values of any type."""
        return split_type(kind)[0] in self.checker.type_params

    def read_field(self, owner, kind, place):
        """Return the C expression of a field of a structure or variant, given the types of both."""
        return unbox(kind, place) if self.is_generic(owner) else place

    def field_value(self, owner, kind, value):
        """Return a value as the fields of a structure or variant keep it."""
        return box(kind, value) if self.is_generic(owner) else value

    def display_fields(self, owner, name, fields, place, bare=False):
        """Print the name and the fields of a structure or variant, whose brackets may be left out if empty."""
        apart = is_tuple(owner)
        name, labels = ("", [""] * len(fields)) if apart else (name, [f"{field}=" for field in fields])
        if bare and not fields:
            self.line(f'put("{name}");')
            return
        self.line(f'put("{name}(");')
        for i, (field, kind) in enumerate(fields.items()):
            self.line(f'put("{", " if i else ""}{labels[i]}");')
            self.display(kind, self.read_field(owner, kind, f"{place}f_{field}"), quoted=apart)
        self.line('put(")");')

    def display_collection(self, base, args, value):
        index = self.unique("display")
        opening, closing = "[]" if base == "list" else "{}"
        if base != "list":
            self.line(f"dict_pack({value});")
        if base == "set":
            self.line(f'if (!{value}->len) put("set()"); else put("{{");')
        else:
            self.line(f'put("{opening}");')
        with self.braces(f"for (size_t {index} = 0; {index} < {value}->len; ++{index}) {{"):
            self.line(f'if ({index}) put(", ");')
            entry = f"{value}->items[{index}]"
            if base == "list":
                self.display(args[0], self.temp(args[0], unbox(args[0], entry)), True)
            else:
                key = self.temp(args[0], unbox(args[0], f"{entry}.key"))
                item = self.temp(args[1], unbox(args[1], f"{entry}.value")) if base == "dict" else None
                self.display(args[0], key, True)
                if base == "dict":
                    self.line('put(": ");')
                    self.display(args[1], item, True)
        self.line(("if (%s->len) " % value if base == "set" else "") + f'put("{closing}");')

    def display_variant(self, base, args, value):
        self.line(f'if ({value}->tag == 0) put("Nothing");')
        labels = ("Some",) if base == "Option" else ("Ok", "Err")
        for label, inner in zip(labels, args):
            with self.braces(f"else if ({value}->tag == {VARIANT_TAGS[label]}) {{"):
                self.line(f'put("{label}(");')
                if inner == "?":
                    self.line('stop("Valor inválido");')
                else:
                    self.display(inner, self.temp(inner, unbox(inner, f"{value}->value")))
                self.line('put(")");')
        self.line('else stop("Valor inválido");')

    def expr(self, node, scope, symbols):
        """Emit an expression and return the C name that holds its value."""
        kind = self.kind(node, scope)
        ctype(kind)  # Reject unsupported types before emitting anything.
        with self.at(node.token):
            if kind != "json" or not literal_type(node):
                return self.visit_node("expr_", node, kind, scope, symbols)
            # The literal is the json of its list or dictionary.
            self.parts.update(dict.fromkeys(OPTIONAL["json"]))
            held = literal_type(node)
            value = self.visit_node("expr_", node, held, scope, symbols)
            return self.temp(kind, f"json_{split_type(held)[0]}({value})")

    def expr_ListLiteral(self, node, kind, scope, symbols):
        _, types = split_type(kind)
        result = self.temp(kind, f"list_new({len(node.items)})")
        for i, item in enumerate(node.items):
            value = self.expr(item, scope, symbols)
            self.line(f"{result}->items[{i}].{member_field(types[0])} = {value};")
        return result

    def expr_CollectionLoop(self, node, kind, scope, symbols):
        _, types = split_type(kind)
        result = self.temp(kind, "list_new(0)" if node.base == "list" else f"dict_new({key_field(types[0])})")
        self.visit_node("emit_", node.loop, scope, {**symbols, COLLECTED: (result, types)})
        return result

    def expr_DictLiteral(self, node, kind, scope, symbols):
        _, (key_type, value_type) = split_type(kind)
        result = self.temp(kind, f"dict_new({key_field(key_type)})")
        for key, value in node.items:
            k = self.expr(key, scope, symbols)
            v = self.expr(value, scope, symbols)
            self.line(f"dict_put({result}, {key_field(key_type)}, {box(key_type, k)}, {box(value_type, v)});")
        return result

    def expr_If(self, node, kind, scope, symbols):
        """Emit the statement with a variable that receives the value of the block that runs."""
        result = self.temp(kind, "0")
        self.visit_node("emit_", node, scope, {**symbols, BLOCK_VALUE: result})
        self.root_pointer(result, kind)
        return result

    expr_Match = expr_If

    def expr_Item(self, node, kind, scope, symbols):
        return symbols[f"{ITEM}{node.position}"]

    def expr_Index(self, node, kind, scope, symbols):
        value = self.expr(node.value, scope, symbols)
        owner = self.kind(node.value, scope)
        if is_tuple(owner):
            return self.temp(kind, self.read_field(owner, kind, f"{value}->f_{node.index.value}"))
        index = self.expr(node.index, scope, symbols)
        base, types = collection(self.kind(node.value, scope))
        if base == "string":
            return self.temp(kind, f"text_at({value}, {index})")
        if base == "dict":
            return self.temp(kind, unbox(kind, f"dict_get({value}, {key_field(types[0])}, {box(types[0], index)})"))
        return self.temp(kind, unbox(kind, f"{value}->items[list_index({value}, {index})]"))

    def expr_Slice(self, node, kind, scope, symbols):
        args = [self.expr(part, scope, symbols) for part in (node.value, node.start, node.end)]
        return self.temp(kind, BUILTIN_CALLS["slice"](kind, [kind, "int", "int"], args))

    def variant_tag(self, node, scope):
        """Return the position and the fields of the variant that a case selects."""
        variants = self.checker.enums[self.checker.declared_type(self.kind(node.value, scope))]
        return list(variants).index(node.variant), list(variants[node.variant])

    def expr_IsVariant(self, node, kind, scope, symbols):
        tag, _ = self.variant_tag(node, scope)
        return self.temp(kind, f"({self.expr(node.value, scope, symbols)}->tag == {tag})")

    def expr_VariantField(self, node, kind, scope, symbols):
        tag, fields = self.variant_tag(node, scope)
        place = f"{self.expr(node.value, scope, symbols)}->as.v_{tag}.f_{fields[node.position]}"
        return self.temp(kind, self.read_field(self.kind(node.value, scope), kind, place))

    def expr_Member(self, node, kind, scope, symbols):
        constructor = constant_variant(node, self.checker.enums)
        if constructor:
            return self.temp(kind, f"{self.constructor_symbol(constructor)}()")
        place = f"{self.expr(node.value, scope, symbols)}->f_{node.name}"
        return self.temp(kind, self.read_field(self.kind(node.value, scope), kind, place))

    def expr_Literal(self, node, kind, scope, symbols):
        value = node.value
        if kind == "string":
            if "\0" in value:
                raise ValueError("String com byte nulo não é suportada no backend C")
            return self.temp(kind, c_string(value))
        if kind == "bool":
            return self.temp(kind, "true" if value else "false")
        if kind == "int":
            if value == INT_MIN:
                return self.temp(kind, "INT64_MIN")
            if not INT_MIN < value <= INT_MAX:
                raise ValueError("Inteiro fora do intervalo de 64 bits do backend C")
            return self.temp(kind, f"INT64_C({value})")
        if not math.isfinite(value):
            raise ValueError("Float não finito no backend C")
        return self.temp(kind, repr(value))

    def expr_Variable(self, node, kind, scope, symbols):
        name, flag = symbols[node.name]
        if flag:
            message = c_string(f"Variável não definida: {hide_module_prefix(node.name)}")
            self.line(f"if (!{flag}) fail({message});")
        return self.temp(kind, name)

    def expr_Unary(self, node, kind, scope, symbols):
        value = self.expr(node.operand, scope, symbols)
        if node.op == "?":
            with self.braces(f"if ({value}->tag == 3 || {value}->tag == 0) {{"):
                self.leave_function(value)
            return self.temp(kind, unbox(kind, f"{value}->value"))
        if node.op == "not":
            return self.temp(kind, f"!{value}")
        if node.op == "~":
            return self.temp(kind, f"~{value}")
        return self.temp(kind, f"sub_i(0, {value})" if kind == "int" else f"-{value}")

    def expr_Interpolation(self, node, kind, scope, symbols):
        return self.expr(joined(node), scope, symbols)

    def expr_Binary(self, node, kind, scope, symbols):
        left = self.expr(node.left, scope, symbols)
        if node.op in ("and", "or"):
            result = self.temp("bool", left)
            with self.braces(f"if ({'' if node.op == 'and' else '!'}{result}) {{"):
                self.line(f"{result} = {self.expr(node.right, scope, symbols)};")
            return result
        right = self.expr(node.right, scope, symbols)
        if is_list(kind):
            return self.temp(kind, f"list_join({left}, {right})")
        operands = self.kind(node.left, scope), self.kind(node.right, scope)
        if node.op == "in":
            return self.membership(*operands, left, right)
        result = self.temp(kind, self.binary_expression(node.op, kind, operands, left, right))
        if kind == "string" and self.text_temporaries is not None:
            self.text_temporaries.append(result)
        return result

    def membership(self, item_kind, container_kind, item, container):
        base, types = collection(container_kind)
        if base == "string":
            return self.temp("bool", f"(strstr({container}, {item}) != NULL)")
        if types[0] == "?":
            return self.temp("bool", "false")
        if base in ("dict", "set"):
            return self.temp("bool", f"(dict_find({container}, {box(types[0], item)}) != NO_ENTRY)")
        return self.temp("bool", f"({self.position(types[0], item_kind, container, item)} >= 0)")

    def position(self, kind, item_kind, container, item):
        """Emit a search in a list and return the C name of the position of the element, or -1."""
        common = merge_types(item_kind, kind)
        found, index = self.temp("int", "-1"), self.unique("idx")
        with self.braces(f"for (size_t {index} = 0; {found} < 0 && {index} < {container}->len; ++{index}) {{"):
            element = self.temp(kind, unbox(kind, f"{container}->items[{index}]"))
            self.line(f"if ({self.equality.compare(common, element, item)}) {found} = (int64_t){index};")
        return found

    def find(self, kind, types, args):
        if types[0] == "string":
            position = f"text_find({', '.join(args)})"
        else:
            element = split_type(types[0])[1][0]
            position = "-1" if element == "?" else self.position(element, types[1], *args)
        return self.temp(kind, f"position_option({position})")

    def binary_expression(self, op, kind, operands, left, right):
        if op in ("==", "!="):
            if operands[0] == "string":
                return f"(strcmp({left}, {right}) {op} 0)"
            if operands[0] not in SCALARS:
                common = merge_types(*operands)
                if common is None:
                    raise ValueError("Tipos incompatíveis na comparação nativa")
                equal = self.equality.compare(common, left, right)
                return equal if op == "==" else f"(!{equal})"
        if operands[0] == "string":
            return f"text_add({left}, {right})" if op == "+" else f"(strcmp({left}, {right}) {op} 0)"
        if is_tuple(operands[0]):
            return f"(tuple_order({order_text(operands[0])}, {left}, {right}) {op} 0)"
        if op == "/":
            return f"divide({left}, {right})"
        if op in BITS:
            return f"({left} {op} {right})"
        if kind == "int":
            return f"{INTEGER_HELPERS[op]}({left}, {right})"
        if kind == "float":
            return f"mod_f({left}, {right})" if op == "%" else f"checked_f({left} {op} {right})"
        return f"({left} {op} {right})"

    def expr_Call(self, node, kind, scope, symbols):
        name, call = node.name, self.value_call(node, scope, symbols)
        if call:
            return self.temp(kind, call)
        if name in self.checker.functions or self.checker.constructor(node, name):
            return self.temp(kind, self.function_call(node, scope, symbols))
        if name == JSON_READ:
            source, wanted = node.args
            self.parts.update(dict.fromkeys(OPTIONAL[name]))
            return self.temp(kind, self.json_readers.result(wanted.value, self.kind(source, scope), self.expr(source, scope, symbols)))
        args = [self.expr(arg, scope, symbols) for arg in node.args]
        types = [self.kind(arg, scope) for arg in node.args]
        if name == "error_info":
            return self.error_info(kind, *args)
        if name in ("freeze", "thaw"):
            return self.temp(kind, self.clones.copy(
                types[0] if name == "freeze" else split_type(types[0])[1][0], args[0]))
        if name == COPY:
            return self.temp(kind, self.copy_call(kind, node.labels[1:], args))
        if name in FUNCTIONAL:
            return self.functional_call(name, kind, types, args)
        if name == "find":
            return self.find(kind, types, args)
        self.parts.update(dict.fromkeys(OPTIONAL.get(name, ())))
        if name == ZIP:
            return self.zip_call(kind, *args)
        if name in ("append", "insert"):
            self.refuse_cycle(types[0], args[0], args[-1])
        if name in JSON_WRITERS:
            return self.temp(kind, (self.json.stringify if kind == "string" else self.json.convert)(types[0], args[0]))
        if name not in BUILTIN_CALLS:
            raise ValueError(f"Função não suportada no backend C: {name}")
        if name == "unwrap" and types[0].startswith("Result["):
            self.show_failure(split_type(types[0])[1][-1], args[0])
        return self.temp(kind, BUILTIN_CALLS[name](kind, types, args))

    def show_failure(self, kind, result):
        """Stop with the text of an error that is not a basic value, which only its type can write."""
        if kind in PRIMITIVES or kind == "?":
            return
        with self.braces(f"if ({result}->tag == {VARIANT_TAGS['Err']}) {{"):
            self.line('put_start("unwrap falhou: Err(");')
            self.display(kind, self.temp(kind, unbox(kind, f"{result}->value")))
            self.line('put_fail(")");')

    def zip_call(self, kind, first, second):
        """Emit the loop that joins two lists in a list of tuples, whose fields keep values as a list does."""
        result = self.temp(kind, f"list_new({first}->len < {second}->len ? {first}->len : {second}->len)")
        index = self.unique("idx")
        with self.braces(f"for (size_t {index} = 0; {index} < {result}->len; ++{index}) {{"):
            created = f"{self.constructor_symbol(tuple_name(2))}({first}->items[{index}], {second}->items[{index}])"
            self.line(f"{result}->items[{index}].p = {created};")
        return result

    def constructor_symbol(self, name):
        if name in self.checker.structs:
            return f"new{c_name(name)}"
        enum, _, variant = name.rpartition(".")
        return f"variant{c_name(enum)}_{list(self.checker.enums[enum]).index(variant)}"

    def function_call(self, node, scope, symbols):
        """Return the C call of a function, structure or variant of the program."""
        name = node.name
        args = [self.expr(arg, scope, symbols) for arg in node.args]
        types = [self.kind(arg, scope) for arg in node.args]
        functions = self.checker.functions
        constructor = None if name in functions else self.checker.constructor(node, name)
        if node.labels:
            params = functions[name].params if name in functions else list(constructor[1].items())
            order = argument_order(params, node.labels)
            args, types = [args[i] for i in order], [types[i] for i in order]
        if constructor:
            symbol = self.constructor_symbol(name)
            args = [self.field_value(constructor[0], item, value) for item, value in zip(types, args)]
        else:
            symbol = self.specialize(name, types, getattr(node, "full_type", None)) if functions[name].type_params else self.functions[name]
        return f"{symbol}({', '.join(args)})"

    def copy_call(self, kind, names, args):
        """Return the C call that copies a list, dictionary or structure, given the new fields of a structure."""
        source, changes = args[0], dict(zip(names, args[1:]))
        base = split_type(kind)[0]
        if base in ("list", "dict", "set"):
            return f"{'list' if base == 'list' else 'dict'}_clone({source})"
        fields = self.checker.fields_of(kind)
        values = [self.field_value(kind, inner, changes[name]) if name in changes else f"{source}->f_{name}"
                  for name, inner in fields.items()]
        return f"{self.constructor_symbol(base)}({', '.join(values)})"

    def error_info(self, kind, code, message):
        result = self.temp(kind, "dict_new(\"s\")")
        for key, value in (("code", code), ("message", message)):
            self.line(f"dict_put({result}, \"s\", {box('string', c_string(key))}, {box('string', value)});")
        return result
