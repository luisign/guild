from html import escape
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QUrl
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineContextMenuRequest, QWebEngineDownloadRequest
from PySide6.QtWidgets import QLabel, QPushButton
from shiboken6 import delete as delete_qobject
from guild import i18n
from guild.core.data_cleaner import ALL_KINDS
from guild.core.downloads import DownloadItem, DownloadState, describe_failure
from guild.core.permissions import origin_label, phrase_for
from guild.core.settings import Settings
from guild.core.storage import Storage
from guild.i18n import CATALOGS, EN, ES, LANGUAGES, PT_BR, tr
from guild.ui import error_pages
from guild.ui.browser_profile import create_private_profile
from guild.ui.clear_data_dialog import ClearDataDialog
from guild.ui.download_toast import status_text
from guild.ui.main_window import MainWindow, security_badge
from guild.ui.map_button import MapButton
from guild.ui.settings_dialog import SettingsDialog, language_labels, startup_labels, theme_labels
from guild.utils.security import ERROR, INSECURE, SECURE
from tests.helpers import show_and_settle
from tests.test_downloads import FakeRequest

MediaType = QWebEngineContextMenuRequest.MediaType

MENU = {
    PT_BR: [
        "Histórico\tCtrl+H",
        "Favoritos\tCtrl+Shift+O",
        "Localizar na página\tCtrl+F",
        "Imprimir\tCtrl+P",
        "Ferramentas de desenvolvedor\tF12",
        "Ver código-fonte\tCtrl+U",
        "Zoom",
        "Tela cheia\tF11",
        "Nova janela\tCtrl+N",
        "Nova janela privada\tCtrl+Shift+N",
        "Limpar dados de navegação\tCtrl+Shift+Delete",
        "Configurações\tCtrl+,",
    ],
    EN: [
        "History\tCtrl+H",
        "Bookmarks\tCtrl+Shift+O",
        "Find in page\tCtrl+F",
        "Print\tCtrl+P",
        "Developer tools\tF12",
        "View page source\tCtrl+U",
        "Zoom",
        "Full screen\tF11",
        "New window\tCtrl+N",
        "New private window\tCtrl+Shift+N",
        "Clear browsing data\tCtrl+Shift+Delete",
        "Settings\tCtrl+,",
    ],
    ES: [
        "Historial\tCtrl+H",
        "Favoritos\tCtrl+Shift+O",
        "Buscar en la página\tCtrl+F",
        "Imprimir\tCtrl+P",
        "Herramientas para desarrolladores\tF12",
        "Ver código fuente de la página\tCtrl+U",
        "Zoom",
        "Pantalla completa\tF11",
        "Nueva ventana\tCtrl+N",
        "Nueva ventana privada\tCtrl+Shift+N",
        "Borrar datos de navegación\tCtrl+Shift+Delete",
        "Configuración\tCtrl+,",
    ],
}
TOOLBAR = {
    PT_BR: ("Voltar (Alt+←)", "Avançar (Alt+→)", "Atualizar (F5)", "Pesquisar ou digitar um endereço", "Menu"),
    EN: ("Back (Alt+←)", "Forward (Alt+→)", "Reload (F5)", "Search or enter an address", "Menu"),
    ES: ("Atrás (Alt+←)", "Adelante (Alt+→)", "Actualizar (F5)", "Buscar o escribir una dirección", "Menú"),
}
STAR = {
    PT_BR: "Adicionar aos favoritos (Ctrl+D)",
    EN: "Add to bookmarks (Ctrl+D)",
    ES: "Añadir a favoritos (Ctrl+D)",
}
PRIVATE = {
    PT_BR: ("Janela privada", "Janelas privadas não registram histórico.", "Janelas privadas não têm favoritos."),
    EN: ("Private window", "Private windows don't record history.", "Private windows don't have bookmarks."),
    ES: ("Ventana privada", "Las ventanas privadas no registran el historial.", "Las ventanas privadas no tienen favoritos."),
}
PANELS = {
    PT_BR: ("Histórico", "Pesquisar no histórico", "Nenhuma página visitada ainda.", "Favoritos", "Pesquisar nos favoritos"),
    EN: ("History", "Search history", "No pages visited yet.", "Bookmarks", "Search bookmarks"),
    ES: ("Historial", "Buscar en el historial", "Aún no has visitado ninguna página.", "Favoritos", "Buscar en favoritos"),
}
SETTINGS_HEADINGS = {
    PT_BR: ["Aparência", "Idioma", "Escala da interface", "Ao iniciar", "Pesquisa", "Downloads", "Privacidade"],
    EN: ["Appearance", "Language", "Interface scale", "On startup", "Search", "Downloads", "Privacy"],
    ES: ["Apariencia", "Idioma", "Escala de la interfaz", "Al iniciar", "Búsqueda", "Descargas", "Privacidad"],
}
THEMES = {
    PT_BR: ["Sistema", "Claro", "Escuro"],
    EN: ["System", "Light", "Dark"],
    ES: ["Sistema", "Claro", "Oscuro"],
}
STARTUPS = {
    PT_BR: ["Última sessão", "Página em branco"],
    EN: ["Last session", "Blank page"],
    ES: ["Última sesión", "Página en blanco"],
}
NOTES = {
    PT_BR: "Vale na próxima vez que o Guild abrir.",
    EN: "Takes effect the next time Guild opens.",
    ES: "Se aplica la próxima vez que se abra Guild.",
}

