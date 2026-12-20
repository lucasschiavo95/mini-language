"""DAP message framing and request loop."""
import json


class DapProtocol:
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
