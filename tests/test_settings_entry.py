import os
import subprocess
import sys
from pathlib import Path
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from guild.core.session import SessionPage, SessionSnapshot
from guild.core.storage import Storage
from tests.helpers import make_page

ROOT = Path(__file__).resolve().parent.parent

OFFLINE_FLAG = "--proxy-server=socks5://127.0.0.1:1"

SCRIPT = """
import sys
from PySide6.QtWidgets import QApplication

def fake_exec():
    from PySide6.QtCore import QEventLoop, QTimer
    from guild.ui.main_window import MainWindow

    loop = QEventLoop()
    QTimer.singleShot(1500, loop.quit)
    loop.exec()
    windows = [w for w in QApplication.topLevelWidgets() if isinstance(w, MainWindow) and w.isVisible()]
    window = windows[0]
    print("WINDOWS", len(windows))
    print("URL", window.page.requestedUrl().toString())
    print("SHOWN", window.page.url().toString())
    print("PAGES", len(window.manager.graph.nodes()))
    print("ENGINE", window.settings.search_engine)
    print("STARTUP", window.settings.startup)
    print("PERSISTENT", window.settings.persistent)
    return 0

QApplication.exec = staticmethod(fake_exec)
sys.argv = ["main.py"] + sys.argv[1:]
import main
sys.exit(main.main())
"""

def run_main(tmp_path, *arguments):
    env = dict(os.environ)
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    env["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    env["XDG_CACHE_HOME"] = str(tmp_path / "cache")
    env["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{env.get('QTWEBENGINE_CHROMIUM_FLAGS', '')} {OFFLINE_FLAG}".strip()
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT, *arguments],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    assert result.returncode == 0, result.stderr[-1500:]
    return dict(line.split(" ", 1) for line in result.stdout.splitlines() if line.split(" ", 1)[0].isupper())

def write_conf(tmp_path, text):
    folder = tmp_path / "config" / "guild"
    folder.mkdir(parents=True)
    (folder / "guild.conf").write_text(text, encoding="utf-8")

def seed_session(tmp_path):
    first = make_page(tmp_path, "a.html", "Pagina A")
    second = make_page(tmp_path, "b.html", "Pagina B")
    folder = tmp_path / "data" / "guild"
    folder.mkdir(parents=True)
    store = Storage(folder / "guild.db")
    store.save_session(
        SessionSnapshot(
            (
                SessionPage(1, None, first, "Pagina A", 0.0, 0.0, 1),
                SessionPage(2, 1, second, "Pagina B", 10.0, 10.0, 2),
            ),
            2,
        )
    )
    store.close()

def test_the_first_launch_uses_the_defaults_and_keeps_the_file_out_of_the_way(tmp_path):
    values = run_main(tmp_path, "gatos fofos")
    assert values["PERSISTENT"] == "True"
    assert values["ENGINE"] == "DuckDuckGo"
    assert values["STARTUP"] == "restore"
    assert values["URL"].startswith("https://duckduckgo.com/")
    assert not (tmp_path / "config" / "guild" / "guild.conf").exists()

def test_the_saved_search_engine_is_used_for_the_address_given_at_launch(tmp_path):
    write_conf(tmp_path, "[search]\nengine=Bing\n")
    values = run_main(tmp_path, "gatos fofos")
    assert values["ENGINE"] == "Bing"
    assert values["URL"].startswith("https://www.bing.com/search?q=gatos")

def test_another_saved_engine_gives_another_address(tmp_path):
    write_conf(tmp_path, "[search]\nengine=Google\n")
    values = run_main(tmp_path, "gatos fofos")
    assert values["URL"].startswith("https://www.google.com/search?q=gatos")

def test_an_unknown_engine_in_the_file_falls_back_to_the_default(tmp_path):
    write_conf(tmp_path, "[search]\nengine=Inexistente\n")
    values = run_main(tmp_path, "gatos fofos")
    assert values["ENGINE"] == "DuckDuckGo"
    assert values["URL"].startswith("https://duckduckgo.com/")

def test_a_broken_file_does_not_stop_the_browser(tmp_path):
    write_conf(tmp_path, "isto nao e um arquivo valido\n[[[\n=\n")
    values = run_main(tmp_path, "about:blank")
    assert values["WINDOWS"] == "1"
    assert values["ENGINE"] == "DuckDuckGo"

def test_by_default_the_last_session_comes_back(tmp_path):
    seed_session(tmp_path)
    values = run_main(tmp_path)
    assert values["PAGES"] == "2"

def test_the_blank_page_preference_skips_the_saved_session(tmp_path):
    seed_session(tmp_path)
    write_conf(tmp_path, "[startup]\nmode=blank\n")
    values = run_main(tmp_path)
    assert values["STARTUP"] == "blank"
    assert values["PAGES"] == "1"
    assert values["SHOWN"] in ("", "about:blank")
    assert values["URL"].startswith("data:text/html")
