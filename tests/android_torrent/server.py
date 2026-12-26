"""Answers Underpass's connection check, which the test server's DNS points here."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Answer(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(204)
        self.end_headers()


ThreadingHTTPServer(("203.0.113.80", 80), Answer).serve_forever()
