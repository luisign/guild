import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from guild.core.storage import Storage

ROOT = Path(__file__).resolve().parent.parent

WRITER = """
import sys
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from guild.core.storage import Storage
from guild.ui.window_manager import WindowManager

app = QApplication([])
storage = Storage(sys.argv[1])
windows = WindowManager(storage=storage, save_delay_ms=200)
window = windows.open_window("about:blank")

def build():
    manager = window.manager
    first = manager.current_id
    second = manager.open_page("about:blank", parent_id=first, load=False)
    third = manager.open_page("about:blank", parent_id=second, load=False)
    manager.move_node(second, 321.0, 123.0)
    manager.activate(second)

def announce():
    print("PRONTO", flush=True)

QTimer.singleShot(300, build)
QTimer.singleShot(1500, announce)
sys.exit(app.exec())
"""

READER = """
import sys
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from guild.core.storage import Storage
from guild.ui.window_manager import WindowManager

app = QApplication([])
storage = Storage(sys.argv[1])
windows = WindowManager(storage=storage)
window = windows.open_window()
graph = window.manager.graph
print("NOS", [(n.id, n.parent_id, n.x, n.y) for n in graph.nodes()], flush=True)
print("ATIVA", graph.active_id, flush=True)
QTimer.singleShot(1200, windows.shutdown)
QTimer.singleShot(1300, app.quit)
sys.exit(app.exec())
"""

def environment(tmp_path):
    env = dict(os.environ)
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    env["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    env["XDG_CACHE_HOME"] = str(tmp_path / "cache")
    return env

def test_the_map_is_not_lost_when_the_process_is_killed(tmp_path):
    path = tmp_path / "guild.db"
    env = environment(tmp_path)
    writer = subprocess.Popen(
        [sys.executable, "-c", WRITER, str(path)],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        line = ""
        while "PRONTO" not in line:
            line = writer.stdout.readline()
            assert line, writer.stderr.read()[-1500:]
        writer.kill()
        writer.wait(timeout=20)
    finally:
        if writer.poll() is None:
            writer.kill()
    assert writer.returncode == -9

    store = Storage(path)
    snapshot = store.load_session()
    store.close()
    assert snapshot is not None
    assert [(p.page_id, p.parent_id) for p in snapshot.pages] == [(1, None), (2, 1), (3, 2)]
    assert snapshot.active_id == 2
    moved = [p for p in snapshot.pages if p.page_id == 2][0]
    assert (moved.x, moved.y) == (321.0, 123.0)

    reader = subprocess.run(
        [sys.executable, "-c", READER, str(path)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert reader.returncode == 0, reader.stderr[-1500:]
    lines = dict(line.split(" ", 1) for line in reader.stdout.splitlines() if line.split(" ", 1)[0].isupper())
    assert "(2, 1, 321.0, 123.0)" in lines["NOS"] and "(3, 2," in lines["NOS"]
    assert lines["ATIVA"].strip() == "2"
