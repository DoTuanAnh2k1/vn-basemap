#!/usr/bin/env python3
"""One HTTP API in front of the add-ons. Needs Python only.

    python3 api.py        http://localhost:8092, the page to try it, and http://localhost:8092/openapi.json

openapi.json says which paths and parameters there are, and which values they take: this file reads it, so the
documentation cannot promise something else. operations.py has the answers.
"""
import json
import os
import re
import socket
import sys
import threading
import time
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[1:1] = [os.path.join(HERE, "..", addon) for addon in ("mcp", "address")]  # shared with those add-ons
from operations import Operations, Problem, invalid, problem_of  # noqa: E402
from schema import Schemas, load  # noqa: E402
from services import ServiceError  # noqa: E402

PORT = 8092
MAX_BODY = 256 << 10
MAX_PATH = 8 << 10
BODY_TIMEOUT = 15  # seconds
MAX_CONNECTIONS = 256
MAX_QUESTIONS = 16  # to the add-ons at the same time
WAIT = 5  # seconds for a turn
FILES = {"/": ("www/index.html", "text/html"), "/app.mjs": ("www/app.mjs", "text/javascript"),
         "/style.css": ("www/style.css", "text/css"), "/openapi.json": ("openapi.json", "application/json")}
# The page loads nothing from elsewhere, and the browser makes sure of it.
POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'"
POSITION = re.compile(r"(^|_|/)(lon|lat)$")


def read_file(name):
    with open(os.path.join(HERE, name), "rb") as f:
        return f.read()


class Api:
    """Everything but HTTP: finds the operation, checks the question, asks."""

    def __init__(self, env):
        self.spec = load(read_file("openapi.json"))
        self.schemas = Schemas(self.spec)
        self.operations = Operations(env, self.spec)
        self.turns = threading.BoundedSemaphore(MAX_QUESTIONS)
        self.wait = WAIT
        self.routes = [(re.compile(re.sub(r"{(\w+)}", r"(?P<\1>[^/]+)", path)), path, methods)
                       for path, methods in self.spec["paths"].items()]

    def find(self, path):
        """(path as in openapi.json, {method: operation}, parameters in the path)"""
        for pattern, template, methods in self.routes:
            match = pattern.fullmatch(path)
            if match:
                return template, methods, match.groupdict()
        raise Problem("not_found", "There is no such path. The documentation is at /, for programs at /openapi.json.")

    def question(self, operation, in_path, query, body):
        """The checked arguments of an operation."""
        rules = {p["name"]: p for p in operation.get("parameters", ())}
        errors, given = [], {}
        for name, text in [*query, *in_path.items()]:
            if name not in rules or (rules[name]["in"] == "path") != (name in in_path):
                errors.append((name[:40], "is not a parameter of this path"))
            elif name in given:
                errors.append((name, "is given twice"))
            else:
                given[name] = self.schemas.parse(text, rules[name]["schema"])
                errors += [(name, message) for _, message in self.schemas.errors(given[name], rules[name]["schema"])]
        errors += [(name, "is missing") for name, rule in rules.items() if rule.get("required") and name not in given]
        properties = {name: rule["schema"] for name, rule in rules.items()}
        if "requestBody" in operation:
            schema = self.schemas.resolve(operation["requestBody"]["content"]["application/json"]["schema"])
            errors += self.schemas.errors(body, schema)
            given.update(body if isinstance(body, dict) else {})
            properties.update(schema["properties"])
        if errors:
            problem = invalid(errors)
            if any(POSITION.search(field) for field, _ in errors):
                problem.detail += " lon is the longitude, 100 to 118.8, and lat the latitude, 4 to 24.5."
            raise problem
        return self.schemas.with_defaults(given, properties)

    def answer(self, operation, arguments):
        ask = getattr(self.operations, operation["operationId"])
        if "x-addon" not in operation:
            return ask(**arguments)
        if not self.turns.acquire(timeout=self.wait):
            raise Problem("busy", "Too many requests at once. Try again in a few seconds.", {"Retry-After": "5"})
        try:
            return ask(**arguments)
        except ServiceError as e:
            raise problem_of(e) from None
        finally:
            self.turns.release()


