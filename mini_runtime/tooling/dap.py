"""Debug Adapter Protocol server for the Mini VM over stdio."""
import contextlib
import json
from pathlib import Path
import sys
import threading

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.modules import link
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.checker import check
from mini_runtime.semantics.typesystem import Record, Variant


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


class Adapter:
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
        self.stop_on_entry = True
        self.allow_system_access = False
        self.worker = None

    def send(self, message):
        with self.write_lock:
            self.sequence += 1
            body = json.dumps({"seq": self.sequence, **message}, ensure_ascii=False).encode("utf-8")
            self.outgoing.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
            self.outgoing.flush()

    def event(self, name, body=None):
        self.send({"type": "event", "event": name, "body": body or {}})

    def response(self, request, body=None, error=None):
        message = {"type": "response", "request_seq": request["seq"], "command": request["command"],
                   "success": error is None}
        if body is not None:
            message["body"] = body
        if error:
            message["message"] = str(error)
        self.send(message)

    def receive(self):
        headers = {}
        while True:
            line = self.incoming.readline()
            if not line:
                return None
            if line in (b"\r\n", b"\n"):
                break
            name, value = line.decode("ascii").split(":", 1)
            headers[name.lower()] = value.strip()
        return json.loads(self.incoming.read(int(headers["content-length"])))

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
            from mini_runtime.frontend.source import read_source
            source = read_source(self.program)
            nodes = link(parse_source(source, source_name=str(self.program)), self.program.parent)
            check(nodes)
            code = Compiler().program(nodes)
            with contextlib.redirect_stdout(Output(self)):
                from mini_runtime.runtime.policy import Policy
                execute(code, trace=self.trace, limits=Limits(max_steps=1_000_000,
                        policy=None if self.allow_system_access else Policy()))
        except DebugAbort:
            pass
        except Exception as error:
            self.event("output", {"category": "stderr", "output": str(error) + "\n"})
        finally:
            self.event("terminated")

    def reference(self, value):
        if not isinstance(value, (dict, list, Record, Variant)):
            return 0
        ref = self.next_reference
        self.next_reference += 1
        self.values[ref] = value
        return ref

    def describe(self, name, value):
        if hasattr(value, "values") and isinstance(value, Record):
            display = str(value)
        else:
            display = repr(value)
        return {"name": str(name), "value": display[:1000], "variablesReference": self.reference(value)}

    def handle(self, request):
        command = request["command"]
        args = request.get("arguments") or {}
        body = {}
        if command == "initialize":
            body = {"supportsConfigurationDoneRequest": True, "supportsEvaluateForHovers": True,
                    "supportsTerminateRequest": True}
        elif command == "launch":
            self.program = Path(args["program"]).resolve()
            self.stop_on_entry = args.get("stopOnEntry", True)
            self.allow_system_access = args.get("allowSystemAccess", False) is True
            self.mode = "entry" if self.stop_on_entry else "continue"
        elif command == "setBreakpoints":
            path = str(Path(args["source"]["path"]).resolve())
            lines = [b["line"] for b in args.get("breakpoints", [])]
            self.breakpoints[path] = set(lines)
            body = {"breakpoints": [{"verified": True, "line": line} for line in lines]}
        elif command == "configurationDone":
            if self.program and not self.worker:
                self.worker = threading.Thread(target=self.run, daemon=True)
                self.worker.start()
        elif command == "threads":
            body = {"threads": [{"id": 1, "name": "Mini"}]}
        elif command == "stackTrace":
            frames = []
            for depth, (token, _, _, _, path) in sorted(self.frames.items(), reverse=True):
                frames.append({"id": depth + 1, "name": "principal" if depth == 0 else f"função {depth}",
                               "line": token.line, "column": token.col,
                               "source": {"name": Path(path).name, "path": path}})
            body = {"stackFrames": frames, "totalFrames": len(frames)}
        elif command == "scopes":
            depth = args["frameId"] - 1
            if depth in self.frames:
                ref = self.next_reference
                self.next_reference += 1
                self.values[ref] = self.frames[depth][1]
                body = {"scopes": [{"name": "Variáveis", "variablesReference": ref, "expensive": False}]}
        elif command == "variables":
            value = self.values.get(args["variablesReference"])
            if hasattr(value, "parent") and hasattr(value, "values"):
                items, seen = [], set()
                while value:
                    for name, item in value.values.items():
                        if name not in seen:
                            items.append((name, item))
                            seen.add(name)
                    value = value.parent
            elif isinstance(value, Record):
                items = list(value.values.items())
            elif isinstance(value, Variant):
                items = [(value.tag, value.value)]
            elif isinstance(value, dict):
                items = list(value.items())
            elif isinstance(value, list):
                items = list(enumerate(value))
            else:
                items = []
            body = {"variables": [self.describe(k, v) for k, v in items]}
        elif command == "evaluate":
            depth = args.get("frameId", 1) - 1
            if depth not in self.frames:
                raise ValueError("Frame indisponível")
            value = self.frames[depth][1].load(args["expression"].strip())
            body = {"result": repr(value)[:1000], "variablesReference": self.reference(value)}
        elif command in ("continue", "next", "stepIn", "stepOut", "pause"):
            with self.condition:
                if command == "pause":
                    self.mode = "pause"
                else:
                    self.mode = "continue" if command == "continue" else command
                    self.depth = max(self.frames, default=0)
                    self.paused = False
                    self.condition.notify_all()
            if command == "continue":
                body = {"allThreadsContinued": True}
        elif command in ("disconnect", "terminate"):
            with self.condition:
                self.abort = True
                self.paused = False
                self.condition.notify_all()
        elif command != "setExceptionBreakpoints":
            raise ValueError(f"Comando não suportado: {command}")
        self.response(request, body)
        if command == "initialize":
            self.event("initialized")
        return command not in ("disconnect", "terminate")

    def serve(self):
        while True:
            request = self.receive()
            if request is None:
                break
            if request.get("type") != "request":
                continue
            try:
                if not self.handle(request):
                    break
            except (ValueError, KeyError, OSError) as error:
                self.response(request, error=error)


def serve():
    Adapter(sys.stdin.buffer, sys.stdout.buffer).serve()
