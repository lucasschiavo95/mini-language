import operator

from typesystem import BUILTINS, Record, builtin_call, matches, bind_type, substitute, value_type


BINARY = {
    "ADD": operator.add, "SUB": operator.sub, "MUL": operator.mul, "DIV": operator.truediv,
    "EQ": operator.eq, "NE": operator.ne, "LT": operator.lt, "LE": operator.le,
    "GT": operator.gt, "GE": operator.ge,
}


class MiniRuntimeError(ValueError):
    def __init__(self, message):
        super().__init__(message)
        self.frames = []

    def add_frame(self, name, token):
        if token:
            self.frames.append(f"em {name} (linha {token.line}, coluna {token.col})")

    def __str__(self):
        return super().__str__() + "".join("\n  " + frame for frame in self.frames)


def check_type(name, value, annotation):
    if annotation and not matches(value, annotation):
        raise ValueError(f"'{name}' exige {annotation}, recebeu {type(value).__name__}")


def validate_mutation(environments):
    # Check the whole live object graph, including caller frames and aliases.
    visited, visiting, scopes = set(), set(), set()

    def visit(value):
        if type(value) not in (list, dict) and not isinstance(value, (Record,)):
            from typesystem import Variant
            if not isinstance(value, Variant):
                return
        identity = id(value)
        if identity in visiting:
            raise ValueError("Coleções cíclicas não são permitidas")
        if identity in visited:
            return
        visiting.add(identity)
        if isinstance(value, Record):
            children = value.values.values()
        elif type(value) is dict:
            children = value.values()
        elif type(value) is list:
            children = value
        else:
            children = (value.value,)
        for child in children:
            visit(child)
        if isinstance(value, Record) and value.field_types:
            for name, annotation in value.field_types.items():
                check_type(name, value.values[name], annotation)
        visiting.remove(identity)
        visited.add(identity)

    for env in environments:
        while env is not None and id(env) not in scopes:
            scopes.add(id(env))
            for value in env.values.values():
                visit(value)
            for name, annotation in env.types.items():
                check_type(name, env.values[name], annotation)
            env = env.parent


def validate_append(environments, target, item):
    """Check a scalar append against every live type constraint on the list."""
    from typesystem import Variant, split_type
    seen, scopes = set(), set()

    def visit(value, annotation=None):
        if type(value) in (int, float, bool, str) or value is None:
            return
        if value is target:
            if annotation:
                base, args = split_type(annotation)
                if base == "list" and len(args) == 1:
                    if not matches(item, args[0]):
                        raise ValueError(f"lista exige {annotation}, elemento recebeu {type(item).__name__}")
            return
        key = (id(value), annotation)
        if key in seen:
            return
        seen.add(key)
        base, args = split_type(annotation) if annotation else ("", [])
        if type(value) is list:
            inner = args[0] if base == "list" and len(args) == 1 else None
            for child in value:
                visit(child, inner)
        elif type(value) is dict:
            inner = args[1] if base == "dict" and len(args) == 2 else None
            for child in value.values():
                visit(child, inner)
        elif isinstance(value, Record):
            for name, child in value.values.items():
                visit(child, (value.field_types or {}).get(name))
        elif isinstance(value, Variant):
            inner = None
            if base == "Option" and args and value.tag == "Some":
                inner = args[0]
            elif base == "Result" and len(args) == 2:
                inner = args[0 if value.tag == "Ok" else 1]
            visit(value.value, inner)

    for env in environments:
        while env is not None and id(env) not in scopes:
            scopes.add(id(env))
            for name, value in env.values.items():
                visit(value, env.types.get(name))
            env = env.parent


def boolean(value):
    if type(value) is not bool:
        raise ValueError("Condição exige bool")
    return value


class Environment:
    def __init__(self, parent=None):
        self.parent = parent
        self.values = {}
        self.types = {}

    def owner(self, name):
        if name in self.values:
            return self
        return self.parent.owner(name) if self.parent else None

    def load(self, name):
        owner = self.owner(name)
        if owner is None:
            raise ValueError(f"Variável não definida: {name}")
        return owner.values[name]

    def declare(self, name, value, annotation):
        if name in self.values:
            raise ValueError(f"Variável já declarada: {name}")
        check_type(name, value, annotation)
        self.values[name] = value
        self.types[name] = annotation

    def store(self, name, value):
        owner = self.owner(name)
        if owner is None:
            self.declare(name, value, None)
        else:
            check_type(name, value, owner.types[name])
            owner.values[name] = value


