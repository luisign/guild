from __future__ import annotations

import http.server
import threading
import time
from urllib.parse import parse_qs, quote, urlparse

PAGE = """<!doctype html><title>Downloads</title>
<a id="plain" href="/get/report.bin?size=60000">plain</a>
<a id="again" href="/get/report.bin?size=60000">again</a>
<a id="blank" target="_blank" href="/get/popup.bin?size=60000">blank</a>
<a id="named" download="renamed.txt" href="/get/original.txt?size=500">named</a>
<a id="slow" href="/slow/slow.bin?size=400000&chunk=10000&delay=100">slow</a>
<a id="cut" href="/cut/cut.bin?size=400000&sent=50000">cut</a>
<a id="unknown" href="/unknown/unknown.bin?size=100000">unknown</a>
<a id="hostile" href="/hostile/x?size=100">hostile</a>
<a id="tar" href="/get/data.tar.gz?size=100">tar</a>
"""

def _attachment(name: str) -> str:
    return f'attachment; filename="{name}"'

class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send_head(self, name: str, length: int | None, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", _attachment(name))
        if length is not None:
            self.send_header("Content-Length", str(length))
        else:
            self.send_header("Connection", "close")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        query = {key: int(values[0]) for key, values in parse_qs(parsed.query).items()}
        kind, _, name = parsed.path.strip("/").partition("/")
        server = self.server
        server.requests.append(parsed.path)
        try:
            if parsed.path == "/page.html":
                body = PAGE.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif kind == "get":
                size = query.get("size", 1000)
                self._send_head(name, size)
                self.wfile.write(b"x" * size)
            elif kind == "slow":
                size, chunk, delay = query["size"], query["chunk"], query["delay"] / 1000
                self._send_head(name, size)
                sent = 0
                while sent < size and not server.stopping:
                    step = min(chunk, size - sent)
                    self.wfile.write(b"y" * step)
                    self.wfile.flush()
                    sent += step
                    time.sleep(delay)
            elif kind == "cut":
                self._send_head(name, query["size"])
                self.wfile.write(b"z" * query["sent"])
                self.wfile.flush()
                time.sleep(0.3)
                self.connection.close()
            elif kind == "unknown":
                self._send_head(name, None)
                sent = 0
                while sent < query["size"] and not server.stopping:
                    self.wfile.write(b"u" * 10000)
                    self.wfile.flush()
                    sent += 10000
                    time.sleep(0.05)
            elif kind == "hostile":
                size = query["size"]
                self._send_head("../../evil.bin", size)
                self.wfile.write(b"h" * size)
            else:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            pass

class DownloadServer(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.requests: list[str] = []
        self.stopping = False
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def port(self) -> int:
        return self.server_address[1]

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{quote(path, safe='/?&=%')}"

    def stop(self) -> None:
        self.stopping = True
        self.shutdown()
        self.server_close()
