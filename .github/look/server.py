"""A small file server with ranges and a speed for each connection."""
import random, re, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BLOCK = bytes(random.Random(1).randrange(256) for _ in range(65536))

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_HEAD(self): self.answer(False)
    def do_GET(self): self.answer(True)
    def answer(self, body):
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        if "refuse" in q:
            self.send_response(403); self.send_header("Content-Length", "0"); self.end_headers(); return
        size, rate = int(q.get("size", 10_000_000)), float(q.get("rate", 500_000))
        start, stop = 0, size - 1
        m = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if m:
            start = int(m[1]); stop = min(int(m[2]) if m[2] else size - 1, size - 1)
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", "video/mp4"); self.send_header("Accept-Ranges", "bytes")
        self.send_header("ETag", '"look"')
        self.send_header("Content-Length", str(stop - start + 1))
        if m: self.send_header("Content-Range", f"bytes {start}-{stop}/{size}")
        self.end_headers()
        if not body: return
        rate *= random.uniform(0.4, 1.6); left = stop - start + 1; t = time.time(); sent = 0
        try:
            while left > 0:
                n = min(left, 16384); self.wfile.write(BLOCK[:n]); left -= n; sent += n
                wait = t + sent / rate - time.time()
                if wait > 0: time.sleep(wait)
        except OSError: pass

if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
