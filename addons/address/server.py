#!/usr/bin/env python3
"""HTTP service of the converter. Needs Python only.

    GET  /convert?q=<address>[&geocode=0]
    POST /batch[?column=<name>...][&geocode=1]    CSV in, CSV out
"""
import json
import os
import tempfile
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from batch import BadInput, convert_csv
from convert import Converter
from geocode import Locator

MAX_QUERY = 1000
MAX_BYTES = int(os.environ.get("MAX_MB", 100)) << 20


def handler(converter, locator):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 60

        def reply(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Access-Control-Allow-Origin", "*")
            if status >= 400:
                # The body of the request may not have been read.
                self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)

        def ask(self):
            url = urllib.parse.urlsplit(self.path)
            return url.path, urllib.parse.parse_qs(url.query)

        def do_GET(self):
            path, q = self.ask()
            if path == "/health":
                return self.reply(200, {"status": "ok"})
            if path != "/convert":
                return self.reply(404, {"error": "Dùng GET /convert?q=<địa chỉ> hoặc POST /batch."})
            text = q.get("q", [""])[0]
            if not text or len(text) > MAX_QUERY:
                return self.reply(400, {"error": f"Tham số q là một địa chỉ, tối đa {MAX_QUERY} ký tự."})
            answer = converter.convert(text)
            return self.reply(200, answer if q.get("geocode") == ["0"] else locator.settle(answer))

        def do_POST(self):
            path, q = self.ask()
            if path != "/batch":
                return self.reply(404, {"error": "Dùng POST /batch."})
            length = self.headers.get("Content-Length", "")
            if not length.isdecimal():
                return self.reply(411, {"error": "Cần header Content-Length."})
            if int(length) > MAX_BYTES:
                return self.reply(413, {"error": f"File quá {MAX_BYTES >> 20} MB."})
            # Read everything first: many clients only read the answer once they have sent the whole file.
            with tempfile.TemporaryFile() as body:
                left = int(length)
                while left:
                    piece = self.rfile.read(min(left, 1 << 16))
                    if not piece:
                        self.close_connection = True
                        return None
                    body.write(piece)
                    left -= len(piece)
                body.seek(0)
                pieces = convert_csv(body, converter, q.get("column", []), locator.settle if q.get("geocode") == ["1"] else None)
                try:
                    first = next(pieces)
                except BadInput as e:
                    return self.reply(400, {"error": str(e), **({"columns": e.columns} if e.columns else {})})
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="converted.csv"')
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                try:
                    self.chunk(first)
                    for piece in pieces:
                        self.chunk(piece)
                    self.wfile.write(b"0\r\n\r\n")
                except BadInput as e:
                    # Too late for an error status: an unfinished answer tells the client.
                    self.log_error("%s", e)
                    self.close_connection = True
                except OSError:
                    self.close_connection = True  # the client has left
                finally:
                    pieces.close()  # while the file is still open
            return None

        def chunk(self, data):
            if data:
                self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))

        def log_request(self, code="-", size="-"):
            pass  # addresses are personal data, keep them out of the logs

    return Handler


if __name__ == "__main__":
    locator = Locator(os.environ.get("SEARCH_URL", ""), os.environ.get("GIS_URL", ""))
    print("Listening on port 8086", flush=True)
    ThreadingHTTPServer(("", 8086), handler(Converter(), locator)).serve_forever()
