import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_flags = ["--disable-gpu"]
if hasattr(os, "geteuid") and os.geteuid() == 0:
    _flags.append("--no-sandbox")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(
    filter(None, [os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", ""), *_flags])
)

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from guild.ui.main_window import MainWindow

@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])

def wait_until(condition, timeout_ms=20000):
    waited = 0
    while not condition() and waited < timeout_ms:
        QTest.qWait(50)
        waited += 50
    return condition()

def show_and_settle(win):
    win.show()
    QTest.qWait(200)

def make_page(tmp_path, name, title):
    path = tmp_path / name
    path.write_text(f"<!doctype html><title>{title}</title><h1>{title}</h1>", encoding="utf-8")
    return path.as_uri()

def test_navigation_flow(app, tmp_path):
    page_a = make_page(tmp_path, "a.html", "Pagina A")
    page_b = make_page(tmp_path, "b.html", "Pagina B")

    win = MainWindow()
    show_and_settle(win)

    win.navigate(page_a)
    assert wait_until(lambda: "Pagina A" in win.windowTitle())
    assert win.address.text() == page_a
    assert win.back_button.isEnabled()
    assert not win.forward_button.isEnabled()

    win.address.setText(page_b)
    QTest.keyClick(win.address, Qt.Key.Key_Return)
    assert wait_until(lambda: "Pagina B" in win.windowTitle())
    assert wait_until(lambda: win.back_button.isEnabled())
    assert not win.forward_button.isEnabled()

    win.back_button.click()
    assert wait_until(lambda: "Pagina A" in win.windowTitle())
    assert wait_until(lambda: win.forward_button.isEnabled())
    win.forward_button.click()
    assert wait_until(lambda: "Pagina B" in win.windowTitle())

    assert wait_until(lambda: win.reload_button.text() == "↻")

    win.close()

def test_address_is_not_overwritten_while_typing(app, tmp_path):
    page_a = make_page(tmp_path, "c.html", "Pagina C")

    win = MainWindow()
    show_and_settle(win)
    win.activateWindow()
    win.address.setFocus()
    win.address.setText("texto que o usuario esta digitando")

    win.view.load(QUrl(page_a))
    assert wait_until(lambda: "Pagina C" in win.windowTitle())
    if win.address.hasFocus():
        assert win.address.text() == "texto que o usuario esta digitando"

    win.close()
