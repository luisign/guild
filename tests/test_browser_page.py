import shutil
import ssl
import subprocess
import threading
import http.server
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import Qt, QUrl, qInstallMessageHandler
from PySide6.QtTest import QTest
from guild.ui.browser_page import ERROR_CERTIFICATE, ERROR_NETWORK
from guild.ui.main_window import MainWindow
from tests.helpers import (
    click,
    element_center,
    free_port,
    make_page,
    run_js,
    serve_directory,
    show_and_settle,
    wait_until,
)

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    yield win
    win.close()

def test_connection_refused_shows_own_error_page(window):
    url = f"http://127.0.0.1:{free_port()}/"
    window.navigate(url)
    assert wait_until(lambda: window.page.error_kind == ERROR_NETWORK)
    assert wait_until(lambda: window.page.title() == "O site recusou a conexão")
    assert window.address.text() == url
    assert window.security_label.isHidden()

def test_back_from_error_page_returns_in_one_step(window, tmp_path):
    page_a = make_page(tmp_path, "a.html", "Pagina A")
    window.navigate(page_a)
    assert wait_until(lambda: window.page.title() == "Pagina A")
    count_before = window.page.history().count()

    window.navigate(f"http://127.0.0.1:{free_port()}/")
    assert wait_until(lambda: window.page.title() == "O site recusou a conexão")
    assert window.page.history().count() == count_before + 1

    window.back_button.click()
    assert wait_until(lambda: window.page.title() == "Pagina A")
    assert window.page.error_kind is None

def test_reload_retries_the_real_address(window, tmp_path):
    port = free_port()
    window.navigate(f"http://127.0.0.1:{port}/index.html")
    assert wait_until(lambda: window.page.title() == "O site recusou a conexão")

    (tmp_path / "index.html").write_text("<title>Voltou</title>ok", encoding="utf-8")
    server, _ = serve_directory(tmp_path, port)
    try:
        window.view.reload()
        assert wait_until(lambda: window.page.title() == "Voltou")
        assert window.page.error_kind is None
        assert window.security_label.text() == "Não seguro"
        assert window.security_label.property("state") == "insecure"
    finally:
        server.shutdown()

@pytest.fixture
def https_server(tmp_path):
    if not shutil.which("openssl"):
        pytest.skip("openssl não encontrado")
    key, cert = tmp_path / "key.pem", tmp_path / "cert.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key),
         "-out", str(cert), "-days", "1", "-subj", "/CN=localhost"],
        check=True, capture_output=True,
    )
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<title>Nao deveria carregar</title>x", encoding="utf-8")

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(web), **k)

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(cert), str(key))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()

def test_certificate_error_is_rejected_with_own_page(window, https_server):
    url = f"https://127.0.0.1:{https_server}/index.html"
    window.navigate(url)
    assert wait_until(lambda: window.page.error_kind == ERROR_CERTIFICATE)
    assert wait_until(lambda: window.page.title() == "Conexão não segura")
    assert window.address.text() == url

    interactive = run_js(window.page, "document.querySelectorAll('a,button,input,form').length")
    assert interactive == 0
    assert "Nao deveria" not in window.page.title()

    assert window.security_label.isVisible()
    assert window.security_label.text() == "Certificado inválido"
    assert window.security_label.property("state") == "error"

def test_security_badge_for_http_page(window, tmp_path):
    (tmp_path / "index.html").write_text("<title>Local HTTP</title>ok", encoding="utf-8")
    server, port = serve_directory(tmp_path)
    try:
        window.navigate(f"http://127.0.0.1:{port}/index.html")
        assert wait_until(lambda: window.page.title() == "Local HTTP")
        assert window.security_label.isVisible()
        assert window.security_label.text() == "Não seguro"
        assert window.security_label.property("state") == "insecure"
    finally:
        server.shutdown()

def test_no_badge_for_local_files(window, tmp_path):
    window.navigate(make_page(tmp_path, "a.html", "Arquivo"))
    assert wait_until(lambda: window.page.title() == "Arquivo")
    assert window.security_label.isHidden()

_LINKS = (
    '<p><a id="plain" href="b.html">normal</a></p>'
    '<p><a id="blank" href="b.html" target="_blank">nova</a></p>'
)