EVERY_LANGUAGE = pytest.mark.parametrize("code", LANGUAGES)

@pytest.fixture
def storage():
    store = Storage(":memory:")
    yield store
    store.close()

@pytest.fixture
def build(app, storage):
    made = []

    def make(code, private=False):
        i18n.set_language(code)
        profile = create_private_profile() if private else None
        window = MainWindow(profile=profile, private=private, storage=storage)
        made.append((window, profile))
        show_and_settle(window)
        return window

    yield make
    for window, profile in made:
        window.close()
        delete_qobject(window)
        QTest.qWait(100)
        if profile is not None:
            delete_qobject(profile)

def menu_texts(window):
    return [action.text() for action in window.menu_button.menu().actions() if not action.isSeparator()]

@EVERY_LANGUAGE
def test_the_toolbar_follows_the_language(build, code):
    window = build(code)
    back, forward, reload, placeholder, menu = TOOLBAR[code]
    assert window.back_button.toolTip() == back
    assert window.forward_button.toolTip() == forward
    assert window.reload_button.toolTip() == reload
    assert window.address.placeholderText() == placeholder
    assert window.menu_button.toolTip() == menu
    assert window.star_button.toolTip() == STAR[code]
    assert window.map_button.accessibleName() == tr("toolbar.map")

@EVERY_LANGUAGE
def test_the_main_menu_follows_the_language(build, code):
    window = build(code)
    assert menu_texts(window) == MENU[code]

@EVERY_LANGUAGE
def test_the_clear_data_entry_is_disabled_only_in_private_windows_in_every_language(build, code):
    normal = build(code)
    private = build(code, private=True)
    for window, expected in ((normal, True), (private, False)):
        enabled = {action.text().split("\t")[0]: action.isEnabled() for action in window.menu_button.menu().actions() if not action.isSeparator()}
        assert enabled[tr("menu.clear_data")] is expected
        assert all(value for name, value in enabled.items() if name != tr("menu.clear_data"))

@EVERY_LANGUAGE
def test_the_stop_and_reload_tooltips_follow_the_language(build, code):
    window = build(code)
    window._set_reload_mode("stop", tr("toolbar.stop"))
    assert window.reload_button.toolTip() == CATALOGS[code]["toolbar.stop"]
    window._set_reload_mode("reload", tr("toolbar.reload"))
    assert window.reload_button.toolTip() == TOOLBAR[code][2]

@EVERY_LANGUAGE
def test_private_windows_explain_themselves_in_the_language(build, code):
    window = build(code, private=True)
    badge, history, bookmarks = PRIVATE[code]
    assert window.private_badge.toolTip() == badge
    assert window.private_badge.accessibleName() == badge
    assert window.star_button.toolTip() == CATALOGS[code]["window.private_star"]
    window.open_history()
    assert window.history_panel.empty_label.text() == history
    window.open_bookmarks()
    assert window.bookmarks_panel.empty_label.text() == bookmarks

