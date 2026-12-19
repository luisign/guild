import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

ROOT = Path(__file__).resolve().parent.parent

SCRIPT = """
import sys
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

def fake_exec():
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(1200, loop.quit)
    loop.exec()
    visible = [w for w in QApplication.topLevelWidgets() if w.isVisible()]
    print("DESKTOP", QGuiApplication.desktopFileName())
    print("NAME", QGuiApplication.applicationName())
    print("ICON", not QGuiApplication.windowIcon().isNull())
    print("WINDOWS", len(visible))
    print("COMM", open("/proc/self/comm").read().strip())
    return 0

QApplication.exec = staticmethod(fake_exec)
sys.argv = ["main.py", "about:blank"]
import os
from pathlib import Path
import guild.ui.app_identity as identity
identity.ICON_PATH = Path(os.environ["TEST_ICON"])
import main
sys.exit(main.main())
"""

def launch_main(tmp_path, icon: Path):
    env = dict(os.environ)
    env["TEST_ICON"] = str(icon)
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    env["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    env["XDG_CACHE_HOME"] = str(tmp_path / "cache")
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert result.returncode == 0, result.stderr[-1500:]
    return result

def run_main(tmp_path, icon: Path):
    result = launch_main(tmp_path, icon)
    return dict(line.split(" ", 1) for line in result.stdout.splitlines() if line.split(" ", 1)[0].isupper())

@pytest.fixture
def png(app, tmp_path):
    from PySide6.QtGui import QColor, QPixmap

    pixmap = QPixmap(200, 200)
    pixmap.fill(QColor(20, 90, 160))
    path = tmp_path / "icone.png"
    assert pixmap.save(str(path), "PNG")
    return path

@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="nome do processo só em Linux")
def test_entry_point_applies_the_app_identity_and_opens_one_window(tmp_path, png):
    values = run_main(tmp_path, png)
    assert values["DESKTOP"] == "guild"
    assert values["NAME"] == "Guild"
    assert values["WINDOWS"] == "1"
    assert values["COMM"] == "Guild"

def test_entry_point_sets_the_window_icon_from_the_png(tmp_path, png):
    assert run_main(tmp_path, png)["ICON"] == "True"

def test_entry_point_runs_without_the_png(tmp_path):
    values = run_main(tmp_path, tmp_path / "ausente.png")
    assert values["ICON"] == "False"
    assert values["DESKTOP"] == "guild" and values["WINDOWS"] == "1"

def test_entry_point_keeps_the_data_in_the_user_folders_and_shuts_down_cleanly(tmp_path, png):
    result = launch_main(tmp_path, png)
    database = tmp_path / "data" / "guild" / "guild.db"
    assert database.is_file()
    assert (tmp_path / "data" / "guild" / "profile").is_dir()
    assert (tmp_path / "cache" / "guild" / "http").is_dir()
    assert "Release of profile requested" not in result.stderr
    from guild.core.storage import Storage

    store = Storage(database)
    snapshot = store.load_session()
    store.close()
    assert snapshot is not None and len(snapshot.pages) == 1

def test_entry_point_creates_nothing_inside_the_source_tree(tmp_path, png):
    before = {p for p in ROOT.rglob("*.db")}
    run_main(tmp_path, png)
    assert {p for p in ROOT.rglob("*.db")} == before
