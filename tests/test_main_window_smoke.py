import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest

from guild.ui.main_window import MainWindow
from tests.helpers import make_page, show_and_settle, wait_until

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

    assert wait_until(lambda: win.reload_button.property("mode") == "reload")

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