@EVERY_LANGUAGE
def test_the_panels_follow_the_language(build, code):
    window = build(code)
    history_heading, history_search, history_empty, bookmarks_heading, bookmarks_search = PANELS[code]
    window.open_history()
    panel = window.history_panel
    assert panel.heading_label.text() == history_heading
    assert panel.search.placeholderText() == history_search
    assert panel.empty_label.text() == history_empty
    assert panel.clear_button.text() == CATALOGS[code]["history.clear"]
    window.open_bookmarks()
    panel = window.bookmarks_panel
    assert panel.heading_label.text() == bookmarks_heading
    assert panel.search.placeholderText() == bookmarks_search

@EVERY_LANGUAGE
def test_the_saved_passwords_panel_follows_the_language(build, code):
    window = build(code)
    window.open_logins()
    panel = window.logins_panel
    assert panel.heading_label.text() == CATALOGS[code]["logins.heading"]
    assert panel.search.placeholderText() == CATALOGS[code]["logins.search"]
    assert panel.empty_label.text() == CATALOGS[code]["logins.empty"]
    assert panel.clear_button.text() == CATALOGS[code]["logins.remove_all"]
    assert panel.clear_button.toolTip() == CATALOGS[code]["logins.remove_all_tip"]

@EVERY_LANGUAGE
def test_the_unavailable_storage_message_follows_the_language(build, code):
    i18n.set_language(code)
    from guild.ui.bookmarks_panel import BookmarksPanel

    from guild.core.storage import NullStorage

    panel = BookmarksPanel(NullStorage())
    assert panel.unavailable_message == CATALOGS[code]["panel.unavailable"]
    custom = BookmarksPanel(NullStorage(), unavailable_message="outro texto")
    assert custom.unavailable_message == "outro texto"
    panel.deleteLater()
    custom.deleteLater()

@EVERY_LANGUAGE
def test_the_find_bar_follows_the_language(build, code):
    window = build(code)
    window.open_find_bar()
    bar = window.find_bar
    assert bar.field.placeholderText() == CATALOGS[code]["find.placeholder"]
    bar.field.setText("zzz")
    bar.set_result(0, 0)
    assert bar.counter.text() == CATALOGS[code]["find.none"]
    bar.set_result(2, 5)
    assert bar.counter.text() == "2/5"
    tips = {button.toolTip() for button in bar.findChildren(type(window.back_button))}
    assert {CATALOGS[code]["find.previous"], CATALOGS[code]["find.next"], CATALOGS[code]["find.close"]} <= tips

@EVERY_LANGUAGE
def test_the_window_buttons_follow_the_language(build, code):
    window = build(code)
    chrome = window.chrome.controls
    assert chrome.minimize_button.toolTip() == CATALOGS[code]["window.minimize"]
    assert chrome.maximize_button.toolTip() == CATALOGS[code]["window.maximize"]
    assert chrome.close_button.toolTip() == CATALOGS[code]["window.close"]
    window.showMaximized()
    QTest.qWait(300)
    chrome.sync()
    expected = "window.restore" if window.isMaximized() else "window.maximize"
    assert chrome.maximize_button.toolTip() == CATALOGS[code][expected]
    assert chrome.maximize_button.accessibleName() == CATALOGS[code][expected]

@EVERY_LANGUAGE
def test_the_map_button_tooltip_follows_the_language(app, code):
    i18n.set_language(code)
    button = MapButton()
    base = CATALOGS[code]["map_button.tip"]
    assert button.toolTip() == base
    button.set_unseen(True)
    assert button.toolTip() == base + "\n" + CATALOGS[code]["map_button.unseen"]
    button.set_unseen(False)
    assert button.toolTip() == base
    button.deleteLater()

@EVERY_LANGUAGE
def test_a_page_without_title_is_named_in_the_language(app, code):
    from guild.core.navigation_graph import NavigationGraph

    i18n.set_language(code)
    node = NavigationGraph().create(url="about:blank")
    assert node.display_title == CATALOGS[code]["page.default_title"]

@EVERY_LANGUAGE
def test_the_security_badge_follows_the_language(code):
    i18n.set_language(code)
    assert security_badge(SECURE) == ("", CATALOGS[code]["security.secure.tip"])
    assert security_badge(INSECURE) == (CATALOGS[code]["security.insecure.text"], CATALOGS[code]["security.insecure.tip"])
    assert security_badge(ERROR) == (CATALOGS[code]["security.error.text"], CATALOGS[code]["security.error.tip"])

