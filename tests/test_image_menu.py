from __future__ import annotations
import base64
import http.server
import threading
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, Qt, QUrl
from PySide6.QtGui import QColor, QGuiApplication, QImage
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineContextMenuRequest
from PySide6.QtWidgets import QApplication, QFileDialog
from shiboken6 import delete as delete_qobject
from guild import i18n
from guild.ui.browser_profile import create_private_profile
from guild.ui.main_window import MainWindow
from tests.helpers import element_center, run_js, show_and_settle, wait_until

MediaType = QWebEngineContextMenuRequest.MediaType
RIGHT = Qt.MouseButton.RightButton
NO_MOD = Qt.KeyboardModifier.NoModifier

def encode(image: QImage, kind: str) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, kind)
    buffer.close()
    return bytes(data)

def picture() -> QImage:
    image = QImage(40, 30, QImage.Format.Format_RGB32)
    image.fill(QColor(220, 20, 20))
    return image

PNG = encode(picture(), "PNG")
JPEG = encode(picture(), "JPG")
INLINE = "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")

PAGE = f"""<!doctype html><title>Imagens</title>
<style>img,a,p,input{{display:block;margin:18px}}</style>
<img id="photo" src="/foto.png" width="40" height="30">
<img id="bare" src="/bare?id=7" width="40" height="30">
<img id="pic" src="/pic" width="40" height="30">
<img id="inline" src="{INLINE}" width="40" height="30">
<a id="link" href="/destino.html"><img id="linked" src="/foto.png?linked=1" width="40" height="30"></a>
<img id="blob" width="40" height="30">
<video id="clip" src="/foto.png" width="40" height="30"></video>
<canvas id="board" width="40" height="30"></canvas>
<p id="text">texto comum</p>
<input id="field" value="campo">
<script>fetch('/foto.png').then(r => r.blob()).then(b => {{ document.getElementById('blob').src = URL.createObjectURL(b); }});</script>
"""

class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        routes = {
            "/p.html": ("text/html; charset=utf-8", PAGE.encode()),
            "/destino.html": ("text/html; charset=utf-8", b"<!doctype html><title>Destino</title>destino"),
            "/foto.png": ("image/png", PNG),
            "/bare": ("image/png", PNG),
            "/pic": ("image/jpeg", JPEG),
        }
        kind, body = routes.get(path, ("text/plain", b"nao encontrado"))
        self.send_response(200 if path in routes else 404)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

@pytest.fixture(scope="module")
def server():
    running = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=running.serve_forever, daemon=True).start()
    yield running
    running.shutdown()
    running.server_close()

@pytest.fixture(scope="module")
def shared_profile(app, tmp_path_factory):
    profile = create_private_profile()
    profile.setDownloadPath(str(tmp_path_factory.mktemp("chromium-default")))
    yield profile
    QTest.qWait(200)
    delete_qobject(profile)

@pytest.fixture
def folder(tmp_path):
    return tmp_path / "Downloads"

@pytest.fixture
def make_window(app, server, shared_profile, folder):
    made = []
    own_profiles = []

    def make(profile=None, private=False):
        if profile is not None:
            own_profiles.append(profile)
        window = MainWindow(
            start_url=f"http://127.0.0.1:{server.server_address[1]}/p.html",
            profile=profile or shared_profile,
            private=private,
            download_folder=lambda: folder,
        )
        show_and_settle(window)
        assert wait_until(lambda: window.page.title() == "Imagens")
        assert wait_until(lambda: run_js(window.page, "document.getElementById('blob').naturalWidth") == 40)
        QTest.qWait(300)
        made.append(window)
        return window

    yield make
    for window in made:
        window.close()
        delete_qobject(window)
        QTest.qWait(100)
    for profile in own_profiles:
        delete_qobject(profile)

def menu_on(window, element_id: str):
    view = window.view
    view.last_menu = None
    point: QPoint = element_center(window.page, element_id)
    QTest.mouseClick(view.focusProxy() or view, RIGHT, NO_MOD, point)
    assert wait_until(lambda: view.last_menu is not None)
    return view.last_menu

def entries(menu) -> list[str]:
    return ["-" if action.isSeparator() else action.text() for action in menu.actions()]

def choose(window, element_id: str, text: str) -> None:
    menu = menu_on(window, element_id)
    action = next(a for a in menu.actions() if a.text() == text)
    assert action.isEnabled()
    action.trigger()
    menu.close()

