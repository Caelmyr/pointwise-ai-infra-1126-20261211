from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import parse_qsl, urlsplit

from lagfolio.desk import GET, POST, query
from lagfolio.rules import Reject, encode


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, desk):
        super().__init__(address, Handler)
        self.desk = desk


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        self.handle_route(False)

    def do_POST(self):
        self.handle_route(True)

    def handle_route(self, writes):
        try:
            uri = urlsplit(self.path)
            if uri.path == "/healthz" and not writes:
                self.respond(200, {"status": "ok"})
                return
            if uri.path == "/routes" and not writes:
                self.respond(
                    200,
                    {
                        "get": [
                            "/healthz",
                            "/routes",
                            *[f"/api/{route}" for route in sorted(GET)],
                        ],
                        "post": [f"/api/{route}" for route in sorted(POST)],
                    },
                )
                return
            if not uri.path.startswith("/api/"):
                raise Reject("route", "Unknown route", 404)
            action = uri.path.removeprefix("/api/")
            if action not in (POST if writes else GET):
                raise Reject("route", "Unknown route for this method", 404)
            if writes:
                if uri.query:
                    raise Reject("query", "Unexpected URL parameters", 400)
                args = self.document()
            else:
                rows = parse_qsl(
                    uri.query,
                    keep_blank_values=True,
                    max_num_fields=12,
                    strict_parsing=True,
                )
                if len(dict(rows)) != len(rows):
                    raise Reject("query", "Query field repeated", 400)
                args = query(action, rows)
            self.respond(200, self.server.desk.call(action, args))
        except Reject as error:
            payload = {"code": error.code, "message": str(error)}
            if error.detail is not None:
                payload["detail"] = error.detail
            self.respond(error.status, payload)
        except (ValueError, UnicodeError, RecursionError):
            self.respond(
                400, {"code": "document", "message": "Invalid request content"}
            )

    def document(self):
        lengths = self.headers.get_all("Content-Length") or []
        if (
            len(lengths) != 1
            or not lengths[0].isascii()
            or not lengths[0].isdecimal()
            or len(lengths[0]) > 8
        ):
            raise Reject("length", "A content length is required", 400)
        length = int(lengths[0])
        if length > 2**21:
            raise Reject("length", "Document exceeds the maximum size", 413)
        return json.loads(self.rfile.read(length), parse_constant=invalid_constant)

    def respond(self, status, value):
        data = encode(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def invalid_constant(value):
    raise ValueError(f"Invalid JSON constant {value}")
