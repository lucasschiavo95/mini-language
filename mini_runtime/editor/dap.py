"""Debug Adapter Protocol server for the Mini VM over stdio."""
import contextlib
from pathlib import Path
import sys
import threading

from mini_runtime.editor.dap_protocol import DapProtocol
from mini_runtime.editor.dap_requests import DapRequests
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.modules import link
from mini_runtime.frontend.source import read_source
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.policy.capabilities import Policy
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.checker import check
from mini_runtime.semantics.typesystem import Record, Set, Variant


class DebugAbort(BaseException):
    pass


class Output:
    def __init__(self, adapter):
        self.adapter = adapter

    def write(self, text):
        if text:
            self.adapter.event("output", {"category": "stdout", "output": text})
        return len(text)

    def flush(self):
        pass


class Adapter(DapProtocol, DapRequests):
    def __init__(self, incoming, outgoing):
        self.incoming, self.outgoing = incoming, outgoing
        self.write_lock = threading.Lock()
        self.condition = threading.Condition()
        self.sequence = 0
        self.breakpoints = {}
        self.frames = {}
        self.values = {}
        self.next_reference = 1
        self.mode = "entry"
        self.depth = 0
        self.paused = False
        self.abort = False
        self.program = None
        self.allow_system_access = False
        self.worker = None

    def trace(self, token, op, env, depth, code_id, pc):
        if self.abort:
            raise DebugAbort()
        if not token:
            return
        path = str(Path(token.source or self.program).resolve())
        with self.condition:
            previous = self.frames.get(depth)
            boundary = (previous is None or previous[2] != code_id or previous[0].line != token.line
                        or pc <= previous[3])
            for level in list(self.frames):
                if level > depth:
                    del self.frames[level]
            self.frames[depth] = (token, env, code_id, pc, path)
            hit = token.line in self.breakpoints.get(path, set()) and boundary
            stepping = boundary and (self.mode in ("entry", "stepIn", "pause")
                or self.mode == "next" and depth <= self.depth
                or self.mode == "stepOut" and depth < self.depth)
            if not hit and not stepping:
                return
            self.paused = True
            self.values.clear()
            self.next_reference = 1
            self.event("stopped", {"reason": "breakpoint" if hit else "step",
                                  "threadId": 1, "allThreadsStopped": True})
            while self.paused and not self.abort:
                self.condition.wait()
            if self.abort:
                raise DebugAbort()

    def run(self):
        try:
            source = read_source(self.program)
            nodes = link(parse_source(source, source_name=str(self.program)), self.program.parent)
            check(nodes)
            code = Compiler().program(nodes)
            code.typed = True
            with contextlib.redirect_stdout(Output(self)):
                execute(code, trace=self.trace, limits=Limits(
                    policy=None if self.allow_system_access else Policy()))
        except DebugAbort:
            pass
        except Exception as error:
            self.event("output", {"category": "stderr", "output": str(error) + "\n"})
        finally:
            self.event("terminated")

    def remember(self, value):
        reference = self.next_reference
        self.next_reference += 1
        self.values[reference] = value
        return reference

    def reference(self, value):
        return self.remember(value) if isinstance(value, (dict, list, Set, Record, Variant)) else 0

    def describe(self, name, value):
        display = str(value) if isinstance(value, Record) else repr(value)
        return {"name": str(name), "value": display[:1000], "variablesReference": self.reference(value)}


def serve():
    incoming, sys.stdin = sys.stdin, None  # The program must not read the messages of the editor.
    Adapter(incoming.buffer, sys.stdout.buffer).serve()