@EVERY_LANGUAGE
def test_the_page_context_menu_follows_the_language(build, code, monkeypatch):
    window = build(code)

    class Request:
        def linkUrl(self):
            return QUrl("https://exemplo.org/")

        def mediaType(self):
            return MediaType.MediaTypeNone

        def mediaUrl(self):
            return QUrl()

        def isContentEditable(self):
            return False

        def selectedText(self):
            return "texto"

    monkeypatch.setattr(type(window.view), "lastContextMenuRequest", lambda self: Request())
    menu = window.view.build_context_menu()
    keys = ["open_link_page", "open_link_window", "copy_link", "copy", "back", "forward", "reload", "view_source", "inspect"]
    assert [action.text() for action in menu.actions() if not action.isSeparator()] == [CATALOGS[code][f"web.{key}"] for key in keys]

@EVERY_LANGUAGE
def test_the_image_context_menu_follows_the_language(build, code, monkeypatch):
    window = build(code)

    class Request:
        def linkUrl(self):
            return QUrl()

        def mediaType(self):
            return MediaType.MediaTypeImage

        def mediaUrl(self):
            return QUrl("https://exemplo.org/foto.png")

        def isContentEditable(self):
            return False

        def selectedText(self):
            return ""

    monkeypatch.setattr(type(window.view), "lastContextMenuRequest", lambda self: Request())
    menu = window.view.build_context_menu()
    keys = ["save_image", "copy_image", "copy_image_address", "open_image_page", "back", "forward", "reload", "view_source", "inspect"]
    assert [action.text() for action in menu.actions() if not action.isSeparator()] == [CATALOGS[code][f"web.{key}"] for key in keys]

@pytest.fixture
def settings_dialog(app):
    made = []

    def make(code, settings=None):
        i18n.set_language(code)
        dialog = SettingsDialog(settings or Settings())
        made.append(dialog)
        return dialog

    yield make
    for dialog in made:
        dialog.deleteLater()

@EVERY_LANGUAGE
def test_the_settings_dialog_follows_the_language(settings_dialog, code):
    dialog = settings_dialog(code)
    headings = [label.text() for label in dialog.findChildren(QLabel) if label.objectName() == "SettingsHeading"]
    assert headings == SETTINGS_HEADINGS[code]
    assert dialog.title.text() == CATALOGS[code]["settings.title"]
    assert [button.text() for button in dialog.theme_row.buttons.values()] == THEMES[code]
    assert [button.text() for button in dialog.startup_row.buttons.values()] == STARTUPS[code]
    assert dialog.language_note.text() == NOTES[code]
    assert dialog.scale_note.text() == NOTES[code]
    assert dialog.scale_row.toolTip() == CATALOGS[code]["settings.scale.tip"]
    assert [button.text() for button in dialog.scale_row.buttons.values()] == ["100%", "125%", "150%"]
    assert dialog.startup_note.text() == NOTES[code]
    assert dialog.close_button.text() == CATALOGS[code]["settings.close"]
    assert dialog.clear_button.text() == CATALOGS[code]["settings.privacy.clear"]
    assert dialog.logins_button.text() == CATALOGS[code]["settings.privacy.logins"]
    assert dialog.folder_button.text() == CATALOGS[code]["settings.downloads.change"]

@EVERY_LANGUAGE
def test_the_language_names_are_always_written_in_their_own_language(settings_dialog, code):
    dialog = settings_dialog(code)
    assert [button.text() for button in dialog.language_row.buttons.values()] == ["Português (Brasil)", "English", "Español"]
    assert list(dialog.language_row.buttons) == list(LANGUAGES)
    assert language_labels() == {"pt-BR": "Português (Brasil)", "en": "English", "es": "Español"}

def test_the_label_helpers_return_the_current_language(app):
    i18n.set_language(EN)
    assert list(theme_labels().values()) == THEMES[EN]
    assert list(startup_labels().values()) == STARTUPS[EN]

@pytest.mark.parametrize("stored", LANGUAGES)
def test_the_dialog_shows_the_saved_language(settings_dialog, stored):
    settings = Settings()
    settings.set_language(stored)
    dialog = settings_dialog(PT_BR, settings)
    assert dialog.language_row.current == stored
    assert [key for key, button in dialog.language_row.buttons.items() if button.isChecked()] == [stored]

