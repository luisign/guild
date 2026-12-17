from __future__ import annotations

import http.server
import json
import socket
import threading

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest


def wait_until(condition, timeout_ms: int = 20000) -> bool:
    waited = 0
    while not condition() and waited < timeout_ms:
        QTest.qWait(50)
        waited += 50
    return bool(condition())


def show_and_settle(win) -> None:
    win.show()
    QTest.qWait(200)


def make_page(tmp_path, name: str, title: str, body: str = "") -> str:
    path = tmp_path / name
    path.write_text(f"<!doctype html><title>{title}</title><h1>{title}</h1>{body}", encoding="utf-8")
    return path.as_uri()


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def serve_directory(directory, port: int = 0):

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(directory), **kwargs)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def run_js(page, code: str, timeout_ms: int = 5000):
    box: dict = {}
    page.runJavaScript(code, lambda value: box.setdefault("value", value))
    wait_until(lambda: "value" in box, timeout_ms)
    return box.get("value")


def element_center(page, element_id: str) -> QPoint:
    raw = run_js(
        page,
        f"(()=>{{const e=document.getElementById('{element_id}');e.scrollIntoView({{block:'center'}});"
        "const r=e.getBoundingClientRect();return JSON.stringify([r.x+r.width/2,r.y+r.height/2]);})()",
    )
    x, y = json.loads(raw)
    return QPoint(int(x), int(y))


def click(view, point: QPoint, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
    target = view.focusProxy() or view
    QTest.mouseClick(target, Qt.MouseButton.LeftButton, modifiers, point)
