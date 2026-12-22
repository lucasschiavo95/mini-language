"""DAP messages and request loop."""
from mini_runtime.editor.framing import read_message, write_message


class DapProtocol:
    def send(self, message):
        with self.write_lock:
            self.sequence += 1
            write_message(self.outgoing, {"seq": self.sequence, **message})

    def event(self, name, body=None):
        self.send({"type": "event", "event": name, "body": body or {}})

    def response(self, request, body=None, error=None):
        message = {"type": "response", "request_seq": request.get("seq", 0), "command": request.get("command", ""),
                   "success": error is None}
        if body is not None:
            message["body"] = body
        if error:
            message["message"] = str(error)
        self.send(message)

    def receive(self):
        return read_message(self.incoming)

    def serve(self):
        while (request := self.receive()) is not None:
            if request.get("type") != "request":
                continue
            try:
                if not self.handle(request):
                    break
            except (ValueError, KeyError, OSError) as error:
                self.response(request, error=error)
            except Exception as error:
                self.response(request, error=f"Erro interno: {type(error).__name__}: {error}")