def test_a_fresh_dialog_marks_portuguese(settings_dialog):
    assert settings_dialog(PT_BR).language_row.current == PT_BR

@pytest.mark.parametrize("target", LANGUAGES)
def test_choosing_a_language_saves_it_without_switching_the_running_one(settings_dialog, target):
    settings = Settings()
    settings.set_language(EN if target != EN else ES)
    dialog = settings_dialog(PT_BR, settings)
    dialog.language_row.buttons[target].click()
    assert settings.language == target
    assert i18n.current() == PT_BR
    assert dialog.language_row.current == target
    assert dialog.close_button.text() == "Fechar"

def test_the_language_choice_survives_a_dialog_refresh(settings_dialog):
    settings = Settings()
    dialog = settings_dialog(PT_BR, settings)
    dialog.language_row.buttons[ES].click()
    dialog.refresh()
    assert dialog.language_row.current == ES

def test_the_language_row_sits_between_appearance_and_startup(settings_dialog):
    dialog = settings_dialog(PT_BR)
    layout = dialog.body.layout()
    order = [layout.itemAt(i).widget() for i in range(layout.count()) if layout.itemAt(i).widget() is not None]
    assert order.index(dialog.theme_row) < order.index(dialog.language_row) < order.index(dialog.language_note) < order.index(dialog.startup_row)

@EVERY_LANGUAGE
def test_the_clear_data_dialog_follows_the_language(app, code):
    i18n.set_language(code)
    dialog = ClearDataDialog()
    assert dialog.title.text() == CATALOGS[code]["clear.title"]
    assert dialog.body.text() == CATALOGS[code]["clear.body"]
    assert dialog.note.text() == CATALOGS[code]["clear.note"]
    assert dialog.cancel_button.text() == CATALOGS[code]["clear.cancel"]
    assert dialog.confirm_button.text() == CATALOGS[code]["clear.confirm"]
    dialog.deleteLater()

@EVERY_LANGUAGE
def test_the_clear_data_result_names_what_failed_in_the_language(app, code):
    i18n.set_language(code)
    dialog = ClearDataDialog()
    dialog.show_result(["history", "permissions"])
    names = ", ".join(CATALOGS[code][f"clear.item.{name}"] for name in ("history", "permissions"))
    assert dialog.title.text() == CATALOGS[code]["clear.failed_title"]
    assert dialog.body.text() == CATALOGS[code]["clear.failed_body"].format(items=names)
    assert dialog.cancel_button.text() == CATALOGS[code]["clear.close"]
    dialog.show_result([])
    everything = ", ".join(CATALOGS[code][f"clear.item.{name}"] for name in ALL_KINDS)
    assert dialog.title.text() == CATALOGS[code]["clear.done_title"]
    assert dialog.body.text() == CATALOGS[code]["clear.done_body"].format(
        items=everything, period=CATALOGS[code]["clear.period.all"]
    )
    dialog.deleteLater()

@EVERY_LANGUAGE
def test_the_clear_data_choices_follow_the_language(app, code):
    i18n.set_language(code)
    dialog = ClearDataDialog()
    for kind, button in dialog.kind_buttons.items():
        assert button.toolTip() == CATALOGS[code][f"clear.kind.{kind}"]
    for period, button in dialog.period_buttons.items():
        assert button.toolTip() == CATALOGS[code][f"clear.period.{period}"]
    assert dialog.period_note.text() == CATALOGS[code]["clear.period_note"]
    assert dialog.signout_note.text() == CATALOGS[code]["clear.signout"]
    dialog.show_confirmation()
    dialog.period_buttons["hour"].click()
    dialog.kind_buttons["searches"].click()
    dialog.show_result([])
    assert dialog.body.text() == CATALOGS[code]["clear.done_body"].format(
        items=CATALOGS[code]["clear.item.history"], period=CATALOGS[code]["clear.period.hour"]
    )
    dialog.deleteLater()

def test_the_failed_items_are_translated_into_english(app):
    i18n.set_language(EN)
    dialog = ClearDataDialog()
    dialog.show_result(["history", "cookies", "cache", "permissions"])
    assert dialog.body.text() == "Failed: history, cookies, cache, permissions. The rest was deleted."
    dialog.deleteLater()

