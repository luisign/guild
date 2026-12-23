import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")
pytest.importorskip("PySide6.QtPdf")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtPdf import QPdfDocument
from PySide6.QtTest import QTest
from shiboken6 import delete as delete_qobject
from guild import i18n
from guild.core.downloads import DownloadState
from guild.core.printing import PrintOptions
from guild.core.settings import Settings
from guild.core.storage import Storage
from guild.i18n import tr
from guild.ui.browser_profile import create_private_profile
from guild.ui.main_window import MainWindow
from guild.ui.print_dialog import MAX_WIDTH
from guild.utils.constants import BLANK_URL
from tests.helpers import make_page, run_js, show_and_settle, wait_until

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier

SECTIONS = "".join(f"<div style='height:300px;background:#cde;margin-bottom:8px'>Secao {i}</div>" for i in range(1, 13))

@pytest.fixture
def site(tmp_path):
    return make_page(tmp_path, "a.html", "A", SECTIONS)

@pytest.fixture
def second_site(tmp_path):
    return make_page(tmp_path, "b.html", "B", "<p>segunda</p>")

@pytest.fixture
def folder(tmp_path):
    return tmp_path / "Baixados"

@pytest.fixture
def storage():
    db = Storage()
    yield db
    db.close()

@pytest.fixture
def settings(app):
    store = Settings()
    yield store
    store.deleteLater()

@pytest.fixture
def make_window(app, settings, storage, folder):
    made = []

    def make(url, private=False, where=None):
        profile = create_private_profile()
        window = MainWindow(
            start_url=url,
            profile=profile,
            storage=storage,
            private=private,
            settings=settings,
            download_folder=lambda: where or folder,
        )
        made.append((window, profile))
        show_and_settle(window)
        wait_until(lambda: window.page.title() == "A")
        return window

    yield make
    for window, profile in made:
        window.close()
        delete_qobject(window)
        QTest.qWait(150)
        delete_qobject(profile)
    QTest.qWait(100)

def menu_texts(window):
    return [action.text() for action in window.menu_button.menu().actions() if action.text()]

def refresh_menu(window):
    window.menu_button.menu().aboutToShow.emit()

def files(folder):
    return sorted(path.name for path in folder.iterdir()) if folder.exists() else []

def page_has_focus(window):
    proxy = window.view.focusProxy()
    return window.view.hasFocus() or (proxy is not None and proxy.hasFocus())

def read_pdf(path):
    document = QPdfDocument()
    document.load(str(path))
    assert document.error() == QPdfDocument.Error.None_
    return document

def test_ctrl_p_opens_the_dialog_over_the_page(make_window, site):
    window = make_window(site)
    assert not window.print_dialog.isVisible()
    QTest.keyClick(window.view, Qt.Key.Key_P, CTRL)
    assert wait_until(lambda: window.print_dialog.isVisible())
    assert window.panel_scrim.isVisible()
    assert window.print_dialog.page_label.full_text == "A"

def test_other_combinations_do_not_open_it(make_window, site):
    window = make_window(site)
    QTest.keyClick(window.view, Qt.Key.Key_P)
    QTest.keyClick(window.view, Qt.Key.Key_P, SHIFT)
    QTest.keyClick(window.view, Qt.Key.Key_P, CTRL | SHIFT)
    QTest.qWait(300)
    assert not window.print_dialog.isVisible()

def test_the_menu_entry_comes_right_after_find_and_shows_the_shortcut(make_window, site):
    window = make_window(site)
    texts = menu_texts(window)
    assert texts[texts.index("Imprimir\tCtrl+P") - 1].startswith("Localizar")
    assert window.print_action.text() == "Imprimir\tCtrl+P"

def test_the_menu_entry_opens_the_dialog(make_window, site):
    window = make_window(site)
    refresh_menu(window)
    assert window.print_action.isEnabled()
    window.print_action.trigger()
    assert wait_until(lambda: window.print_dialog.isVisible())

def test_the_menu_entry_is_off_on_a_blank_page_and_in_the_map(make_window, site):
    window = make_window(site)
    window.new_page()
    assert wait_until(lambda: window.view.url().toString() == BLANK_URL)
    assert not window.can_print
    refresh_menu(window)
    assert not window.print_action.isEnabled()
    window.open_print_dialog()
    assert not window.print_dialog.isVisible()

def test_the_menu_entry_is_off_in_the_map_and_back_on_after(make_window, site):
    window = make_window(site)
    window.open_map()
    refresh_menu(window)
    assert not window.print_action.isEnabled()
    window.close_map()
    refresh_menu(window)
    assert window.print_action.isEnabled()

def test_the_shortcut_does_nothing_in_the_map(make_window, site):
    window = make_window(site)
    window.open_map()
    window.open_print_dialog()
    assert not window.print_dialog.isVisible()
    assert not window.panel_scrim.isVisible()