def execute(instructions, max_steps=100_000, state=None, task_depth=0, cancel_event=None, trace=None, limits=None, budget=None):
    from limits import Budget, Limits
    owner = budget is None
    if owner:
        budget = Budget(limits or Limits(max_steps=None if max_steps == 0 else max_steps))
    if state is None:
        state = {}
    globals_ = state.setdefault("globals", Environment())
    functions = state.setdefault("functions", {})
    structures = state.setdefault("structures", {})
    externals = state.setdefault("externals", {})
    builtin_context = {**state, '_budget': budget, '_cancel_event': cancel_event}
    active_envs = {}

    def run(code, env, depth=0, type_bindings=None):
        active_envs[depth] = env
        try:
            return run_frame(code, env, depth, type_bindings)
        finally:
            active_envs.pop(depth, None)

    def run_frame(code, env, depth, type_bindings):
        type_bindings = type_bindings or {}
        if depth > budget.limits.max_depth:
            raise ValueError("Limite de chamadas atingido")
        stack = []
        iterators = []
        pc = 0
        while pc < len(code):
            index = pc
            op = None
            args = []
            try:
                if cancel_event is not None and cancel_event.is_set():
                    raise ValueError("Tarefa cancelada")
                budget.tick()
                op, *args = code[pc]
                if trace is not None:
                    trace(code.locations[index], op, env, depth, id(code), index)
                pc += 1
                if op == "PUSH":
                    stack.append(args[0])
                elif op == "LOAD":
                    stack.append(env.load(args[0]))
                elif op == "DECLARE":
                    env.declare(args[0], stack.pop(), substitute(args[1], type_bindings))
                elif op == "STORE":
                    env.store(args[0], stack.pop())
                elif op == "ENTER":
                    env = Environment(env)
                    active_envs[depth] = env
                elif op == "LEAVE":
                    env = env.parent
                    active_envs[depth] = env
                elif op == "UNWIND":
                    for _ in range(args[0]):
                        if env.parent is None:
                            raise ValueError("Escopo inválido")
                        env = env.parent
                    active_envs[depth] = env
                elif op == "ITER_INIT":
                    value = stack.pop()
                    if type(value) not in (list, dict, str):
                        raise ValueError("for exige lista, dicionário ou string")
                    iterators.append(iter(list(value)))
                elif op == "ITER_NEXT":
                    try:
                        stack.append(next(iterators[-1]))
                    except StopIteration:
                        pc = args[0]
                elif op == "ITER_END":
                    iterators.pop()
                elif op == "SET_INDEX":
                    value, position, container = stack.pop(), stack.pop(), stack.pop()
                    if type(container) is list:
                        if type(position) is not int:
                            raise ValueError("Índice de lista exige int")
                        old = container[position]
                        container[position] = value
                        try:
                            validate_mutation(active_envs.values())
                        except ValueError:
                            container[position] = old
                            raise
                    elif type(container) is dict:
                        if type(position) not in (str, int, bool) or (
                            container and type(position) is not type(next(iter(container)))
                        ):
                            raise ValueError("Tipo de chave inválido")
                        exists = position in container
                        old = container.get(position)
                        container[position] = value
                        try:
                            validate_mutation(active_envs.values())
                        except ValueError:
                            if exists:
                                container[position] = old
                            else:
                                del container[position]
                            raise
                    else:
                        raise ValueError("Atribuição por índice exige lista ou dicionário")
                elif op == "DEF":
                    functions[args[0]] = args[1]
                elif op == "EXTERN":
                    externals[args[0]] = args[1:]
                elif op == "STRUCT":
                    structures[args[0]] = args[1]
                elif op == "FIELD":
                    value = stack.pop()
                    if not isinstance(value, Record) or args[0] not in value.values:
                        raise ValueError(f"Campo não encontrado: {args[0]}")
                    stack.append(value.values[args[0]])
                elif op == "DICT":
                    count = args[0]
                    pairs = stack[-2 * count:] if count else []
                    if count:
                        del stack[-2 * count:]
                    result = {}
                    key_type = None
                    for i in range(0, len(pairs), 2):
                        key, value = pairs[i:i + 2]
                        if type(key) not in (str, int, bool) or (key_type and type(key) is not key_type):
                            raise ValueError("Chaves devem ter o mesmo tipo: string, int ou bool")
                        key_type = type(key)
                        result[key] = value
                    stack.append(result)
                elif op == "LIST":
                    count = args[0]
                    values = stack[-count:] if count else []
                    if count:
                        del stack[-count:]
                    stack.append(values)
                elif op == "INDEX":
                    position, value = stack.pop(), stack.pop()
                    if type(value) is dict:
                        if type(position) not in (str, int, bool):
                            raise ValueError("Chave inválida")
                        if value and type(position) is not type(next(iter(value))):
                            raise ValueError("Tipo de chave inválido")
                        if position not in value:
                            raise ValueError(f"Chave não encontrada: {position}")
                    elif type(value) not in (str, list) or type(position) is not int:
                        raise ValueError("Índice exige lista ou string e índice inteiro")
                    stack.append(value[position])
                elif op in ("CALL", "CALL_NAMED"):
                    name, count = args[:2]
                    values = stack[-count:] if count else []
                    if count:
                        del stack[-count:]
                    if op == "CALL_NAMED":
                        from callargs import argument_order
                        if name in functions:
                            params = functions[name].params
                        elif name in externals:
                            params = externals[name][0]
                        elif name in structures:
                            params = structures[name]
                        else:
                            raise ValueError("Argumentos nomeados exigem função ou estrutura declarada")
                        values = [values[i] for i in argument_order(params, args[2])]
                    if name == "spawn":
                        from copy import deepcopy
                        from tasks import Task
                        from compiler import Code
                        if (len(values) != 2 or type(values[0]) is not str or values[0] not in functions
                                or len(functions[values[0]].params) != 1):
                            raise ValueError("spawn exige função Mini com um parâmetro")
                        if task_depth >= 2:
                            raise ValueError("Limite de profundidade de tarefas atingido")
                        target, value = values
                        fn = functions[target]
                        bindings = {}
                        if fn.params[0][1] and not bind_type(value_type(value), fn.params[0][1], fn.type_params, bindings):
                            raise ValueError("Argumento incompatível com a tarefa")
                        for variable in fn.type_params:
                            bindings.setdefault(variable, "?")
                        result_type = substitute(fn.result_type, bindings) or "?"
                        snapshot = deepcopy({"globals": globals_, "functions": functions, "structures": structures,
                                             "externals": externals, "argv": state.get("argv", [])})
                        value = deepcopy(value)
                        token = code.locations[index]

                        def work(event, target=target, value=value, snapshot=snapshot, token=token):
                            fragment = Code()
                            fragment.extend([("PUSH", value), ("CALL", target, 1), ("DECLARE", "$result", None)])
                            fragment.locations.extend([token] * 3)
                            execute(fragment, state=snapshot, budget=budget,
                                    task_depth=task_depth + 1, cancel_event=event)
                            return snapshot["globals"].values["$result"]

                        stack.append(Task(result_type, work, budget))
                        continue
                    if name in ("join_task", "cancel_task"):
                        from tasks import Task
                        if len(values) != 1 or not isinstance(values[0], Task):
                            raise ValueError(f"{name} exige Task")
                        stack.append(values[0].join() if name == "join_task" else values[0].cancel())
                        continue
                    if name == "append":
                        if len(values) != 2 or type(values[0]) is not list:
                            raise ValueError("append exige lista e elemento")
                        values[0].append(values[1])
                        try:
                            if type(values[1]) in (int, float, bool, str):
                                validate_append(active_envs.values(), values[0], values[1])
                            else:
                                validate_mutation(active_envs.values())
                        except ValueError:
                            values[0].pop()
                            raise
                        stack.append(True)
                        continue
                    if name == "parallel_map":
                        if len(values) != 2 or type(values[0]) is not str or type(values[1]) is not list:
                            raise ValueError("parallel_map exige nome de função e lista")
                        target, items = values
                        if target not in functions or len(functions[target].params) != 1:
                            raise ValueError("parallel_map exige função Mini com um parâmetro")
                        if task_depth >= 2 or len(items) > 256:
                            raise ValueError("Limite de paralelismo atingido")
                        from concurrent.futures import ThreadPoolExecutor
                        from copy import deepcopy
                        from compiler import Code

                        def worker(item):
                            snapshot = deepcopy({"globals": globals_, "functions": functions,
                                                 "structures": structures, "externals": externals, "argv": state.get("argv", [])})
                            fragment = Code()
                            fragment.extend([("PUSH", item), ("CALL", target, 1), ("DECLARE", "$result", None)])
                            fragment.locations.extend([code.locations[index]] * 3)
                            execute(fragment, state=snapshot, budget=budget, task_depth=task_depth + 1, cancel_event=cancel_event)
                            return snapshot["globals"].values["$result"]

                        if not items:
                            stack.append([])
                        else:
                            with ThreadPoolExecutor(max_workers=min(budget.limits.max_workers, len(items))) as pool:
                                stack.append(list(pool.map(worker, values[1])))
                        continue
                    if name in externals:
                        from ffi import invoke
                        if budget.limits.policy:
                            budget.limits.policy.library(externals[name][2])
                        stack.append(invoke(externals[name], values))
                        continue
                    if name in structures:
                        fields = structures[name]
                        if count != len(fields):
                            raise ValueError(f"{name} espera {len(fields)} campos")
                        for (field, annotation), value in zip(fields, values):
                            check_type(field, value, annotation)
                        stack.append(Record(name, dict(zip((f for f, _ in fields), values)), dict(fields)))
                        continue
                    if name in BUILTINS:
                        stack.append(builtin_call(name, values, builtin_context))
                        continue
                    if name not in functions:
                        raise ValueError(f"Função não definida: {name}")
                    function = functions[name]
                    if count != len(function.params):
                        raise ValueError(f"'{name}' espera {len(function.params)} argumentos, recebeu {count}")
                    bindings = {}
                    for (_, annotation), value in zip(function.params, values):
                        if annotation and not bind_type(value_type(value), annotation, function.type_params, bindings):
                            raise ValueError(f"Argumento exige {substitute(annotation, bindings)}, recebeu {value_type(value)}")
                    for variable in function.type_params:
                        bindings.setdefault(variable, "?")
                    local = Environment(globals_)
                    for (param, annotation), value in zip(function.params, values):
                        local.declare(param, value, substitute(annotation, bindings))
                    result = run(function.code, local, depth + 1, bindings)
                    check_type(f"retorno de {name}", result, substitute(function.result_type, bindings))
                    stack.append(result)
                elif op == "RETURN":
                    return stack.pop()
                elif op == "NEG":
                    value = stack.pop()
                    if type(value) not in (int, float):
                        raise ValueError("Negação aritmética exige número")
                    stack.append(-value)
                elif op == "NOT":
                    stack.append(not boolean(stack.pop()))
                elif op == "CHECK_BOOL":
                    boolean(stack[-1])
                elif op in BINARY:
                    right, left = stack.pop(), stack.pop()
                    if op in ("EQ", "NE"):
                        if type(left) is not type(right) and not (
                            type(left) in (int, float) and type(right) in (int, float)
                        ):
                            raise ValueError("Tipos incompatíveis na comparação")
                    elif op == "ADD" and type(left) is str and type(right) is str:
                        pass
                    elif type(left) not in (int, float) or type(right) not in (int, float):
                        raise ValueError("Operação exige números ou duas strings para +")
                    stack.append(BINARY[op](left, right))
                elif op == "POP":
                    stack.pop()
                elif op == "PRINT":
                    value = stack.pop()
                    print(str(value).lower() if type(value) is bool else value)
                elif op == "JUMP":
                    pc = args[0]
                elif op == "JUMP_IF_FALSE":
                    if not boolean(stack.pop()):
                        pc = args[0]
                else:
                    raise ValueError(f"Instrução desconhecida: {op}")
            except MiniRuntimeError as error:
                if op in ("CALL", "CALL_NAMED"):
                    error.add_frame(args[0], code.locations[index])
                raise
            except (ValueError, ZeroDivisionError, OverflowError, IndexError) as error:
                token = code.locations[index]
                location = f"Linha {token.line}, coluna {token.col}: " if token else ""
                if token and token.source:
                    location = f"{token.source}: " + location
                raise MiniRuntimeError(location + str(error)) from None
        return None

    try:
        run(instructions, globals_)
        return globals_.values
    finally:
        if owner:
            budget.close()

























