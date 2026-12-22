"""Helpers shared by the tests."""
import contextlib
import io
import json

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.optimizer import fold
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.checker import check


def capture(code, **options):
    """Execute compiled code and return what it printed."""
    stream = io.StringIO()
    with contextlib.redirect_stdout(stream):
        execute(code, **options)
    return stream.getvalue()


def output(code, limits=None):
    """Execute compiled code and return the printed lines."""
    return capture(code, limits=limits).splitlines()


def compile_typed(source, optimize=False):
    nodes = parse_source(source)
    check(nodes)
    return Compiler().program(fold(nodes) if optimize else nodes)


def run(source, typed=False):
    """Run source code and return the printed lines, checking types only when asked."""
    return output(compile_typed(source) if typed else Compiler().program(parse_source(source)))


def run_typed(source, limits=None):
    return output(compile_typed(source), limits)


def frame(message):
    """Encode a message of the LSP and DAP protocols."""
    body = json.dumps(message).encode()
    return f"Content-Length: {len(body)}\r\n\r\n".encode() + body
