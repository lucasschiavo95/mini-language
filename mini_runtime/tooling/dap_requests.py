"""DAP request handling for Mini debugging sessions."""
from pathlib import Path
import threading

from mini_runtime.semantics.typesystem import Record, Variant


class DapRequests:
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