def _open_links_page(window, tmp_path):
    make_page(tmp_path, "b.html", "Pagina B")
    url = make_page(tmp_path, "links.html", "Links", _LINKS)
    window.navigate(url)
    assert wait_until(lambda: window.page.title() == "Links")
    QTest.qWait(300)
    return url

def test_target_blank_by_click_opens_a_child_page_in_the_foreground(window, tmp_path):
    _open_links_page(window, tmp_path)
    origin = window.manager.current_id
    click(window.view, element_center(window.page, "blank"))
    assert wait_until(lambda: window.page.title() == "Pagina B")
    assert len(window.manager.graph) == 2
    assert window.manager.current_id != origin
    assert window.manager.graph.get(window.manager.current_id).parent_id == origin

def test_plain_click_navigates_the_same_page_without_creating_a_node(window, tmp_path):
    _open_links_page(window, tmp_path)
    origin = window.manager.current_id
    click(window.view, element_center(window.page, "plain"))
    assert wait_until(lambda: window.page.title() == "Pagina B")
    assert len(window.manager.graph) == 1 and window.manager.current_id == origin

def test_ctrl_click_opens_a_child_page_in_the_background(window, tmp_path):
    _open_links_page(window, tmp_path)
    origin = window.manager.current_id
    click(window.view, element_center(window.page, "plain"), Qt.KeyboardModifier.ControlModifier)
    assert wait_until(lambda: len(window.manager.graph) == 2)
    assert window.manager.current_id == origin
    assert window.page.title() == "Links"
    child = [n for n in window.manager.graph.nodes() if n.id != origin][0]
    assert child.parent_id == origin and child.unseen
    assert window.manager.graph.has_unseen

def test_automatic_popup_is_blocked(window, tmp_path):
    make_page(tmp_path, "b.html", "Pagina B")
    url = make_page(tmp_path, "auto.html", "Auto", "<script>window.open('b.html')</script>")
    blocked = []
    window.page.new_window_blocked.connect(blocked.append)
    window.navigate(url)
    assert wait_until(lambda: len(blocked) == 1)
    assert window.page.title() == "Auto"
    QTest.qWait(300)
    assert len(window.manager.graph) == 1

def _find_counter(window):
    return window.find_bar.counter.text()

def test_find_bar_flow(window, tmp_path):
    window.navigate(make_page(tmp_path, "t.html", "Texto", "<p>casa casa casa e uma outra</p>"))
    assert wait_until(lambda: window.page.title() == "Texto")

    window.open_find_bar()
    assert window.find_bar.isVisible()
    assert window.find_bar.geometry().right() <= window.content.geometry().right()
    assert window.find_bar.geometry().top() >= window.content.geometry().top()
    assert window.find_bar.geometry().top() > window.top_bar.geometry().bottom()

    window.find_bar.field.setText("casa")
    assert wait_until(lambda: _find_counter(window) == "1/3")

    QTest.keyClick(window.find_bar.field, Qt.Key.Key_Return)
    assert wait_until(lambda: _find_counter(window) == "2/3")

    QTest.keyClick(window.find_bar.field, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert wait_until(lambda: _find_counter(window) == "1/3")

    window.find_bar.field.setText("zzz")
    assert wait_until(lambda: _find_counter(window) == "Nenhum resultado")

    QTest.keyClick(window.find_bar.field, Qt.Key.Key_Escape)
    assert not window.find_bar.isVisible()

def test_window_accepts_off_the_record_profile(app, tmp_path):
    from PySide6.QtWebEngineCore import QWebEngineProfile
    from shiboken6 import delete as delete_qobject

    messages = []
    previous = qInstallMessageHandler(lambda mode, ctx, msg: messages.append(msg))
    try:
        profile = QWebEngineProfile()
        win = MainWindow(profile=profile)
        show_and_settle(win)
        assert win.page.profile() is profile
        assert profile.isOffTheRecord()
        win.navigate(make_page(tmp_path, "p.html", "Privada"))
        assert wait_until(lambda: win.page.title() == "Privada")

        win.close()
        delete_qobject(win)
        QTest.qWait(200)
        delete_qobject(profile)
        QTest.qWait(200)
    finally:
        qInstallMessageHandler(previous)
    assert not [m for m in messages if "Release of profile" in m]