def test_opening_the_map_closes_the_dialog(make_window, site):
    window = make_window(site)
    window.open_print_dialog()
    assert window.print_dialog.isVisible()
    window.open_map()
    assert not window.print_dialog.isVisible()
    assert not window.panel_scrim.isVisible()

def test_changing_the_active_page_closes_the_dialog(make_window, site, second_site):
    window = make_window(site)
    window.open_print_dialog()
    window.manager.open_page(second_site)
    assert wait_until(lambda: window.page.title() == "B")
    assert not window.print_dialog.isVisible()
    assert not window.panel_scrim.isVisible()

def test_a_private_window_prints_too(make_window, site, folder):
    window = make_window(site, private=True)
    refresh_menu(window)
    assert window.print_action.isEnabled()
    window.open_print_dialog()
    assert window.print_dialog.isVisible()
    window.print_dialog.confirm_button.click()
    assert wait_until(lambda: files(folder) == ["A.pdf"], 30000)

def test_cancel_closes_the_dialog_and_gives_the_focus_back(make_window, site):
    window = make_window(site)
    window.open_print_dialog()
    window.print_dialog.cancel_button.click()
    assert not window.print_dialog.isVisible()
    assert not window.panel_scrim.isVisible()
    assert wait_until(lambda: page_has_focus(window))

def test_escape_closes_it(make_window, site):
    window = make_window(site)
    window.open_print_dialog()
    QTest.keyClick(window.print_dialog, Qt.Key.Key_Escape)
    assert not window.print_dialog.isVisible()
    assert not window.panel_scrim.isVisible()

def test_clicking_outside_closes_it(make_window, site):
    window = make_window(site)
    window.open_print_dialog()
    QTest.mouseClick(window.panel_scrim, Qt.MouseButton.LeftButton, pos=QPoint(5, window.panel_scrim.height() - 5))
    assert not window.print_dialog.isVisible()
    assert not window.panel_scrim.isVisible()

def test_clicking_inside_does_not_close_it(make_window, site):
    window = make_window(site)
    window.open_print_dialog()
    QTest.mouseClick(window.print_dialog.title, Qt.MouseButton.LeftButton)
    assert window.print_dialog.isVisible()

def test_the_confirm_button_has_the_focus_when_it_opens(make_window, site):
    window = make_window(site)
    window.open_print_dialog()
    assert wait_until(lambda: window.print_dialog.confirm_button.hasFocus())

def test_asking_twice_keeps_the_choices(make_window, site):
    window = make_window(site)
    window.open_print_dialog()
    window.print_dialog.paper_row.buttons["a3"].click()
    window.open_print_dialog()
    assert window.print_dialog.paper_row.current == "a3"

def test_the_settings_and_the_print_dialog_never_show_together(make_window, site):
    window = make_window(site)
    window.open_print_dialog()
    window.open_settings_dialog()
    assert window.settings_dialog.isVisible() and not window.print_dialog.isVisible()
    window.open_print_dialog()
    assert window.print_dialog.isVisible() and not window.settings_dialog.isVisible()
    assert window.visible_dialog is window.print_dialog

def test_the_clear_dialog_and_the_print_dialog_never_show_together(make_window, site):
    window = make_window(site)
    window.open_print_dialog()
    window.open_clear_data_dialog()
    assert window.clear_dialog.isVisible() and not window.print_dialog.isVisible()
    window.open_print_dialog()
    assert window.print_dialog.isVisible() and not window.clear_dialog.isVisible()

def test_opening_a_side_panel_closes_the_dialog(make_window, site):
    window = make_window(site)
    window.open_print_dialog()
    window.open_history()
    assert not window.print_dialog.isVisible()

def test_the_whole_dialog_fits_in_a_tall_window_without_scrolling(make_window, site):
    window = make_window(site)
    window.resize(1000, 1000)
    QTest.qWait(200)
    window.open_print_dialog()
    assert window.print_dialog.scroll.verticalScrollBar().maximum() == 0

def test_the_dialog_sits_inside_the_window_above_the_scrim(make_window, site):
    window = make_window(site)
    window.resize(1000, 700)
    QTest.qWait(200)
    window.open_print_dialog()
    dialog = window.print_dialog
    area = window.content.geometry()
    children = window._body.children()
    assert dialog.parent() is window._body
    assert children.index(dialog) > children.index(window.panel_scrim) > children.index(window.content)
    assert dialog.width() == MAX_WIDTH
    assert abs(dialog.geometry().center().x() - area.center().x()) <= 1
    assert window._body.rect().contains(dialog.geometry())
    assert window.panel_scrim.geometry() == window._body.rect()

@pytest.mark.parametrize("size", [(1200, 800), (700, 600), (520, 420), (505, 300)])
def test_the_dialog_stays_inside_the_window_at_any_size(make_window, site, size):
    window = make_window(site)
    window.open_print_dialog()
    window.resize(*size)
    QTest.qWait(300)
    dialog = window.print_dialog
    assert window.panel_scrim.geometry() == window._body.rect()
    assert dialog.confirm_button.isVisible()
    if dialog.scroll.height() > 48:
        assert window._body.rect().contains(dialog.geometry())