def handler(api):
    files = {path: (read_file(name), kind) for path, (name, kind) in FILES.items()}
    codes = api.spec["x-problem-codes"]

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version, sys_version = "vn-basemap", ""
        timeout = 15

        # ---------- Answers ----------

        def reply(self, status, body, kind, headers=()):
            self.send_response(status)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("X-Content-Type-Options", "nosniff")
            if body:
                self.send_header("Content-Type", kind if kind.endswith("json") else f"{kind}; charset=utf-8")
            if status != 204:
                self.send_header("Content-Length", str(len(body)))
            for name, value in dict(headers).items():
                self.send_header(name, value)
            if self.unread():
                # What is left of the body would be taken for the next request.
                self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def reply_json(self, status, body, kind="application/json", headers=()):
            # Not kept anywhere: questions and answers say where people are.
            self.reply(status, json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace"), kind,
                       {"Cache-Control": "no-store", **dict(headers)})

        def reply_problem(self, problem):
            status = codes[problem.code]["status"]
            self.problem = problem.code
            self.reply_json(status, {"type": "about:blank", "title": HTTPStatus(status).phrase, "status": status,
                                     "code": problem.code, "detail": problem.detail, **problem.more},
                            "application/problem+json", problem.headers)

        def send_error(self, code, message=None, explain=None):
            """Called by http.server for requests that it cannot read."""
            self.begin()
            self.close_connection = True
            if code == HTTPStatus.NOT_IMPLEMENTED:
                problem = Problem("method_not_allowed", "Use GET or POST.", {"Allow": "GET, HEAD, POST, OPTIONS"})
            else:
                problem = Problem("invalid_request", "The request is not valid HTTP, or too long.")
            self.reply_problem(problem)
            self.log()

        # ---------- Questions ----------

        def begin(self):
            self.started, self.template, self.problem, self.body_read = time.monotonic(), "-", "", False
            self.headers = getattr(self, "headers", None) or {}
            self.command = getattr(self, "command", None) or "-"

        def unread(self):
            return not self.body_read and (self.headers.get("Content-Length", "0") != "0" or "Transfer-Encoding" in self.headers)

        def drain(self):
            """Closing while the client still sends would take the answer away from it."""
            try:
                self.wfile.flush()
                self.connection.shutdown(socket.SHUT_WR)
                deadline = time.monotonic() + 2
                self.connection.settimeout(1)
                while time.monotonic() < deadline and self.rfile.read1(1 << 16):
                    pass
            except OSError:
                pass

        def read_body(self):
            kind = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
            if kind != "application/json":
                raise Problem("unsupported_media_type", "Send the body as Content-Type: application/json.")
            length = self.headers.get("Content-Length", "")
            if not re.fullmatch("[0-9]{1,18}", length) or "Transfer-Encoding" in self.headers:
                raise Problem("length_required", "Send the size of the body in Content-Length.")
            left = int(length)
            if left > MAX_BODY:
                raise Problem("too_large", f"The body may have {MAX_BODY >> 10} KB.")
            body, deadline = b"", time.monotonic() + BODY_TIMEOUT
            while left:
                piece = self.rfile.read1(left)
                if not piece or time.monotonic() > deadline:
                    raise ConnectionError("body")
                body += piece
                left -= len(piece)
            self.body_read = True
            try:
                return load(body.decode())
            except (ValueError, RecursionError):
                raise Problem("invalid_request", "The body is not JSON in UTF-8.") from None

        def respond(self):
            # The path may hold UTF-8 that the client did not encode, which http.server reads as Latin-1.
            try:
                path, _, query = self.path.encode("latin-1").decode().partition("?")
                if len(self.path) > MAX_PATH:
                    raise ValueError("path")
                path, query = unquote(path, errors="strict"), parse_qsl(query, keep_blank_values=True, errors="strict", max_num_fields=50)
            except ValueError:
                raise Problem("invalid_request", "The address is too long or not UTF-8.") from None
            if path in FILES:
                self.template = path
                if self.command not in ("GET", "HEAD"):
                    raise Problem("method_not_allowed", "Use GET.", {"Allow": "GET, HEAD, OPTIONS"})
                body, kind = files[path]
                return self.reply(200, body, kind, {"Cache-Control": "no-cache", "Content-Security-Policy": POLICY})
            self.template, methods, in_path = api.find(path)
            operation = methods.get("get" if self.command == "HEAD" else self.command.lower())
            if operation is None:
                allowed = [name for m in methods for name in {"get": ("GET", "HEAD")}.get(m, (m.upper(),))]
                raise Problem("method_not_allowed", f"Use {' or '.join(m.upper() for m in methods)}.",
                              {"Allow": ", ".join([*allowed, "OPTIONS"])})
            body = self.read_body() if "requestBody" in operation else None
            return self.reply_json(200, api.answer(operation, api.question(operation, in_path, query, body)))

        def do_GET(self):
            self.begin()
            try:
                try:
                    self.respond()
                except Problem as problem:
                    self.reply_problem(problem)
                except OSError:
                    raise
                except Exception as e:
                    # Without the message, which may hold what was asked for.
                    where = traceback.extract_tb(e.__traceback__)[-1]
                    print(f"{type(e).__name__} in {where.name}, {os.path.basename(where.filename)}:{where.lineno}", flush=True)
                    self.reply_problem(Problem("internal_error", "A fault of this API. The log of the server says where."))
            except OSError:
                self.problem = "client left"
                self.close_connection = True
            self.log()
            if self.unread():
                self.drain()

        do_HEAD = do_POST = do_GET

        def do_OPTIONS(self):
            self.begin()
            self.reply(204, b"", "", {"Access-Control-Allow-Methods": "GET, POST", "Access-Control-Allow-Headers": "Content-Type",
                                      "Access-Control-Max-Age": "86400"})

        # ---------- Log ----------

        def log(self):
            """The path as in openapi.json, never the question: it says where people live and go."""
            print(f"{self.command if self.command in ('GET', 'HEAD', 'POST') else '-'} {self.template} {self.problem or 'ok'} "
                  f"{(time.monotonic() - self.started) * 1000:.0f} ms", flush=True)

        def log_message(self, *args):
            pass

    return Handler


class Server(ThreadingHTTPServer):
    """With a limit on connections. Further ones wait in the queue of the system."""
    daemon_threads = True
    request_queue_size = 128

    def __init__(self, address, handler_class):
        self.places = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__(address, handler_class)

    def process_request(self, request, client_address):
        self.places.acquire()
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.places.release()

    def handle_error(self, request, client_address):
        pass  # the client has left


if __name__ == "__main__":
    server = Server(("", int(os.environ.get("PORT") or PORT)), handler(Api(os.environ)))
    print(f"Listening on port {server.server_port}", flush=True)
    server.serve_forever()