def test_the_failed_items_are_translated_into_spanish(app):
    i18n.set_language(ES)
    dialog = ClearDataDialog()
    dialog.show_result(["history", "cache"])
    assert dialog.body.text() == "Falló: historial, caché. El resto se borró."
    dialog.deleteLater()

@pytest.fixture
def item(app, tmp_path):
    made = []

    def make(name="arquivo.bin"):
        download = DownloadItem(name, tmp_path / "Baixados", FakeRequest(name))
        made.append(download)
        return download

    yield make

STATUS = {
    PT_BR: ("Iniciando…", "500 kB de 1,0 MB · 50%", "Concluído · 1,0 MB · em Baixados", "Cancelado", "Falhou: falha de rede"),
    EN: ("Starting…", "500 kB of 1.0 MB · 50%", "Done · 1.0 MB · in Baixados", "Cancelled", "Failed: network failure"),
    ES: ("Iniciando…", "500 kB de 1,0 MB · 50%", "Completada · 1,0 MB · en Baixados", "Cancelada", "Falló: fallo de red"),
}

@EVERY_LANGUAGE
def test_the_download_status_follows_the_language(item, code):
    i18n.set_language(code)
    starting, progress, done, cancelled, failed = STATUS[code]
    download = item()
    assert status_text(download) == starting
    download.received, download.total = 500_000, 1_000_000
    assert status_text(download) == progress
    download.state = DownloadState.DONE
    assert status_text(download) == done
    download.state = DownloadState.CANCELLED
    assert status_text(download) == cancelled
    download.state = DownloadState.FAILED
    download.failure = describe_failure(QWebEngineDownloadRequest.DownloadInterruptReason.NetworkFailed)
    assert status_text(download) == failed

@EVERY_LANGUAGE
def test_every_download_failure_reason_has_a_text_in_the_language(code):
    from guild.core.downloads import DEFAULT_FAILURE_KEY, FAILURE_KEYS

    i18n.set_language(code)
    assert set(FAILURE_KEYS.values()) | {DEFAULT_FAILURE_KEY} <= set(CATALOGS[code])
    for reason, key in FAILURE_KEYS.items():
        assert describe_failure(reason) == CATALOGS[code][key]
    assert describe_failure(None) == CATALOGS[code]["download.fail.default"]

@pytest.mark.parametrize(
    ("code", "expected"),
    [(PT_BR, "não foi possível salvar em inside"), (EN, "could not save to inside"), (ES, "no se pudo guardar en inside")],
)
def test_a_download_into_an_unavailable_folder_says_so_in_the_language(app, tmp_path, code, expected):
    from guild.core.downloads import DownloadController
    from tests.test_downloads import FakeManager, FakeProfile, ask, record

    i18n.set_language(code)
    blocker = tmp_path / "blocker"
    blocker.write_text("file", encoding="utf-8")
    profile, manager = FakeProfile(), FakeManager()
    controller = DownloadController(profile, manager, lambda: blocker / "inside")
    added = record(controller.item_added)
    ask(profile, FakeRequest("a.bin", manager.own(object())))
    assert added[0][0].failure == expected
    controller.deleteLater()
    profile.deleteLater()

PERMISSION = {
    PT_BR: "<b>exemplo.org</b> quer usar sua câmera",
    EN: "<b>exemplo.org</b> wants to use your camera",
    ES: "<b>exemplo.org</b> quiere usar tu cámara",
}

@EVERY_LANGUAGE
def test_the_permission_popover_follows_the_language(build, code):
    from PySide6.QtWebEngineCore import QWebEnginePermission

    window = build(code)
    popover = window.permission_popover
    phrase = phrase_for(QWebEnginePermission.PermissionType.MediaVideoCapture)
    popover.show_request("exemplo.org", phrase, 0)
    assert popover.message.text() == PERMISSION[code]
    assert popover.allow_button.text() == CATALOGS[code]["permission.allow"]
    assert popover.block_button.text() == CATALOGS[code]["permission.block"]
    assert popover.close_button.toolTip() == CATALOGS[code]["permission.close_tip"]
    popover.show_request("exemplo.org", phrase, 1)
    assert popover.more.text() == CATALOGS[code]["permission.more_one"]
    popover.show_request("exemplo.org", phrase, 4)
    assert popover.more.text() == CATALOGS[code]["permission.more_many"].format(count=4)