def test_saving_a_pdf_writes_it_to_the_downloads_folder_and_shows_the_job(make_window, site, folder):
    window = make_window(site)
    window.open_print_dialog()
    window.print_dialog.confirm_button.click()
    assert not window.print_dialog.isVisible()
    assert not window.panel_scrim.isVisible()
    assert len(window.download_toast.rows) == 1
    job = window.download_toast.rows[0].item
    assert wait_until(lambda: not job.active, 30000)
    assert job.state is DownloadState.DONE
    assert files(folder) == ["A.pdf"]
    assert job.path == folder / "A.pdf"
    assert read_pdf(folder / "A.pdf").pageCount() > 1
    assert wait_until(lambda: page_has_focus(window))

def test_a_second_pdf_never_overwrites_the_first(make_window, site, folder):
    window = make_window(site)
    for _ in range(2):
        window.open_print_dialog()
        window.print_dialog.confirm_button.click()
        job = window.download_toast.rows[-1].item
        assert wait_until(lambda: not job.active, 30000)
    assert files(folder) == ["A (1).pdf", "A.pdf"]

def test_the_chosen_pages_and_paper_reach_the_pdf(make_window, site, folder):
    window = make_window(site)
    window.open_print_dialog()
    dialog = window.print_dialog
    dialog.pages_field.setText("1")
    dialog.paper_row.buttons["a5"].click()
    dialog.orientation_row.buttons["landscape"].click()
    dialog.confirm_button.click()
    job = window.download_toast.rows[0].item
    assert wait_until(lambda: not job.active, 30000)
    assert job.state is DownloadState.DONE
    document = read_pdf(folder / "A.pdf")
    assert document.pageCount() == 1
    size = document.pagePointSize(0)
    assert size.width() > size.height()
    assert abs(size.width() - 595) < 3 and abs(size.height() - 420) < 3

def test_a_range_outside_the_document_is_reported_in_the_toast(make_window, site, folder):
    window = make_window(site)
    window.open_print_dialog()
    window.print_dialog.pages_field.setText("500-600")
    window.print_dialog.confirm_button.click()
    job = window.download_toast.rows[0].item
    assert wait_until(lambda: not job.active, 30000)
    assert job.state is DownloadState.FAILED
    assert job.failure.startswith("intervalo de páginas fora do documento")
    assert files(folder) == []

def test_a_folder_that_cannot_be_used_is_reported(make_window, site, tmp_path):
    blocked = tmp_path / "arquivo"
    blocked.write_text("x", encoding="utf-8")
    window = make_window(site, where=blocked / "dentro")
    window.open_print_dialog()
    window.print_dialog.confirm_button.click()
    job = window.download_toast.rows[0].item
    assert wait_until(lambda: not job.active, 10000)
    assert job.state is DownloadState.FAILED
    assert job.failure == tr("download.folder_unavailable", folder="dentro")

def test_the_page_cannot_be_printed_again_while_a_job_runs(make_window, site, folder):
    window = make_window(site)
    job = window.printing.start(window.view, PrintOptions())
    assert job.active
    assert not window.can_print
    refresh_menu(window)
    assert not window.print_action.isEnabled()
    window.open_print_dialog()
    assert not window.print_dialog.isVisible()
    assert wait_until(lambda: not job.active, 30000)
    assert window.can_print
    window.open_print_dialog()
    assert window.print_dialog.isVisible()

def test_the_page_can_ask_to_print_itself(make_window, site):
    window = make_window(site)
    run_js(window.page, "setTimeout(() => window.print(), 0); 0")
    assert wait_until(lambda: window.print_dialog.isVisible(), 10000)
    assert window.panel_scrim.isVisible()

def test_a_page_in_the_background_cannot_open_the_dialog(make_window, site, second_site):
    window = make_window(site)
    first = window.manager.current_id
    window.manager.open_page(second_site)
    assert wait_until(lambda: window.page.title() == "B")
    window.manager.print_requested.emit(first)
    QTest.qWait(300)
    assert not window.print_dialog.isVisible()
    window.manager.print_requested.emit(window.manager.current_id)
    assert wait_until(lambda: window.print_dialog.isVisible())

def test_closing_the_window_ends_the_running_job(make_window, site):
    window = make_window(site)
    job = window.printing.start(window.view, PrintOptions())
    window.close()
    assert not job.active
    assert job.state is DownloadState.FAILED
    assert job.failure == tr("print.fail.closed")

def test_the_dialog_and_the_menu_follow_the_language(make_window, site):
    i18n.set_language(i18n.EN)
    window = make_window(site)
    assert "Print\tCtrl+P" in menu_texts(window)
    window.open_print_dialog()
    assert window.print_dialog.title.text() == "Print"
    assert window.print_dialog.confirm_button.text() == "Save PDF"