def files(folder):
    return sorted(path.name for path in folder.iterdir()) if folder.exists() else []

def saved(window, folder, element_id: str, count: int = 1):
    choose(window, element_id, "Salvar imagem")
    assert wait_until(lambda: len(window.download_toast.rows) >= count, 10000)
    row = window.download_toast.rows[count - 1]
    assert wait_until(lambda: not row.item.active, 10000)
    return row

IMAGE_ITEMS = ["Salvar imagem", "Copiar imagem", "Copiar endereço da imagem", "Abrir imagem em nova página"]
LINK_ITEMS = ["Abrir link em nova página", "Abrir link em nova janela", "Copiar endereço do link"]
NAVIGATION = ["Voltar", "Avançar", "Recarregar", "-", "Ver código-fonte", "Inspecionar"]

def test_the_menu_of_an_image_starts_with_the_four_image_actions(make_window):
    window = make_window()
    menu = menu_on(window, "photo")
    assert entries(menu) == IMAGE_ITEMS + ["-"] + NAVIGATION
    menu.close()

def test_every_image_action_is_enabled(make_window):
    window = make_window()
    menu = menu_on(window, "photo")
    assert all(action.isEnabled() for action in menu.actions() if action.text() in IMAGE_ITEMS)
    menu.close()

def test_the_menu_of_plain_text_has_no_image_action(make_window):
    window = make_window()
    menu = menu_on(window, "text")
    assert entries(menu) == NAVIGATION
    menu.close()

@pytest.mark.parametrize("element_id", ["clip", "board"])
def test_other_media_do_not_get_the_image_actions(make_window, element_id):
    window = make_window()
    menu = menu_on(window, element_id)
    assert not set(entries(menu)) & set(IMAGE_ITEMS)
    menu.close()

class MediaRequest:
    def __init__(self, kind, url):
        self.kind = kind
        self.url = url

    def linkUrl(self):
        return QUrl()

    def mediaType(self):
        return self.kind

    def mediaUrl(self):
        return self.url

    def isContentEditable(self):
        return False

    def selectedText(self):
        return ""

@pytest.mark.parametrize(
    "kind, url, shown",
    [
        (MediaType.MediaTypeImage, QUrl("https://exemplo.org/foto.png"), True),
        (MediaType.MediaTypeImage, QUrl(), False),
        (MediaType.MediaTypeImage, QUrl("http://[::1"), False),
        (MediaType.MediaTypeVideo, QUrl("https://exemplo.org/filme.mp4"), False),
        (MediaType.MediaTypeAudio, QUrl("https://exemplo.org/som.mp3"), False),
        (MediaType.MediaTypeCanvas, QUrl("https://exemplo.org/"), False),
        (MediaType.MediaTypeNone, QUrl("https://exemplo.org/foto.png"), False),
    ],
)
def test_the_image_actions_need_an_image_with_a_valid_address(make_window, monkeypatch, kind, url, shown):
    window = make_window()
    monkeypatch.setattr(type(window.view), "lastContextMenuRequest", lambda self: MediaRequest(kind, url))
    menu = window.view.build_context_menu()
    assert (entries(menu)[:4] == IMAGE_ITEMS) is shown
    assert bool(set(entries(menu)) & set(IMAGE_ITEMS)) is shown

def test_the_menu_of_a_text_field_has_no_image_action(make_window):
    window = make_window()
    menu = menu_on(window, "field")
    assert not set(entries(menu)) & set(IMAGE_ITEMS)
    menu.close()

def test_an_image_inside_a_link_shows_the_link_actions_and_then_the_image_actions(make_window):
    window = make_window()
    menu = menu_on(window, "linked")
    assert entries(menu) == LINK_ITEMS + ["-"] + IMAGE_ITEMS + ["-"] + NAVIGATION
    menu.close()

@pytest.mark.parametrize("element_id", ["photo", "bare", "pic", "inline", "blob", "linked"])
def test_every_kind_of_image_gets_the_image_actions(make_window, element_id):
    window = make_window()
    menu = menu_on(window, element_id)
    assert set(IMAGE_ITEMS) <= set(entries(menu))
    menu.close()

def test_saving_an_image_does_not_ask_where_to_save_it(make_window, folder):
    window = make_window()
    choose(window, "photo", "Salvar imagem")
    assert wait_until(lambda: len(window.download_toast.rows) == 1, 10000)
    assert QApplication.activeModalWidget() is None
    assert not [w for w in QApplication.topLevelWidgets() if isinstance(w, QFileDialog) and w.isVisible()]
    assert wait_until(lambda: not window.download_toast.rows[0].item.active, 10000)
    assert files(folder) == ["foto.png"]

