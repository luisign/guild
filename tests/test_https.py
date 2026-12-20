import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

ROOT = Path(__file__).resolve().parent.parent

HAS_OPENSSL = shutil.which("openssl") is not None
HAS_CERTUTIL = shutil.which("certutil") is not None

pytestmark = pytest.mark.skipif(not HAS_OPENSSL, reason="openssl não encontrado")

SCRIPT = """
import json
import socket
import ssl
import sys
import threading
import time

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from guild.core.storage import Storage
from guild.ui.browser_profile import create_private_profile
from guild.ui.main_window import MainWindow
from tests.helpers import run_js, serve_directory, show_and_settle, wait_until

CERTS = sys.argv[1]
SCENARIOS = sys.argv[2].split(",")
PAGE = "<!doctype html><title>Carregou</title><h1>ok</h1>"

class Site:
    def __init__(self, name, delay=0.0, body=PAGE):
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(8)
        self.port = self.listener.getsockname()[1]
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(f"{CERTS}/{name}.pem", f"{CERTS}/{name}.key")
        self.delay = delay
        self.body = body
        threading.Thread(target=self.loop, daemon=True).start()

    @property
    def url(self):
        return f"https://127.0.0.1:{self.port}/"

    def loop(self):
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self.handle, args=(connection,), daemon=True).start()

    def handle(self, connection):
        try:
            time.sleep(self.delay)
            tls = self.context.wrap_socket(connection, server_side=True)
            data = b""
            while b"\\r\\n\\r\\n" not in data:
                chunk = tls.recv(4096)
                if not chunk:
                    break
                data += chunk
            body = self.body.encode()
            head = b"HTTP/1.1 200 OK\\r\\nContent-Type: text/html; charset=utf-8\\r\\nContent-Length: %d\\r\\nConnection: close\\r\\n\\r\\n" % len(body)
            tls.sendall(head + body)
            tls.close()
        except Exception:
            connection.close()

def stalling_server():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)

    def handle(connection):
        try:
            connection.recv(4096)
            connection.sendall(
                b"HTTP/1.1 200 OK\\r\\nContent-Type: text/html; charset=utf-8\\r\\nContent-Length: 100000\\r\\n\\r\\n"
                b"<!doctype html><title>Parcial</title><p>comecou</p>"
            )
            time.sleep(8)
        except Exception:
            pass
        finally:
            connection.close()

    def serve():
        while True:
            try:
                connection, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=handle, args=(connection,), daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    return listener, listener.getsockname()[1]

def closed_port():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port

app = QApplication([])
storage = Storage()
window = MainWindow(storage=storage)
show_and_settle(window)

def observe(win):
    label = win.security_label
    shown = label.isVisible()
    return {
        "kind": win.page.error_kind,
        "displayed": win.page.displayed_error,
        "title": win.page.title(),
        "badge": shown,
        "text": label.text() if shown else "",
        "state": label.property("state") if shown else None,
        "tip": label.toolTip() if shown else "",
        "url": win.view.url().toString(),
        "address": win.address.text(),
        "loading": win._loading,
        "body": run_js(win.page, "document.body ? document.body.innerText : ''") or "",
    }

def open_url(win, url, until):
    win.navigate("about:blank")
    QTest.qWait(250)
    win.navigate(url)
    assert wait_until(until, 15000), "tempo esgotado em " + url
    QTest.qWait(300)

def loaded(win):
    return win.page.title() == "Carregou" and not win._loading

def rejected(win):
    return win.page.error_kind == "certificate"

results = {}

def run(name):
    if name == "good":
        site = Site("good")
        open_url(window, site.url, lambda: loaded(window))
        results["good"] = observe(window)
        window.view.reload()
        QTest.qWait(200)
        wait_until(lambda: loaded(window), 15000)
        QTest.qWait(300)
        results["good_reload"] = observe(window)
    elif name in ("expired", "future", "wronghost", "untrusted"):
        site = Site(name)
        open_url(window, site.url, lambda: rejected(window))
        results[name] = observe(window)
    elif name == "back":
        good, bad = Site("good"), Site("expired")
        open_url(window, good.url, lambda: loaded(window))
        window.navigate(bad.url)
        assert wait_until(lambda: rejected(window), 15000)
        QTest.qWait(300)
        results["back_before"] = observe(window)
        window.view.back()
        assert wait_until(lambda: loaded(window), 15000)
        QTest.qWait(300)
        results["back_after"] = observe(window)
    elif name == "recover":
        good, bad = Site("good"), Site("expired")
        open_url(window, bad.url, lambda: rejected(window))
        window.navigate(good.url)
        assert wait_until(lambda: loaded(window), 15000)
        QTest.qWait(300)
        results["recover"] = observe(window)
    elif name == "slow":
        site = Site("untrusted", delay=2.5)
        open_url(window, site.url, lambda: rejected(window))
        results["slow_first"] = observe(window)
        window.view.reload()
        QTest.qWait(300)
        results["slow_pending_a"] = observe(window)
        QTest.qWait(600)
        results["slow_pending_b"] = observe(window)
        assert wait_until(lambda: rejected(window) and not window._loading, 15000)
        QTest.qWait(300)
        results["slow_done"] = observe(window)
        window.view.reload()
        QTest.qWait(400)
        window.view.stop()
        QTest.qWait(600)
        results["slow_stopped"] = observe(window)
        QTest.qWait(2500)
    elif name == "subresources":
        bad = Site("untrusted")
        body = (
            "<!doctype html><title>Carregou</title><h1>principal</h1>"
            f'<img id="i" src="{bad.url}x.png"><iframe id="f" src="{bad.url}"></iframe>'
        )
        site = Site("good", body=body)
        open_url(window, site.url, lambda: loaded(window))
        QTest.qWait(1500)
        data = observe(window)
        data["image_width"] = run_js(window.page, "document.getElementById('i').naturalWidth")
        results["subresources"] = data
    elif name == "http":
        import pathlib
        import tempfile

        folder = pathlib.Path(tempfile.mkdtemp())
        (folder / "index.html").write_text(PAGE, encoding="utf-8")
        server, port = serve_directory(folder)
        open_url(window, f"http://127.0.0.1:{port}/index.html", lambda: loaded(window))
        results["http"] = observe(window)
        server.shutdown()
    elif name == "stalled":
        bad = Site("expired")
        listener, port = stalling_server()
        open_url(window, bad.url, lambda: rejected(window))
        results["stalled_before"] = observe(window)
        window.navigate(f"http://127.0.0.1:{port}/")
        assert wait_until(lambda: window.page.title() == "Parcial", 15000)
        QTest.qWait(400)
        results["stalled"] = observe(window)
        window.view.stop()
        QTest.qWait(300)
        listener.close()
    elif name == "refused":
        good = Site("good")
        port = closed_port()
        open_url(window, good.url, lambda: loaded(window))
        window.navigate(f"http://127.0.0.1:{port}/")
        assert wait_until(lambda: window.page.displayed_error == "network", 15000)
        QTest.qWait(300)
        data = observe(window)
        data["refused_url"] = f"http://127.0.0.1:{port}/"
        results["refused"] = data
    elif name == "private":
        private = MainWindow(profile=create_private_profile(), private=True)
        show_and_settle(private)
        good, bad = Site("good"), Site("expired")
        open_url(private, good.url, lambda: loaded(private))
        results["private_good"] = observe(private)
        open_url(private, bad.url, lambda: rejected(private))
        results["private_bad"] = observe(private)
        private.close()

for scenario in SCENARIOS:
    run(scenario)

results["visits"] = [visit.url for visit in storage.visits()]
print("RESULT " + json.dumps(results), flush=True)
sys.stdout.flush()
import os
os._exit(0)
"""

