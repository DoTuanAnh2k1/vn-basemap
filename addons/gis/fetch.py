"""Download a pinned file, going on where an interrupted download stopped."""
import hashlib
import os
import time
import urllib.request
from http.client import HTTPException

ATTEMPTS = 5  # in a row without any progress


def digest(path, kind):
    h = hashlib.new(kind)
    with open(path, "rb") as f:
        while piece := f.read(1 << 20):
            h.update(piece)
    return h.hexdigest()


def fetch(url, path, size, kind, wanted):
    """`kind` is the name of the checksum, `wanted` its value. A file already at `path` has been checked before."""
    if os.path.exists(path):
        return
    name, part, failed = os.path.basename(path), path + ".part", 0
    print(f"Downloading {name}, {size / 1e6:.0f} MB", flush=True)
    while (have := os.path.getsize(part) if os.path.exists(part) else 0) < size:
        error, shown = "the connection was closed early", have
        try:
            request = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
            with urllib.request.urlopen(request, timeout=60) as r, open(part, "ab" if r.status == 206 else "wb") as f:
                while piece := r.read(1 << 20):
                    f.write(piece)
                    if f.tell() - shown > size / 5:
                        shown = f.tell()
                        print(f"{name}: {shown / size:.0%}", flush=True)
        except (OSError, HTTPException) as e:
            error = e
        now = os.path.getsize(part) if os.path.exists(part) else 0
        if now < size:
            failed = 0 if now > have else failed + 1
            if failed == ATTEMPTS:
                raise SystemExit(f"ERROR: {url}: {error}. Start again to resume")
            time.sleep(2 ** failed)
    if os.path.getsize(part) != size or digest(part, kind) != wanted:
        os.remove(part)
        raise SystemExit(f"ERROR: {url} is no longer the file this version was made for: size or {kind} differs")
    os.replace(part, path)