@EVERY_LANGUAGE
def test_every_permission_phrase_and_the_local_origin_follow_the_language(app, code):
    from guild.core.permissions import _PHRASE_KEYS

    i18n.set_language(code)
    for permission_type, key in _PHRASE_KEYS.items():
        assert phrase_for(permission_type) == CATALOGS[code][key]
    assert origin_label(QUrl("file:///a/b.html")) == CATALOGS[code]["permission.local_origin"]
    assert origin_label(QUrl("https://exemplo.org/x")) == "exemplo.org"

ERRORS = {
    PT_BR: ("O site recusou a conexão", "Conexão não segura", "Pressione F5 para tentar novamente.", "Código: net::ERR_CONNECTION_REFUSED"),
    EN: ("The site refused the connection", "Connection not secure", "Press F5 to try again.", "Code: net::ERR_CONNECTION_REFUSED"),
    ES: ("El sitio rechazó la conexión", "Conexión no segura", "Pulsa F5 para volver a intentarlo.", "Código: net::ERR_CONNECTION_REFUSED"),
}

@EVERY_LANGUAGE
def test_the_error_pages_follow_the_language(app, code):
    i18n.set_language(code)
    title, cert_title, retry, code_line = ERRORS[code]
    network = error_pages.render_network_error("https://exemplo.org/", "net::ERR_CONNECTION_REFUSED")
    assert f'<html lang="{code}">' in network
    assert title in network and retry in network and code_line in network
    certificate = error_pages.render_certificate_error("https://exemplo.org/", "net::ERR_CERT_DATE_INVALID")
    assert f'<html lang="{code}">' in certificate
    assert cert_title in certificate
    assert code_line.replace("ERR_CONNECTION_REFUSED", "ERR_CERT_DATE_INVALID") in certificate
    assert escape(CATALOGS[code]["error.cert.date_invalid"]) in certificate
    assert escape(CATALOGS[code]["error.cert.hint"]) in certificate

@EVERY_LANGUAGE
def test_every_known_network_and_certificate_code_has_a_message_in_the_language(app, code):
    i18n.set_language(code)
    for name in error_pages._NETWORK_KEYS:
        title, text = error_pages.network_error_message(f"net::{name}")
        assert title == CATALOGS[code][f"{error_pages._NETWORK_KEYS[name]}.title"]
        assert text == CATALOGS[code][f"{error_pages._NETWORK_KEYS[name]}.text"]
    for name, key in error_pages._CERTIFICATE_KEYS.items():
        assert error_pages.certificate_error_message(f"net::{name}") == CATALOGS[code][key]
    assert error_pages.network_error_message("net::ERR_ESTRANHO")[0] == CATALOGS[code]["error.generic.title"]
    assert error_pages.certificate_error_message("net::ERR_ESTRANHO") == CATALOGS[code]["error.cert.generic"]

def test_html_special_characters_in_the_permission_origin_are_still_escaped(build):
    window = build(EN)
    window.permission_popover.show_request("<i>x</i>&", "use your camera", 0)
    assert "<i>" not in window.permission_popover.message.text().replace("<b>", "").replace("</b>", "")
    assert "&lt;i&gt;" in window.permission_popover.message.text()

def test_every_button_of_the_settings_dialog_is_translated_in_english(settings_dialog):
    dialog = settings_dialog(EN)
    texts = [button.text() for button in dialog.findChildren(QPushButton)]
    assert "Fechar" not in texts and "Close" in texts
    assert "Change…" in texts

MAP_MENUS = {
    PT_BR: (["Abrir", "Fechar"], ["Nova página"]),
    EN: (["Open", "Close"], ["New page"]),
    ES: (["Abrir", "Cerrar"], ["Nueva página"]),
}

@EVERY_LANGUAGE
def test_the_map_menus_follow_the_language(app, code):
    from PySide6.QtCore import QPointF

    from guild.core.page_manager import PageManager
    from guild.ui.map_view import MapView

    i18n.set_language(code)
    manager = PageManager()
    view = MapView(manager)
    root = manager.open_page("about:blank", load=False)
    node, background = MAP_MENUS[code]
    assert [action.text() for action in view.build_node_menu(root).actions()] == node
    assert [action.text() for action in view.build_background_menu(QPointF(1, 2)).actions()] == background
    view.close()
    manager.stack.close()
