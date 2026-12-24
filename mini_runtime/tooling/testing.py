"""Run the test blocks and the test_*.mini files of a project."""
import re
from copy import deepcopy

from mini_runtime.frontend.ast_nodes import Binary, Call, Literal, is_test
from mini_runtime.frontend.compiler import Code, Compiler, parse_source
from mini_runtime.frontend.defaults import children
from mini_runtime.frontend.diagnostics import describe
from mini_runtime.frontend.lowering import at
from mini_runtime.frontend.modules import link
from mini_runtime.frontend.source import read_source
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.builtin_catalog import COMPARE
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import is_bytecode

COMPARISONS = ("==", "!=", "<", "<=", ">", ">=", "in")
BLOCK = re.compile(r'\btest[ \t]*"')  # It may also be inside a text or comment, which only the parser tells.


def run_tests(path, limits):
    """Run the tests of a file or of a directory and return the exit status."""
    if not path.exists():
        raise ValueError(f"Arquivo ou diretório não encontrado: {path}")
    if is_bytecode(path):
        raise ValueError(f"Informe o código fonte .mini, pois o bytecode não guarda os testes: {path}")
    results = []
    for file in test_files(path):
        for name, problem in outcomes(file, limits):
            results.append(problem is None)
            title = f"{file}: {name}" if name else str(file)
            print(f"{'OK' if results[-1] else 'FALHOU'} {title}")
            if problem:
                print("  " + problem.replace("\n", "\n  "))
    if not results:
        raise ValueError(f"Nenhum teste encontrado em {path}; escreva test \"nome\" {{ ... }} ou crie um arquivo test_*.mini")
    print(f"{sum(results)}/{len(results)} testes passaram")
    return int(not all(results))


def test_files(path):
    """Return the files that may have tests."""
    if not path.is_dir():
        return [path]
    return [file for file in sorted(path.rglob("*.mini"))
            if "mini_packages" not in file.parts and file.is_file() and (whole_file(file) or mentions_test(file))]


def whole_file(path):
    """Tell whether a file is a test by itself, even without blocks."""
    return path.name.startswith("test_")


def mentions_test(path):
    try:
        return BLOCK.search(read_source(path))
    except (ValueError, OSError):
        return False  # The file has no name of a test, and mini check tells what is wrong with it.


def outcomes(path, limits):
    """Give the name of each test of a file and its problem, or None if it passed. The file itself has no name."""
    source, state = None, {}
    try:
        source = read_source(path)
        written = parse_source(source)
        names = [node.name for node in written if is_test(node)]
        if not names and not whole_file(path):
            return
        nodes = link(written, path.resolve().parent, tests=True)
        check(nodes)
        show_compared_values(nodes)
        code = Compiler().program(nodes)
        code.typed = True
    except (ValueError, OSError, ArithmeticError) as error:
        yield None, describe(error, source)
        return
    problem, left = attempt(code, state, limits, source)
    if left and names and problem is None:
        problem = "o programa chamou exit antes dos testes"
    if problem or not names:
        yield None, problem
        return
    for name in names:
        yield name.partition(" ")[2], attempt(call(name), copy_of(state), limits, source)[0]


def attempt(code, state, limits, source):
    """Run a code and return its problem, if any, and whether it called exit."""
    try:
        execute(code, state=state, limits=limits)
    except SystemExit as stop:
        # exit() ends one test, not the whole run.
        return f"exit({stop.code})" if stop.code else None, True
    except (ValueError, OSError, ArithmeticError) as error:
        details = getattr(error, "details", None)
        return describe(error, source) + (f"\nvalores: {details}" if details else ""), False
    return None, False


def copy_of(state):
    """Return a state with its own variables, so that a test does not see what the others change."""
    return {**state, "globals": deepcopy(state["globals"])}


def call(name):
    """Return the code that calls the function of a test."""
    code = Code()
    code.typed = True
    code.extend([("CALL", name, 0), ("POP",)])
    code.locations.extend([None] * len(code))
    return code


def show_compared_values(nodes):
    """Make each assert(a == b) keep the values of a and b for the report."""
    pending = [nodes]
    while pending:
        node = pending.pop()
        if isinstance(node, Call) and node.name == "assert" and isinstance(node.args[0], Binary) and node.args[0].op in COMPARISONS:
            comparison = node.args[0]
            node.name = COMPARE
            node.args = [comparison.left, at(comparison.token, Literal(comparison.op)), comparison.right]
        pending.extend(children(node))
