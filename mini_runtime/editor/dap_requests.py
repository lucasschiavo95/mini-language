"""DAP request handling for Mini debugging sessions."""
from pathlib import Path
import threading

from mini_runtime.runtime.display import shown
from mini_runtime.runtime.environment import Environment
from mini_runtime.semantics.typesystem import Record, Variant


class DapRequests:
    def handle(self, request):
        """Answer a request; return False when the session ends."""
        command = request["command"]
        action = getattr(self, f"request_{command}", None)
        if action is None:
            raise ValueError(f"Comando não suportado: {command}")
        self.response(request, action(request.get("arguments") or {}) or {})
        if command == "initialize":
            self.event("initialized")
        return command not in ("disconnect", "terminate")

    def request_initialize(self, args):
        return {"supportsConfigurationDoneRequest": True, "supportsEvaluateForHovers": True,
                "supportsTerminateRequest": True}

    def request_launch(self, args):
        self.program = Path(args["program"]).resolve()
        self.allow_system_access = args.get("allowSystemAccess", False) is True
        self.mode = "entry" if args.get("stopOnEntry", True) else "continue"

    def request_setBreakpoints(self, args):
        path = str(Path(args["source"]["path"]).resolve())
        lines = [b["line"] for b in args.get("breakpoints", [])]
        self.breakpoints[path] = set(lines)
        return {"breakpoints": [{"verified": True, "line": line} for line in lines]}

    def request_setExceptionBreakpoints(self, args):
        pass

    def request_configurationDone(self, args):
        if self.program and not self.worker:
            self.worker = threading.Thread(target=self.run, daemon=True)
            self.worker.start()

    def request_threads(self, args):
        return {"threads": [{"id": 1, "name": "Mini"}]}

    def request_stackTrace(self, args):
        with self.condition:
            active = sorted(self.frames.items(), reverse=True)
        frames = [{"id": depth + 1, "name": "principal" if depth == 0 else f"função {depth}",
                   "line": token.line, "column": token.col,
                   "source": {"name": Path(path).name, "path": path}}
                  for depth, (token, _, _, _, path) in active]
        return {"stackFrames": frames, "totalFrames": len(frames)}

    def environment(self, frame_id):
        with self.condition:
            frame = self.frames.get(frame_id - 1)
        return frame[1] if frame else None

    def request_scopes(self, args):
        env = self.environment(args["frameId"])
        if env is not None:
            return {"scopes": [{"name": "Variáveis", "variablesReference": self.remember(env), "expensive": False}]}

    def request_variables(self, args):
        value = self.values.get(args["variablesReference"])
        if isinstance(value, Environment):
            items = value.visible().items()
        elif isinstance(value, Record):
            items = value.values.items()
        elif isinstance(value, Variant):
            items = [(value.tag, value.value)]
        elif isinstance(value, dict):
            items = value.items()
        else:
            items = enumerate(value or ())
        return {"variables": [self.describe(name, item) for name, item in items]}

    def request_evaluate(self, args):
        env = self.environment(args.get("frameId", 1))
        if env is None:
            raise ValueError("Frame indisponível")
        value = env.load(args["expression"].strip())
        return {"result": shown(value)[:1000], "variablesReference": self.reference(value)}

    def resume(self, mode):
        with self.condition:
            self.mode = mode
            self.depth = max(self.frames, default=0)
            self.paused = False
            self.condition.notify_all()

    def request_continue(self, args):
        self.resume("continue")
        return {"allThreadsContinued": True}

    def request_next(self, args):
        self.resume("next")

    def request_stepIn(self, args):
        self.resume("stepIn")

    def request_stepOut(self, args):
        self.resume("stepOut")

    def request_pause(self, args):
        with self.condition:
            self.mode = "pause"

    def request_disconnect(self, args):
        with self.condition:
            self.abort = True
            self.paused = False
            self.condition.notify_all()

    request_terminate = request_disconnect
