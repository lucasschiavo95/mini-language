"""Conservative bytecode rewrites with control-flow relocation."""
from dataclasses import replace
import math

from mini_runtime.frontend.compiler import Code
from mini_runtime.runtime.operations import BINARY, execute_operator


def _targets(instruction):
    op, *args = instruction
    if op in ("JUMP", "JUMP_IF_FALSE", "ITER_NEXT"):
        return args[:1]
    if op == "LOOP_DISPATCH":
        return args[:2]
    return []


def _constant(value):
    if type(value) is int:
        return value.bit_length() <= 128
    if type(value) is float:
        return math.isfinite(value)
    return type(value) is bool or (type(value) is str and len(value) <= 1024)


def optimize_code(code):
    nested = Code()
    for instruction, location in zip(code, code.locations):
        op, *args = instruction
        if op == "DEF":
            args[1] = replace(args[1], code=optimize_code(args[1].code))
        elif op == "TRY":
            args[0], args[2], args[3] = (optimize_code(args[i]) for i in (0, 2, 3))
        nested.append((op, *args))
        nested.locations.append(location)
    code = nested
    for _ in range(8):
        targets = {t for instruction in code for t in _targets(instruction)}
        result, relocation = Code(), {}
        changed, pc = False, 0
        while pc < len(code):
            op = code[pc][0]
            count, replacement, location = 1, code[pc], code.locations[pc]
            if op == "JUMP" and code[pc][1] == pc + 1:
                count, replacement = 1, None
            elif pc + 1 < len(code) and pc + 1 not in targets:
                pair = (op, code[pc + 1][0])
                if pair in (("PUSH", "POP"), ("ENTER", "LEAVE")):
                    count, replacement = 2, None
                elif (pc + 2 < len(code) and pc + 2 not in targets and pair == ("PUSH", "PUSH")
                      and code[pc + 2][0] in BINARY):
                    a, b = code[pc][1], code[pc + 1][1]
                    if _constant(a) and _constant(b):
                        stack = [a, b]
                        try:
                            execute_operator(code[pc + 2][0], stack)
                        except (ValueError, ArithmeticError, TypeError):
                            pass
                        else:
                            if len(stack) == 1 and _constant(stack[0]):
                                count, replacement = 3, ("PUSH", stack[0])
                                location = code.locations[pc + 2]
            for old in range(pc, pc + count):
                relocation[old] = len(result)
            if replacement is not None:
                result.append(replacement)
                result.locations.append(location)
            if count != 1 or replacement is None:
                changed = True
            pc += count
        relocation[len(code)] = len(result)
        for i, instruction in enumerate(result):
            op, *args = instruction
            if op in ("JUMP", "JUMP_IF_FALSE", "ITER_NEXT"):
                args[0] = relocation[args[0]]
            elif op == "LOOP_DISPATCH":
                args[0], args[1] = relocation[args[0]], relocation[args[1]]
            result[i] = (op, *args)
        code = result
        if not changed:
            break
    return code
