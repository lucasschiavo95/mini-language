"""Conservative bytecode rewrites with control-flow relocation."""
from dataclasses import replace
import math

from mini_runtime.bytecode.verifier import jump_targets
from mini_runtime.frontend.compiler import Code
from mini_runtime.runtime.operations import BINARY, execute_binary

MAX_PASSES = 8
UNUSED_PAIRS = (("PUSH", "POP"), ("ENTER", "LEAVE"))


def small_constant(value):
    if type(value) is int:
        return value.bit_length() <= 128
    if type(value) is float:
        return math.isfinite(value)
    return type(value) is bool or (type(value) is str and len(value) <= 1024)


def optimize_code(code):
    code = optimize_nested(code)
    for _ in range(MAX_PASSES):
        size = len(code)
        code = rewrite(code)
        if len(code) == size:
            break
    return code


def optimize_nested(code):
    result = Code()
    for op, *args in code:
        if op == "DEF":
            args[1] = replace(args[1], code=optimize_code(args[1].code))
        elif op == "LAMBDA":
            args[0] = replace(args[0], code=optimize_code(args[0].code))
        elif op == "TRY":
            args[0], args[2], args[3] = (optimize_code(args[i]) for i in (0, 2, 3))
        result.append((op, *args))
    result.locations.extend(code.locations)
    return result


def rewrite(code):
    """Apply one pass; every rewrite makes the code shorter."""
    targets = {target for op, *args in code for target in jump_targets(op, args)}
    result, relocation = Code(), {}
    pc = 0
    while pc < len(code):
        size, replacement = simplify(code, pc, targets)
        relocation.update(dict.fromkeys(range(pc, pc + size), len(result)))
        if replacement is not None:
            result.append(replacement)
            result.locations.append(code.locations[pc + size - 1])
        pc += size
    relocation[len(code)] = len(result)
    for i, (op, *args) in enumerate(result):
        jumps = jump_targets(op, args)
        result[i] = (op, *(relocation[target] for target in jumps), *args[len(jumps):])
    return result


def simplify(code, pc, targets):
    """Return how many instructions to replace and what replaces them."""
    op, *args = code[pc]
    if op == "JUMP" and args[0] == pc + 1:
        return 1, None
    if pc + 1 < len(code) and pc + 1 not in targets:
        pair = op, code[pc + 1][0]
        if pair in UNUSED_PAIRS:
            return 2, None
        if pair == ("PUSH", "PUSH") and pc + 2 < len(code) and pc + 2 not in targets and code[pc + 2][0] in BINARY:
            result = folded(code[pc + 2][0], args[0], code[pc + 1][1])
            if result is not None:
                return 3, ("PUSH", result)
    return 1, code[pc]


def folded(op, left, right):
    if small_constant(left) and small_constant(right):
        try:
            result = execute_binary(op, left, right)
        except (ValueError, ArithmeticError, TypeError):
            return None  # The same error must happen at run time.
        if small_constant(result):
            return result
    return None