def test_the_saved_image_is_the_same_file_and_the_toast_reports_it(make_window, folder):
    window = make_window()
    row = saved(window, folder, "photo")
    assert (folder / "foto.png").read_bytes() == PNG
    assert row.name.full_text == "foto.png"
    assert row.status.full_text.startswith("Concluído")
    assert window.download_toast.isVisible()

def test_saving_the_same_image_twice_keeps_both_files(make_window, folder):
    window = make_window()
    saved(window, folder, "photo", 1)
    saved(window, folder, "photo", 2)
    assert files(folder) == ["foto (1).png", "foto.png"]
    assert (folder / "foto.png").read_bytes() == (folder / "foto (1).png").read_bytes() == PNG

def test_an_image_whose_address_has_no_extension_is_saved_with_the_extension_of_its_type(make_window, folder):
    window = make_window()
    saved(window, folder, "bare")
    assert files(folder) == ["bare.png"]
    assert (folder / "bare.png").read_bytes() == PNG

def test_a_jpeg_without_extension_is_saved_as_jpg(make_window, folder):
    window = make_window()
    saved(window, folder, "pic")
    assert files(folder) == ["pic.jpg"]
    assert (folder / "pic.jpg").read_bytes() == JPEG

def test_an_image_inside_a_link_saves_the_image_not_the_link(make_window, folder):
    window = make_window()
    saved(window, folder, "linked")
    assert files(folder) == ["foto.png"]
    assert (folder / "foto.png").read_bytes() == PNG
    assert window.page.url().path() == "/p.html"

@pytest.mark.parametrize("element_id", ["inline", "blob"])
def test_embedded_images_are_saved_as_images(make_window, folder, element_id):
    window = make_window()
    saved(window, folder, element_id)
    names = files(folder)
    assert len(names) == 1 and names[0].endswith(".png")
    image = QImage(str(folder / names[0]))
    assert (image.width(), image.height()) == (40, 30)
    assert image.pixelColor(5, 5) == QColor(220, 20, 20)

def test_saving_an_image_leaves_the_page_and_the_map_as_they_were(make_window, folder):
    window = make_window()
    saved(window, folder, "photo")
    assert len(window.manager.graph) == 1
    assert window.page.url().path() == "/p.html"

def test_copying_an_image_puts_the_picture_on_the_clipboard(make_window):
    window = make_window()
    clipboard = QGuiApplication.clipboard()
    clipboard.clear()
    choose(window, "photo", "Copiar imagem")
    assert wait_until(lambda: not clipboard.image().isNull())
    image = clipboard.image()
    assert (image.width(), image.height()) == (40, 30)
    assert image.pixelColor(5, 5) == QColor(220, 20, 20)

@pytest.mark.parametrize("element_id", ["inline", "blob", "linked"])
def test_copying_other_kinds_of_image_works_too(make_window, element_id):
    window = make_window()
    clipboard = QGuiApplication.clipboard()
    clipboard.clear()
    choose(window, element_id, "Copiar imagem")
    assert wait_until(lambda: not clipboard.image().isNull())
    assert (clipboard.image().width(), clipboard.image().height()) == (40, 30)

def test_copying_the_address_of_an_image_puts_its_address_on_the_clipboard(make_window, server):
    window = make_window()
    clipboard = QGuiApplication.clipboard()
    clipboard.clear()
    choose(window, "photo", "Copiar endereço da imagem")
    assert wait_until(lambda: clipboard.text() != "")
    assert clipboard.text() == f"http://127.0.0.1:{server.server_address[1]}/foto.png"

def test_the_address_copied_for_an_image_inside_a_link_is_the_image_one(make_window, server):
    window = make_window()
    clipboard = QGuiApplication.clipboard()
    clipboard.clear()
    choose(window, "linked", "Copiar endereço da imagem")
    assert wait_until(lambda: clipboard.text() != "")
    assert clipboard.text() == f"http://127.0.0.1:{server.server_address[1]}/foto.png?linked=1"

def test_the_address_of_an_embedded_image_is_copied_whole(make_window):
    window = make_window()
    clipboard = QGuiApplication.clipboard()
    clipboard.clear()
    choose(window, "inline", "Copiar endereço da imagem")
    assert wait_until(lambda: clipboard.text() != "")
    assert clipboard.text() == INLINE

