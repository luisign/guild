import os
import subprocess
import sys
from pathlib import Path
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

ROOT = Path(__file__).resolve().parent.parent

OFFLINE_FLAG = "--proxy-server=socks5://127.0.0.1:1"

SCRIPT = """
import sys
from PySide6.QtWidgets import QApplication

def fake_exec():
    from PySide6.QtCore import QEventLoop, QTimer
    from guild.ui import scaling
    from guild.ui.main_window import MainWindow

    loop = QEventLoop()
    QTimer.singleShot(1200, loop.quit)
    loop.exec()
    window = [w for w in QApplication.topLevelWidgets() if isinstance(w, MainWindow) and w.isVisible()][0]
    answer = []
    wait = QEventLoop()
    window.page.runJavaScript("window.devicePixelRatio", lambda value: (answer.append(value), wait.quit()))
    QTimer.singleShot(5000, wait.quit)
    wait.exec()
    print("SCREEN", QApplication.primaryScreen().devicePixelRatio())
    print("ACTIVE", scaling.active())
    print("SETTING", window.settings.ui_scale)
    print("ZOOM", round(window.page.zoomFactor(), 4))
    print("PAGEDPR", round(answer[0], 4) if answer else None)
    print("SIZE", window.width(), window.height())
    print("GRAB", window.grab().width())
    return 0

QApplication.exec = staticmethod(fake_exec)
sys.argv = ["main.py", "about:blank"]
import main
sys.exit(main.main())
"""

def run_main(tmp_path, extra_env=None):
    env = dict(os.environ)
    env.pop("QT_SCALE_FACTOR", None)
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    env["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    env["XDG_CACHE_HOME"] = str(tmp_path / "cache")
    env["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{env.get('QTWEBENGINE_CHROMIUM_FLAGS', '')} {OFFLINE_FLAG}".strip()
    env.update(extra_env or {})
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT],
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

def test_the_first_launch_is_not_scaled(tmp_path):
    values = run_main(tmp_path)
    assert float(values["SCREEN"]) == 1.0
    assert float(values["ACTIVE"]) == 1.0
    assert values["SETTING"] == "100"
    assert float(values["ZOOM"]) == 1.0
    assert float(values["PAGEDPR"]) == 1.0
    assert values["SIZE"] == "1200 800"

@pytest.mark.parametrize(
    "percent, size",
    [(150, "800 533"), (125, "960 640")],
)
def test_the_saved_scale_is_applied_when_the_browser_starts(tmp_path, percent, size):
    write_conf(tmp_path, f"[appearance]\nscale={percent}\n")
    values = run_main(tmp_path)
    factor = percent / 100
    assert float(values["SCREEN"]) == pytest.approx(factor)
    assert float(values["ACTIVE"]) == pytest.approx(factor)
    assert values["SETTING"] == str(percent)
    assert float(values["ZOOM"]) == pytest.approx(1 / factor, abs=1e-3)
    assert float(values["PAGEDPR"]) == pytest.approx(1.0, abs=1e-3)
    assert values["SIZE"] == size

def test_the_window_is_as_big_on_screen_as_before(tmp_path):
    write_conf(tmp_path, "[appearance]\nscale=150\n")
    values = run_main(tmp_path)
    assert int(values["GRAB"]) == 1200

def test_a_saved_ninety_percent_starts_normally(tmp_path):
    write_conf(tmp_path, "[appearance]\nscale=90\n")
    values = run_main(tmp_path)
    assert float(values["SCREEN"]) == 1.0
    assert float(values["ACTIVE"]) == 1.0
    assert values["SETTING"] == "100"
    assert float(values["ZOOM"]) == 1.0
    assert values["SIZE"] == "1200 800"

def test_an_unusable_saved_scale_starts_normally(tmp_path):
    write_conf(tmp_path, "[appearance]\nscale=banana\n")
    values = run_main(tmp_path)
    assert float(values["SCREEN"]) == 1.0
    assert values["SETTING"] == "100"
    assert values["SIZE"] == "1200 800"

def test_a_scale_from_the_environment_is_left_alone(tmp_path):
    write_conf(tmp_path, "[appearance]\nscale=150\n")
    values = run_main(tmp_path, {"QT_SCALE_FACTOR": "2"})
    assert float(values["SCREEN"]) == 2.0
    assert float(values["ACTIVE"]) == 1.0
    assert float(values["ZOOM"]) == 1.0
    assert float(values["PAGEDPR"]) == 2.0
