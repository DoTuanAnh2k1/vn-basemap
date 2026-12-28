#!/usr/bin/env python3
"""Run the map without Docker. Needs only Python 3.8 or later, no package.

    python3 serve.py                    Vietnam only: download once into map-vietnam/, then http://localhost:8080
    python3 serve.py --full             the full map, in map/
    python3 serve.py --dir <directory>  a map that is unpacked already
    python3 serve.py --host 0.0.0.0     let other devices in the network open it

Same addresses as the Docker version for the map page, the vector styles, the tiles and the place search. It does
not draw images: .png tiles and WMTS, for Leaflet, OpenLayers, QGIS and ArcGIS, need the Docker version.
"""
import argparse
import gzip
import hashlib
import json
import mmap
import os
import re
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.request
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
RELEASES = "https://github.com/DoTuanAnh2k1/vn-basemap/releases/download"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".json": "application/json; charset=utf-8", ".png": "image/png", ".pbf": "application/x-protobuf"}


class PMTiles:
    """Reads https://github.com/protomaps/PMTiles/blob/main/spec/v3/spec.md, gzip only, as Planetiler writes it."""

    def __init__(self, path):
        with open(path, "rb") as f:
            self.data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        h = self.data[:127]
        if h[:8] != b"PMTiles\x03":
            sys.exit(f"ERROR: {path} is not a PMTiles 3 file")
        self.root, self.root_size, meta, meta_size, self.leaves, _, self.tiles, _ = (
            int.from_bytes(h[i:i + 8], "little") for i in range(8, 72, 8))
        if h[97] != 2 or h[98] != 2:
            sys.exit(f"ERROR: {path} is not compressed with gzip")
        self.min_zoom, self.max_zoom = h[100], h[101]
        self.bounds = [int.from_bytes(h[i:i + 4], "little", signed=True) / 1e7 for i in range(102, 118, 4)]
        self.metadata = json.loads(gzip.decompress(self.data[meta:meta + meta_size]))
        self.directory = lru_cache(maxsize=256)(self._directory)

    def _directory(self, start, size):
        b, i = gzip.decompress(self.data[start:start + size]), 0

        def numbers(n):
            nonlocal i
            out = []
            for _ in range(n):
                value = shift = 0
                while True:
                    byte = b[i]
                    i += 1
                    value |= (byte & 0x7F) << shift
                    if byte < 0x80:
                        break
                    shift += 7
                out.append(value)
            return out
        n = numbers(1)[0]
        ids, last = [], 0
        for delta in numbers(n):
            last += delta
            ids.append(last)
        runs, sizes, offsets = numbers(n), numbers(n), numbers(n)
        for k, offset in enumerate(offsets):
            offsets[k] = offsets[k - 1] + sizes[k - 1] if offset == 0 and k else offset - 1
        return ids, runs, sizes, offsets

    @staticmethod
    def tile_id(z, x, y):
        """Position on the Hilbert curve, after all the tiles of the lower zooms."""
        d, s = (4 ** z - 1) // 3, 2 ** z // 2
        while s:
            rx, ry = int(x & s > 0), int(y & s > 0)
            d += s * s * ((3 * rx) ^ ry)
            if not ry:
                if rx:
                    x, y = s - 1 - x, s - 1 - y
                x, y = y, x
            x, y, s = x & (s - 1), y & (s - 1), s // 2
        return d

    def tile(self, z, x, y):
        """The gzip bytes of a tile, None if there is none."""
        if not (self.min_zoom <= z <= self.max_zoom and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
            return None
        wanted, start, size = self.tile_id(z, x, y), self.root, self.root_size
        for _ in range(4):
            ids, runs, sizes, offsets = self.directory(start, size)
            low, high = 0, len(ids)
            while low < high:
                middle = (low + high) // 2
                low, high = (middle + 1, high) if ids[middle] <= wanted else (low, middle)
            k = low - 1
            if k < 0:
                return None
            if runs[k]:
                at = self.tiles + offsets[k]
                return self.data[at:at + sizes[k]] if wanted < ids[k] + runs[k] else None
            start, size = self.leaves + offsets[k], sizes[k]
        return None


class Map:
    """The files of a package made by scripts/package.sh."""

    def __init__(self, directory):
        self.dir = os.path.realpath(directory)
        with open(os.path.join(self.dir, "config.json"), encoding="utf-8") as f:
            config = json.load(f)
        self.styles = {}
        for name, style in config["styles"].items():
            with open(os.path.join(self.dir, "styles", *style["style"].split("/")), encoding="utf-8") as f:
                self.styles[name] = json.load(f)
        self.data = {name: PMTiles(os.path.join(self.dir, "data", d["pmtiles"])) for name, d in config["data"].items()}
        self.credit = {name: d["tilejson"]["attribution"] for name, d in config["data"].items()}

    def file(self, *parts):
        """Content of a file in the package, None if there is none or it is outside."""
        path = os.path.realpath(os.path.join(self.dir, *parts))
        if not path.startswith(self.dir + os.sep) or not os.path.isfile(path):
            return None
        with open(path, "rb") as f:
            return f.read(), TYPES.get(os.path.splitext(path)[1], "application/octet-stream")

    def style(self, name, base):
        style = dict(self.styles[name])
        style["sources"] = {
            k: {**s, "url": re.sub(r"^pmtiles://\{(\w+)\}$", base + r"/data/\1.json", s["url"])} if "url" in s else s
            for k, s in style["sources"].items()}
        style["glyphs"] = base + "/fonts/{fontstack}/{range}.pbf"
        style["sprite"] = f"{base}/sprites/{style['sprite']}"
        return style

    def tilejson(self, name, base):
        t = self.data[name]
        return {"tilejson": "3.0.0", "name": name, "format": "pbf", "scheme": "xyz", "minzoom": t.min_zoom, "maxzoom": t.max_zoom,
                "bounds": t.bounds, "vector_layers": t.metadata.get("vector_layers", []), "attribution": self.credit[name],
                "tiles": [base + f"/data/{name}/{{z}}/{{x}}/{{y}}.pbf"]}

    def answer(self, path, base):
        """(content, type, is it gzip) or None."""
        def as_json(x):
            return json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode(), TYPES[".json"], False
        if path in ("/", "/index.html"):
            found = self.file("index.html")
        elif path == "/health":
            return b"OK", "text/plain", False
        elif re.fullmatch(r"/styles/[\w-]+/style\.json", path) and path.split("/")[2] in self.styles:
            return as_json(self.style(path.split("/")[2], base))
        elif re.fullmatch(r"/data/\w+\.json", path) and path[6:-5] in self.data:
            return as_json(self.tilejson(path[6:-5], base))
        elif path.startswith("/data/"):
            m = re.fullmatch(r"/data/(\w+)/(\d{1,2})/(\d{1,8})/(\d{1,8})\.pbf", path)
            tile = m and m[1] in self.data and self.data[m[1]].tile(*map(int, m.groups()[1:]))
            return (tile, TYPES[".pbf"], True) if tile else None
        elif path.startswith("/fonts/") and path.count("/") == 3:
            _, _, stack, file = path.split("/")
            found = next(filter(None, (self.file("fonts", font.strip(), file) for font in stack.split(","))), None)
        elif path.startswith(("/files/", "/sprites/")):
            found = self.file(*path[1:].split("/"))
        else:
            return None
        return (*found, False) if found else None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60
    map = None

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        host = self.headers.get("Host", "")
        if not re.fullmatch(r"[\w.:\[\]-]+", host):
            host = "localhost:%d" % self.server.server_address[1]
        scheme = "https" if self.headers.get("X-Forwarded-Proto") == "https" else "http"
        found = None if "\0" in path else self.map.answer(path, f"{scheme}://{host}")
        if found is None:
            # A tile without anything in it is normal, like the open sea at zoom 14.
            empty = path.startswith("/data/") and path.endswith(".pbf")
            text = b"" if empty else b"Not found. Image tiles and WMTS need the Docker version of the map.\n"
            return self.reply(204 if empty else 404, text, "text/plain", False)
        self.reply(200, *found)

    do_HEAD = do_GET

    def reply(self, status, content, kind, zipped):
        accepts = "gzip" in self.headers.get("Accept-Encoding", "")
        if zipped and not accepts:
            content, zipped = gzip.decompress(content), False
        elif not zipped and accepts and len(content) > 1000 and not kind.startswith("image/"):
            content, zipped = gzip.compress(content, 5), True
        self.send_response(status)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache" if kind.startswith(("text/", "application/json")) else "max-age=3600")
        if status != 204:
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Vary", "Accept-Encoding")
            if zipped:
                self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        if self.command != "HEAD" and status != 204:
            self.wfile.write(content)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # A browser that moves on closes its connections.
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


def release(compose):
    """VERSION, FILE and SHA256 in a compose file."""
    with open(os.path.join(HERE, compose), encoding="utf-8") as f:
        text = f.read()
    return [re.search(rf'^  {key}: "?([\w.-]+)"?$', text, re.M)[1] for key in ("VERSION", "FILE", "SHA256")]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(url, path):
    """Resumes where it stopped."""
    for attempt in range(10):
        have = os.path.getsize(path) if os.path.exists(path) else 0
        try:
            request = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
            with urllib.request.urlopen(request, timeout=60) as r:
                if r.status != 206:
                    have = 0
                total = have + int(r.headers.get("Content-Length") or 0)
                with open(path, "ab" if have else "wb") as f:
                    shown = -1
                    for block in iter(lambda: r.read(1 << 18), b""):
                        f.write(block)
                        have += len(block)
                        if total and have * 100 // total != shown:
                            shown = have * 100 // total
                            print(f"\r{have / 1e6:.0f} / {total / 1e6:.0f} MB, {shown}%", end="", flush=True)
            print()
            if have >= total:
                return
        except urllib.error.HTTPError as e:
            if e.code == 416:  # complete already
                return
            sys.exit(f"ERROR: {url}: {e}")
        except OSError as e:
            print(f"\nConnection lost ({e}), resuming")
            time.sleep(5)
    sys.exit("ERROR: download failed, run it again to resume")


def install(compose, directory):
    """Download and unpack the released map, unless it is there."""
    version, file, wanted = release(compose)
    mark = os.path.join(directory, ".installed")
    if os.path.exists(mark):
        with open(mark) as f:
            if f.read().strip() == wanted:
                return
    archive = f"{directory}-{wanted[:12]}.part"
    if not (os.path.exists(archive) and sha256(archive) == wanted):
        print(f"Downloading {file} {version}")
        download(f"{RELEASES}/v{version}/{file}", archive)
        if sha256(archive) != wanted:
            os.remove(archive)
            sys.exit("ERROR: checksum mismatch, file deleted. Run it again")
    print("Unpacking")
    shutil.rmtree(directory, ignore_errors=True)
    os.makedirs(directory)
    with tarfile.open(archive) as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(directory, filter="data")
        else:
            tar.extractall(directory)
    os.remove(archive)
    with open(mark, "w") as f:
        f.write(wanted)


def main():
    parser = argparse.ArgumentParser(description="Run the map without Docker.")
    parser.add_argument("--full", action="store_true", help="the full map instead of Vietnam only")
    parser.add_argument("--dir", help="directory of an unpacked map")
    parser.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to let other devices in the network open it")
    parser.add_argument("--port", type=int, default=8080)
    options = parser.parse_args()
    directory = options.dir
    if not directory and os.path.exists(os.path.join(HERE, "config.json")):
        directory = HERE  # this file came with the map
    if not directory:
        directory = os.path.join(HERE, "map" if options.full else "map-vietnam")
        install("compose.yml" if options.full else "compose.vietnam.yml", directory)
    if not os.path.exists(os.path.join(directory, "config.json")):
        sys.exit(f"ERROR: no map in {directory}")
    Handler.map = Map(directory)
    if not os.path.exists(os.path.join(directory, "files", "maplibre-gl.js")):
        print("WARNING: this map is from before serve.py, so its page does not open. Styles, tiles and search work.")
    try:
        server = Server((options.host, options.port), Handler)
    except OSError as e:
        sys.exit(f"ERROR: port {options.port}: {e}. Choose another one with --port")
    print(f"Map: http://localhost:{options.port}   Stop: Ctrl+C", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