def openssl(*arguments):
    result = subprocess.run(["openssl", *arguments], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr

def issue(directory, name, common_name, alt_names, start, end, signer=None):
    key, request, certificate = (directory / f"{name}.{ext}" for ext in ("key", "csr", "pem"))
    openssl(
        "req", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(request),
        "-subj", f"/CN={common_name}", "-addext", f"subjectAltName={alt_names}",
    )
    if signer is None:
        openssl(
            "ca", "-config", str(directory / "ca.cnf"), "-batch", "-selfsign", "-keyfile", str(key),
            "-in", str(request), "-out", str(certificate), "-startdate", start, "-enddate", end,
        )
        return
    openssl(
        "ca", "-config", str(directory / "ca.cnf"), "-batch", "-keyfile", str(directory / "root.key"),
        "-cert", str(directory / "root.pem"), "-in", str(request), "-out", str(certificate),
        "-startdate", start, "-enddate", end,
    )

CA_CONFIG = """[ca]
default_ca = CA_default
[CA_default]
dir = DIRECTORY
database = $dir/index.txt
new_certs_dir = $dir
serial = $dir/serial
default_md = sha256
policy = policy_any
unique_subject = no
copy_extensions = copy
[policy_any]
commonName = supplied
"""

@pytest.fixture(scope="module")
def pki(tmp_path_factory):
    directory = tmp_path_factory.mktemp("pki")
    (directory / "ca.cnf").write_text(CA_CONFIG.replace("DIRECTORY", str(directory)), encoding="utf-8")
    (directory / "index.txt").write_text("", encoding="utf-8")
    (directory / "serial").write_text("01\n", encoding="utf-8")
    openssl(
        "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(directory / "root.key"),
        "-out", str(directory / "root.pem"), "-days", "3650", "-subj", "/CN=Guild Test Root",
        "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
    )
    local = "IP:127.0.0.1,DNS:localhost"
    issue(directory, "good", "localhost", local, "20260101000000Z", "20300101000000Z", signer=True)
    issue(directory, "expired", "localhost", local, "20200101000000Z", "20200102000000Z", signer=True)
    issue(directory, "future", "localhost", local, "20300101000000Z", "20310101000000Z", signer=True)
    issue(directory, "wronghost", "other.example", "DNS:other.example", "20260101000000Z", "20300101000000Z", signer=True)
    issue(directory, "untrusted", "localhost", local, "20260101000000Z", "20300101000000Z")
    return directory

def spki_hash(certificate: Path) -> str:
    public = subprocess.run(["openssl", "x509", "-in", str(certificate), "-pubkey", "-noout"], check=True, capture_output=True).stdout
    der = subprocess.run(["openssl", "pkey", "-pubin", "-outform", "der"], input=public, check=True, capture_output=True).stdout
    digest = subprocess.run(["openssl", "dgst", "-sha256", "-binary"], input=der, check=True, capture_output=True).stdout
    return base64.b64encode(digest).decode()

def run_browser(pki, tmp_path, scenarios, trust):
    home = tmp_path / "home"
    home.mkdir()
    env = dict(os.environ)
    env["HOME"] = str(home)
    for key in ("DATA", "CONFIG", "CACHE"):
        env[f"XDG_{key}_HOME"] = str(tmp_path / key.lower())
    env["PYTHONPATH"] = str(ROOT)
    flags = env.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split()
    if trust == "nss":
        database = home / ".pki" / "nssdb"
        database.mkdir(parents=True)
        subprocess.run(["certutil", "-d", f"sql:{database}", "-N", "--empty-password"], check=True, capture_output=True)
        subprocess.run(
            ["certutil", "-d", f"sql:{database}", "-A", "-t", "C,,", "-n", "Guild Test Root", "-i", str(pki / "root.pem")],
            check=True, capture_output=True,
        )
    else:
        flags.append(f"--ignore-certificate-errors-spki-list={spki_hash(pki / 'good.pem')}")
    env["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(flags)
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT, str(pki), ",".join(scenarios)],
        capture_output=True, text=True, timeout=240, env=env, cwd=ROOT,
    )
    lines = [line for line in result.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, result.stderr[-3000:]
    return json.loads(lines[-1][len("RESULT "):])

ALL = ["good", "expired", "future", "wronghost", "untrusted", "back", "recover", "slow", "subresources", "http", "private", "stalled", "refused"]

@pytest.fixture(scope="module")
def trusted(pki, tmp_path_factory):
    if not HAS_CERTUTIL:
        pytest.skip("certutil (libnss3-tools) não encontrado")
    return run_browser(pki, tmp_path_factory.mktemp("nss"), ALL, "nss")

@pytest.fixture(scope="module")
def by_hash(pki, tmp_path_factory):
    return run_browser(pki, tmp_path_factory.mktemp("spki"), ["good", "untrusted"], "spki")

def assert_lock(observed):
    assert observed["kind"] is None
    assert observed["displayed"] is None
    assert observed["badge"] is True
    assert observed["state"] == "secure"
    assert observed["text"] == ""
    assert observed["tip"] == "Conexão segura (HTTPS)"

def assert_rejected(observed, message):
    assert observed["kind"] == "certificate"
    assert observed["displayed"] == "certificate"
    assert observed["title"] == "Conexão não segura"
    assert observed["badge"] is True
    assert observed["state"] == "error"
    assert observed["text"] == "Certificado inválido"
    assert message in observed["body"]
    assert "Carregou" not in observed["body"]
    assert "Por segurança, o Guild não carrega esta página" in observed["body"]

def test_a_valid_https_page_loads_and_shows_the_lock(by_hash):
    observed = by_hash["good"]
    assert observed["title"] == "Carregou"
    assert observed["body"].strip() == "ok"
    assert observed["url"].startswith("https://127.0.0.1:")
    assert_lock(observed)

def test_the_lock_stays_after_reloading_a_valid_page(by_hash):
    assert_lock(by_hash["good_reload"])

def test_a_certificate_from_an_unknown_authority_is_rejected(by_hash):
    observed = by_hash["untrusted"]
    assert_rejected(observed, "não foi emitido por uma autoridade confiável")
    assert "ERR_CERT_AUTHORITY_INVALID" in observed["body"]

def test_the_rejected_address_stays_in_the_address_bar(by_hash):
    observed = by_hash["untrusted"]
    assert observed["address"] == observed["url"]
    assert observed["url"].startswith("https://127.0.0.1:")

def test_a_valid_https_page_loads_with_a_trusted_authority(trusted):
    assert_lock(trusted["good"])
    assert trusted["good"]["body"].strip() == "ok"

def test_an_expired_certificate_is_rejected_with_its_own_message(trusted):
    observed = trusted["expired"]
    assert_rejected(observed, "expirou ou ainda não é válido")
    assert "ERR_CERT_DATE_INVALID" in observed["body"]

def test_a_certificate_that_is_not_valid_yet_is_rejected_the_same_way(trusted):
    observed = trusted["future"]
    assert_rejected(observed, "expirou ou ainda não é válido")
    assert "ERR_CERT_DATE_INVALID" in observed["body"]

def test_a_certificate_for_another_address_is_rejected(trusted):
    observed = trusted["wronghost"]
    assert_rejected(observed, "emitido para outro endereço")
    assert "ERR_CERT_COMMON_NAME_INVALID" in observed["body"]

def test_an_untrusted_self_signed_certificate_is_rejected_even_when_others_are_trusted(trusted):
    assert_rejected(trusted["untrusted"], "não foi emitido por uma autoridade confiável")

def test_the_rejected_page_has_no_way_to_proceed(trusted):
    for name in ("expired", "future", "wronghost", "untrusted"):
        body = trusted[name]["body"].lower()
        assert "prosseguir" not in body and "continuar" not in body and "avançar" not in body

def test_going_back_from_a_rejected_page_restores_the_lock_of_the_page_before(trusted):
    assert_lock(trusted["back_after"])
    assert trusted["back_after"]["url"].startswith("https://127.0.0.1:")
    assert trusted["back_before"]["state"] == "error"

def test_a_valid_page_after_a_rejected_one_shows_the_lock_again(trusted):
    assert_lock(trusted["recover"])

def test_reloading_a_rejected_page_never_flashes_the_lock(trusted):
    for key in ("slow_first", "slow_pending_a", "slow_pending_b", "slow_done"):
        observed = trusted[key]
        assert observed["badge"] is True, key
        assert observed["state"] == "error", key
        assert observed["text"] == "Certificado inválido", key
    assert trusted["slow_pending_a"]["loading"] is True
    assert trusted["slow_pending_b"]["loading"] is True
    assert trusted["slow_done"]["loading"] is False

def test_stopping_the_reload_of_a_rejected_page_keeps_the_warning(trusted):
    observed = trusted["slow_stopped"]
    assert observed["loading"] is False
    assert observed["state"] == "error"
    assert observed["displayed"] == "certificate"
    assert observed["title"] == "Conexão não segura"

def test_a_bad_certificate_inside_a_valid_page_does_not_replace_it(trusted):
    observed = trusted["subresources"]
    assert observed["title"] == "Carregou"
    assert "principal" in observed["body"]
    assert observed["kind"] is None
    assert observed["image_width"] == 0
    assert observed["state"] == "secure"

def test_a_plain_http_page_is_marked_as_not_secure(trusted):
    observed = trusted["http"]
    assert observed["state"] == "insecure"
    assert observed["text"] == "Não seguro"
    assert observed["kind"] is None

def test_a_private_window_treats_certificates_the_same_way(trusted):
    assert_lock(trusted["private_good"])
    assert_rejected(trusted["private_bad"], "expirou ou ainda não é válido")

def test_rejected_pages_are_not_saved_in_the_history(trusted):
    visits = trusted["visits"]
    assert trusted["good"]["url"] in visits
    for name in ("expired", "future", "wronghost", "untrusted", "back_before"):
        assert trusted[name]["url"] not in visits, name

def test_the_rejected_page_shows_the_address_that_was_refused(trusted):
    for name in ("expired", "future", "wronghost", "untrusted", "back_before"):
        observed = trusted[name]
        assert observed["url"] in observed["body"], name

def test_a_page_that_is_still_loading_after_a_rejected_one_drops_the_warning(trusted):
    assert trusted["stalled_before"]["state"] == "error"
    observed = trusted["stalled"]
    assert observed["loading"] is True
    assert observed["title"] == "Parcial"
    assert observed["displayed"] is None
    assert observed["state"] == "insecure"
    assert observed["text"] == "Não seguro"

def test_a_network_error_shows_the_failed_address_and_no_badge(trusted):
    observed = trusted["refused"]
    assert observed["displayed"] == "network"
    assert observed["kind"] == "network"
    assert observed["badge"] is False
    assert observed["refused_url"] in observed["body"]
    assert "O site recusou a conexão" in observed["body"]
