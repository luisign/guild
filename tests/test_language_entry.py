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
    from PySide6.QtCore import QEventLoop, QLocale, QTimer
    from guild import i18n
    from guild.ui.main_window import MainWindow

    loop = QEventLoop()
    QTimer.singleShot(1200, loop.quit)
    loop.exec()
    window = [w for w in QApplication.topLevelWidgets() if isinstance(w, MainWindow) and w.isVisible()][0]
    print("LANGUAGE", i18n.current())
    print("SETTING", window.settings.language)
    print("PLACEHOLDER", window.address.placeholderText())
    print("BACK", window.back_button.toolTip())
    print("MENU", " | ".join(a.text().split(chr(9))[0] for a in window.menu_button.menu().actions() if not a.isSeparator()))
    print("LOCALE", QLocale().name())
    print("ACCEPT", window.page.profile().httpAcceptLanguage())
    print("CANCEL", QApplication.translate("QPlatformTheme", "Cancel"))
    return 0

QApplication.exec = staticmethod(fake_exec)
sys.argv = ["main.py", "about:blank"]
import main
sys.exit(main.main())
"""

def run_main(tmp_path):
    env = dict(os.environ)
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    env["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    env["XDG_CACHE_HOME"] = str(tmp_path / "cache")
    env["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{env.get('QTWEBENGINE_CHROMIUM_FLAGS', '')} {OFFLINE_FLAG}".strip()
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

def test_the_first_launch_is_in_portuguese(tmp_path):
    values = run_main(tmp_path)
    assert values["LANGUAGE"] == "pt-BR"
    assert values["SETTING"] == "pt-BR"
    assert values["PLACEHOLDER"] == "Pesquisar ou digitar um endereço"
    assert values["LOCALE"] == "pt_BR"
    assert values["ACCEPT"] == "pt-BR,pt;q=0.9,en;q=0.8"
    assert values["CANCEL"] == "Cancelar"

def test_the_saved_english_is_applied_when_the_browser_starts(tmp_path):
    write_conf(tmp_path, "[appearance]\nlanguage=en\n")
    values = run_main(tmp_path)
    assert values["LANGUAGE"] == "en"
    assert values["PLACEHOLDER"] == "Search or enter an address"
    assert values["BACK"] == "Back (Alt+←)"
    assert values["MENU"] == "History | Bookmarks | Find in page | Print | Developer tools | View page source | Zoom | Full screen | New window | New private window | Clear browsing data | Settings"
    assert values["LOCALE"] == "en_US"
    assert values["ACCEPT"] == "en-US,en;q=0.9"
    assert values["CANCEL"] == "Cancel"

def test_the_saved_spanish_is_applied_when_the_browser_starts(tmp_path):
    write_conf(tmp_path, "[appearance]\nlanguage=es\n")
    values = run_main(tmp_path)
    assert values["LANGUAGE"] == "es"
    assert values["PLACEHOLDER"] == "Buscar o escribir una dirección"
    assert values["MENU"].split(" | ")[0] == "Historial"
    assert values["LOCALE"] == "es_ES"
    assert values["ACCEPT"] == "es-ES,es;q=0.9,en;q=0.8"

def test_an_unknown_saved_language_starts_in_portuguese(tmp_path):
    write_conf(tmp_path, "[appearance]\nlanguage=fr\n")
    values = run_main(tmp_path)
    assert values["LANGUAGE"] == "pt-BR"
    assert values["SETTING"] == "pt-BR"
    assert values["PLACEHOLDER"] == "Pesquisar ou digitar um endereço"
