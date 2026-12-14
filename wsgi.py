"""WSGI bridge for hosting the demo on PythonAnywhere."""
from io import BytesIO
from types import SimpleNamespace

from server import Handler


class _OpenBuffer(BytesIO):
    """Keep captured output readable after BaseHTTPRequestHandler.finish()."""

    def close(self):
        self.flush()


class _Connection:
    def __init__(self, request_bytes):
        self.reader = BytesIO(request_bytes)
        self.writer = _OpenBuffer()

    def makefile(self, mode, *args, **kwargs):
        return self.reader if "r" in mode else self.writer

    def close(self):
        pass


def application(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET")
    target = environ.get("PATH_INFO", "/") or "/"
    query = environ.get("QUERY_STRING", "")
    if query:
        target += "?" + query

    body_length = int(environ.get("CONTENT_LENGTH") or 0)
    body = environ.get("wsgi.input", BytesIO()).read(body_length) if body_length else b""
    headers = {
        "Host": environ.get("HTTP_HOST", environ.get("SERVER_NAME", "localhost")),
        "Connection": "close",
        "Content-Length": str(len(body)),
    }
    if environ.get("CONTENT_TYPE"):
        headers["Content-Type"] = environ["CONTENT_TYPE"]
    for key, value in environ.items():
        if key.startswith("HTTP_"):
            name = "-".join(part.title() for part in key[5:].split("_"))
            headers[name] = str(value)

    request = f"{method} {target} HTTP/1.0\r\n" + "".join(f"{k}: {v}\r\n" for k, v in headers.items()) + "\r\n"
    connection = _Connection(request.encode("latin-1") + body)
    server = SimpleNamespace(
        server_name=environ.get("SERVER_NAME", "localhost"),
        server_port=int(environ.get("SERVER_PORT", "443")),
    )
    try:
        Handler(connection, (environ.get("REMOTE_ADDR", "127.0.0.1"), 0), server)
        raw = connection.writer.getvalue()
        head, response_body = raw.split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        status = " ".join(lines[0].split(" ")[1:])
        response_headers = []
        for line in lines[1:]:
            if ":" in line:
                name, value = line.split(":", 1)
                response_headers.append((name.strip(), value.strip()))
    except Exception:
        status = "500 Internal Server Error"
        response_headers = [("Content-Type", "application/json; charset=utf-8")]
        response_body = b'{"error":"WSGI request failed"}'
    start_response(status, response_headers)
    return [response_body]