def test_the_address_of_a_blob_image_is_copied(make_window, server):
    window = make_window()
    clipboard = QGuiApplication.clipboard()
    clipboard.clear()
    choose(window, "blob", "Copiar endereço da imagem")
    assert wait_until(lambda: clipboard.text() != "")
    assert clipboard.text().startswith(f"blob:http://127.0.0.1:{server.server_address[1]}/")

def loaded_image(window, node_id: int) -> bool:
    page = window.manager.page_of(node_id)
    return run_js(page, "document.images.length ? document.images[0].naturalWidth : 0") == 40

def test_opening_an_image_creates_a_child_page_without_leaving_the_current_one(make_window, server):
    window = make_window()
    origin = window.manager.current_id
    choose(window, "photo", "Abrir imagem em nova página")
    assert wait_until(lambda: len(window.manager.graph) == 2)
    child = next(node for node in window.manager.graph.nodes() if node.id != origin)
    assert child.parent_id == origin
    assert window.manager.current_id == origin
    assert window.page.url().path() == "/p.html"
    assert wait_until(lambda: window.manager.page_of(child.id).url().path() == "/foto.png")
    assert wait_until(lambda: loaded_image(window, child.id))
    assert child.url == f"http://127.0.0.1:{server.server_address[1]}/foto.png"

def test_the_image_page_is_marked_as_unseen_like_a_link_opened_in_the_background(make_window):
    window = make_window()
    choose(window, "photo", "Abrir imagem em nova página")
    assert wait_until(lambda: len(window.manager.graph) == 2)
    assert window.manager.graph.has_unseen

def test_opening_an_image_inside_a_link_opens_the_image_not_the_link(make_window):
    window = make_window()
    origin = window.manager.current_id
    choose(window, "linked", "Abrir imagem em nova página")
    assert wait_until(lambda: len(window.manager.graph) == 2)
    child = next(node for node in window.manager.graph.nodes() if node.id != origin)
    assert wait_until(lambda: window.manager.page_of(child.id).url().path() == "/foto.png")
    assert window.manager.page_of(child.id).url().query() == "linked=1"
    assert wait_until(lambda: loaded_image(window, child.id))

@pytest.mark.parametrize("element_id, scheme", [("inline", "data"), ("blob", "blob")])
def test_embedded_images_open_in_a_new_page_too(make_window, element_id, scheme):
    window = make_window()
    origin = window.manager.current_id
    choose(window, element_id, "Abrir imagem em nova página")
    assert wait_until(lambda: len(window.manager.graph) == 2)
    child = next(node for node in window.manager.graph.nodes() if node.id != origin)
    assert wait_until(lambda: window.manager.page_of(child.id).url().scheme() == scheme)
    assert wait_until(lambda: loaded_image(window, child.id))

def test_opening_the_same_image_twice_makes_two_pages(make_window):
    window = make_window()
    choose(window, "photo", "Abrir imagem em nova página")
    choose(window, "photo", "Abrir imagem em nova página")
    assert wait_until(lambda: len(window.manager.graph) == 3)

def test_a_request_from_a_page_that_no_longer_exists_opens_nothing(make_window):
    window = make_window()
    window.manager._on_open_image_requested(999, QUrl("http://127.0.0.1:1/foto.png"))
    assert len(window.manager.graph) == 1

def test_a_private_window_has_the_image_actions_and_saves_images(make_window, folder):
    window = make_window(profile=create_private_profile(), private=True)
    assert window.private
    menu = menu_on(window, "photo")
    assert set(IMAGE_ITEMS) <= set(entries(menu))
    menu.close()
    saved(window, folder, "photo")
    assert files(folder) == ["foto.png"]
    choose(window, "photo", "Abrir imagem em nova página")
    assert wait_until(lambda: len(window.manager.graph) == 2)

@pytest.mark.parametrize(
    "code, expected",
    [
        (i18n.EN, ["Save image", "Copy image", "Copy image address", "Open image in new page"]),
        (i18n.ES, ["Guardar imagen", "Copiar imagen", "Copiar dirección de la imagen", "Abrir imagen en una página nueva"]),
    ],
)
def test_the_image_actions_follow_the_language_of_the_interface(make_window, code, expected):
    window = make_window()
    i18n.set_language(code)
    menu = menu_on(window, "photo")
    assert entries(menu)[:4] == expected
    menu.close()
