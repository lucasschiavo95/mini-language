"""Expression and display emission for the C backend."""
from mini_runtime.frontend.parser import Binary, Call, Literal, Unary, Variable, ListLiteral, DictLiteral, Index, Member
from mini_runtime.semantics.typesystem import split_type
from mini_runtime.tooling.native_types import ctype, member_field, unbox, box, c_string


class NativeExpressions:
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
            if node.op == "?":
                self.line(f'if ({value}->tag == 3) {{')
                self.indent += 1
                self.finalizers()
                for resource in reversed(self.loop_resources):
                    self.line(f"list_discard({resource});")
                self.line("mini_roots = root_frame.prev;")
                self.line(f"return {value};")
                self.indent -= 1
                self.line("}")
                self.line(f'if ({value}->tag != 2) fail("expected Result");')
                return self.temp(kind, unbox(kind, f"{value}->value"))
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
            elif node.name in ("to_string", "to_int", "to_float"):
                source, value = arg_types[0], args[0]
                if node.name == "to_string" and source in ("int", "float", "bool", "string"):
                    converted = {"int": f"integer_text({value})",
                                 "float": f"float_text({value})",
                                 "bool": f'({value} ? "true" : "false")', "string": value}[source]
                    expression = f"variant_new(2, {box('string', converted)})"
                elif node.name in ("to_int", "to_float") and source == "bool":
                    message = "bool não é inteiro" if node.name == "to_int" else "bool não é número"
                    expression = f"variant_new(3, {box('string', c_string(message))})"
                elif node.name == "to_int" and source == "int":
                    expression = f"variant_new(2, {box('int', value)})"
                elif node.name == "to_int" and source in ("string", "float"):
                    helper = "text_to_int" if source == "string" else "float_to_int"
                    expression = f"{helper}({value})"
                elif node.name == "to_float" and source in ("int", "float"):
                    expression = f"variant_new(2, {box('float', f'(double){value}')})"
                elif node.name == "to_float" and source == "string":
                    expression = f"text_to_float({value})"
                else:
                    raise ValueError(f"{node.name} de {source} não é suportado no backend C")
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
            elif node.name in ("split_text", "join_text"):
                helper = "text_split" if node.name == "split_text" else "text_join"
                expression = f"{helper}({args[0]}, {args[1]})"
            elif node.name == "result_context":
                expression = f"result_context({args[0]}, {args[1]})"
            elif node.name == "parse_csv":
                expression = f"csv_parse({args[0]})"
            elif node.name == "format_csv":
                expression = f"csv_format({args[0]})"
            elif node.name in ("path_stem", "path_suffix"):
                expression = f"path_stem_text({args[0]}, {'true' if node.name == 'path_suffix' else 'false'})"
            elif node.name == "path_is_absolute":
                expression = f"path_absolute({args[0]})"
            elif node.name == "error_info":
                result = self.temp(kind, "dict_new('s')")
                self.line(f"dict_put({result}, {box('string', c_string('code'))}, {box('string', args[0])});")
                self.line(f"dict_put({result}, {box('string', c_string('message'))}, {box('string', args[1])});")
                return result
            elif node.name == "trim":
                expression = f"text_trim({args[0]})"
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
