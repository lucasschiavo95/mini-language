"""Message framing shared by the language server and the debug adapter."""
import json


def write_message(stream, message):
    body = json.dumps(message, ensure_ascii=False).encode("utf-8")
    stream.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
    stream.flush()


def read_message(stream):
    """Return the next message, or None at the end of the stream."""
    headers = {}
    while True:
        line = stream.readline()
        if not line:
            return None
        if line in (b"\r\n", b"\n"):
            break
        name, _, value = line.partition(b":")
        headers[name.strip().lower()] = value.strip()
    size = headers.get(b"content-length", b"")
    if not size.isdigit():
        raise ValueError("Mensagem sem Content-Length")
    try:
        message = json.loads(stream.read(int(size)))
    except ValueError:
        message = None
    if not isinstance(message, dict):
        raise ValueError("Mensagem não é um objeto JSON")
    return message
