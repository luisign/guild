import base64
import json
import re
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor
from PySide6.QtTest import QSignalSpy, QTest

from guild import i18n
from guild.core.session import SessionPage, SessionSnapshot
from guild.core.storage import Storage
from guild.ui import start_page, theme
from guild.ui.main_window import MainWindow
from tests.helpers import make_page, run_js, serve_directory, show_and_settle, wait_until

BOTH = pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
MARKER_JS = "document.documentElement.dataset.guildStart"
GRADIENT = re.compile(r"linear-gradient\(to bottom,(#[0-9A-Fa-f]{6}),(#[0-9A-Fa-f]{6})\)")

def luminance(color: str) -> float:
    c = QColor(color)
    return 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()

def gradient_of(dark: bool) -> tuple[str, str]:
    return GRADIENT.search(start_page.html_for(dark)).groups()

def apply_theme(app, name: str) -> None:
    theme.apply(name)
    app.setPalette(theme.application_palette())

@pytest.fixture
def storage():
    store = Storage(":memory:")
    yield store
    store.close()

@pytest.fixture
def server(tmp_path):
    (tmp_path / "result.html").write_text("<!doctype html><title>Resultado</title><h1>Resultado</h1>", encoding="utf-8")
    srv, port = serve_directory(tmp_path)
    yield tmp_path, port
    srv.shutdown()

@pytest.fixture
def window(app, storage, server):
    _, port = server
    win = MainWindow(storage=storage, search_template=f"http://127.0.0.1:{port}/result.html?q={{query}}")
    show_and_settle(win)
    assert wait_until(lambda: run_js(win.page, MARKER_JS) == "light")
    yield win
    win.close()

def marker(window) -> str | None:
    return run_js(window.page, MARKER_JS)

def type_and_submit(window, text: str) -> None:
    quoted = text.replace("\\", "\\\\").replace("'", "\\'")
    run_js(window.page, f"var i=document.querySelector('input');i.value='{quoted}';i.focus();0")
    QTest.keyClick(window.view.focusProxy() or window.view, Qt.Key.Key_Return)

def json_of(window, expression: str):
    return json.loads(run_js(window.page, f"JSON.stringify({expression})"))

def box_of(window, selector: str) -> dict:
    return json_of(
        window,
        f"(function(){{var r=document.querySelector('{selector}').getBoundingClientRect();"
        "return {x:r.x,y:r.y,w:r.width,h:r.height,vw:window.innerWidth,vh:window.innerHeight}})()",
    )

@BOTH
def test_the_page_has_the_theme_marker_and_nothing_scripted(dark):
    html = start_page.html_for(dark)
    assert f'data-guild-start="{start_page.theme_name(dark)}"' in html
    assert "<script" not in html.lower()
    assert "__" not in re.sub(r"data:image/png;base64,[A-Za-z0-9+/=]+", "", html)

@BOTH
def test_the_page_holds_only_the_logo_and_the_search_bar(dark):
    html = start_page.html_for(dark)
    body = html.split("<body>")[1].split("</body>")[0]
    tags = re.findall(r"<(\w+)", body)
    assert tags == ["img", "form", "input"]
    assert html.count("<img") == 1 and html.count("<input") == 1

@BOTH
def test_the_page_is_locked_down_to_the_logo_and_the_search_form(dark):
    html = start_page.html_for(dark)
    assert "default-src 'none'" in html
    assert "img-src data:" in html
    assert f"form-action {start_page.SEARCH_URL}" in html
    assert f'action="{start_page.SEARCH_URL}"' in html

@BOTH
def test_the_gradient_is_darker_on_top_and_lighter_at_the_bottom(dark):
    top, bottom = gradient_of(dark)
    assert luminance(top) < luminance(bottom)

def test_light_gradient_goes_from_very_light_gray_to_white():
    top, bottom = gradient_of(False)
    assert bottom.upper() == "#FFFFFF"
    color = QColor(top)
    assert color.red() == color.green() or abs(color.red() - color.green()) <= 2
    assert 225 <= luminance(top) <= 250

def test_dark_gradient_goes_from_black_to_dark_gray():
    top, bottom = gradient_of(True)
    assert top.upper() == "#000000"
    assert 25 <= luminance(bottom) <= 70

@BOTH
def test_each_page_embeds_the_logo_of_its_own_theme(dark):
    name = start_page.theme_name(dark)
    other = start_page.theme_name(not dark)
    own = base64.b64encode((start_page.ASSETS_DIR / f"start_logo_{name}.png").read_bytes()).decode()
    foreign = base64.b64encode((start_page.ASSETS_DIR / f"start_logo_{other}.png").read_bytes()).decode()
    html = start_page.html_for(dark)
    assert own in html
    assert foreign not in html

@BOTH
def test_the_search_bar_uses_the_colors_of_the_theme(dark):
    palette = theme.DARK if dark else theme.LIGHT
    html = start_page.html_for(dark).upper()
    for key in ("surface", "border", "text", "text_secondary", "accent"):
        assert palette[key].upper() in html

@BOTH
def test_the_search_bar_text_is_readable_against_its_background(dark):
    palette = theme.DARK if dark else theme.LIGHT
    assert theme.contrast_ratio(palette["text"], palette["surface"]) >= 7
    assert theme.contrast_ratio(palette["text_secondary"], palette["surface"]) >= 4.5

@pytest.mark.parametrize("code", i18n.LANGUAGES)
@BOTH
def test_the_page_speaks_the_language_of_the_interface(dark, code):
    i18n.set_language(code)
    html = start_page.html_for(dark)
    assert f'lang="{code}"' in html
    assert f'placeholder="{i18n.tr("address.placeholder")}"' in html

def test_the_placeholder_is_escaped():
    i18n.CATALOGS[i18n.EN]["address.placeholder"] = 'a "b" <c> & d'
    try:
        i18n.set_language(i18n.EN)
        html = start_page.html_for(False)
    finally:
        i18n.CATALOGS[i18n.EN]["address.placeholder"] = "Search or enter an address"
    assert 'placeholder="a &quot;b&quot; &lt;c&gt; &amp; d"' in html

@pytest.mark.parametrize(
    "url, expected",
    [
        (f"https://{start_page.SEARCH_HOST}/?q=gatos", "gatos"),
        (f"https://{start_page.SEARCH_HOST}/?q=gatos+de+botas", "gatos de botas"),
        (f"https://{start_page.SEARCH_HOST}/?q=c%2B%2B+%26+rust", "c++ & rust"),
        (f"https://{start_page.SEARCH_HOST}/?q=a%C3%A7%C3%A3o", "ação"),
        (f"https://{start_page.SEARCH_HOST}/?q=", ""),
        (f"https://{start_page.SEARCH_HOST}/", ""),
        (f"https://{start_page.SEARCH_HOST}/?x=1&q=dois&q=tres", "dois"),
    ],
)
def test_the_search_text_is_read_from_the_form_url(url, expected):
    assert start_page.search_text(QUrl(url)) == expected

@pytest.mark.parametrize(
    "url, expected",
    [
        (f"https://{start_page.SEARCH_HOST}/?q=a", True),
        (f"https://{start_page.SEARCH_HOST}/", True),
        (f"http://{start_page.SEARCH_HOST}/?q=a", False),
        ("https://example.com/?q=a", False),
        (f"https://x.{start_page.SEARCH_HOST}/?q=a", False),
        ("about:blank", False),
    ],
)
def test_only_the_reserved_address_counts_as_a_search(url, expected):
    assert start_page.is_search_url(QUrl(url)) is expected

def test_a_new_window_starts_on_the_light_page_and_keeps_the_blank_address(window):
    assert marker(window) == "light"
    assert window.view.url().toString() == "about:blank"
    assert window.address.text() == ""
    assert window.manager.graph.active.title == ""
    assert window.manager.graph.active.url == "about:blank"

def test_the_logo_is_really_decoded_by_the_page(window):
    complete, width, height = json_of(
        window, "(function(){var i=document.querySelector('img');return [i.complete,i.naturalWidth,i.naturalHeight]})()"
    )
    assert complete is True and width == 512 and height > 0

@BOTH
def test_the_logo_and_the_bar_are_centered_with_the_bar_below(app, window, dark):
    apply_theme(app, "dark" if dark else "light")
    assert wait_until(lambda: marker(window) == start_page.theme_name(dark))
    logo, bar = box_of(window, "img"), box_of(window, "input")
    assert abs((logo["x"] + logo["w"] / 2) - logo["vw"] / 2) <= 1
    assert abs((bar["x"] + bar["w"] / 2) - bar["vw"] / 2) <= 1
    assert bar["y"] >= logo["y"] + logo["h"]
    assert logo["y"] >= 0 and bar["y"] + bar["h"] <= bar["vh"]

def test_the_gradient_is_painted_darker_on_top_in_the_light_theme(window):
    assert wait_until(lambda: marker(window) == "light")
    QTest.qWait(300)
    image = window.view.grab().toImage()
    top = QColor(image.pixel(8, 4))
    bottom = QColor(image.pixel(8, image.height() - 5))
    assert top.red() < bottom.red()
    assert bottom.red() >= 250
    assert 225 <= top.red() <= 245

def test_the_gradient_is_painted_darker_on_top_in_the_dark_theme(app, window):
    apply_theme(app, "dark")
    assert wait_until(lambda: marker(window) == "dark")
    QTest.qWait(300)
    image = window.view.grab().toImage()
    top = QColor(image.pixel(8, 4))
    bottom = QColor(image.pixel(8, image.height() - 5))
    assert top.red() < bottom.red()
    assert top.red() <= 6
    assert 30 <= bottom.red() <= 50

def test_a_page_opened_while_the_theme_is_dark_is_born_dark(app, window):
    apply_theme(app, "dark")
    window.new_page()
    assert wait_until(lambda: marker(window) == "dark")

def test_a_child_page_from_the_map_also_shows_the_start_page(window):
    parent = window.manager.current_id
    window._on_map_child_page(parent)
    assert wait_until(lambda: marker(window) == "light")
    assert window.manager.graph.active.parent_id == parent

def test_the_page_left_blank_after_closing_the_last_page_is_the_start_page(window, server):
    tmp_path, _ = server
    window.navigate(make_page(tmp_path, "a.html", "Pagina A"))
    assert wait_until(lambda: window.page.title() == "Pagina A")
    window.close_current_page()
    assert wait_until(lambda: marker(window) == "light")
    assert window.view.url().toString() == "about:blank"

def test_a_blank_page_restored_from_the_session_shows_the_start_page(app, storage, server):
    tmp_path, _ = server
    snapshot = SessionSnapshot(
        (
            SessionPage(1, None, make_page(tmp_path, "a.html", "Pagina A"), "Pagina A", 0.0, 0.0, 1),
            SessionPage(2, 1, "about:blank", "", 260.0, 0.0, 2),
        ),
        1,
    )
    win = MainWindow(session=snapshot, storage=storage)
    try:
        show_and_settle(win)
        assert wait_until(lambda: win.page.title() == "Pagina A")
        win.manager.activate(2)
        assert wait_until(lambda: marker(win) == "light")
        assert win.view.url().toString() == "about:blank"
    finally:
        win.close()

def test_typing_in_the_page_bar_and_pressing_enter_searches_with_the_chosen_engine(window, server):
    _, port = server
    type_and_submit(window, "gatos de botas")
    assert wait_until(lambda: window.page.title() == "Resultado")
    url = window.view.url()
    assert url.host() == "127.0.0.1" and url.port() == port
    assert url.query() == "q=gatos+de+botas"

def test_the_search_text_keeps_plus_signs_and_accents(window):
    type_and_submit(window, "c++ ação")
    assert wait_until(lambda: window.page.title() == "Resultado")
    assert window.view.url().query(QUrl.ComponentFormattingOption.FullyEncoded) == "q=c%2B%2B+a%C3%A7%C3%A3o"

def test_an_address_typed_in_the_page_bar_is_opened_not_searched(window, server):
    tmp_path, port = server
    (tmp_path / "pagina.html").write_text("<!doctype html><title>Destino</title>", encoding="utf-8")
    type_and_submit(window, f"127.0.0.1:{port}/pagina.html")
    assert wait_until(lambda: window.page.title() == "Destino")
    assert window.view.url().path() == "/pagina.html"

def test_an_empty_search_does_nothing(window):
    spy = QSignalSpy(window.manager.search_requested)
    type_and_submit(window, "")
    assert wait_until(lambda: spy.count() == 1)
    QTest.qWait(300)
    assert window.view.url().toString() == "about:blank"
    assert marker(window) == "light"

def test_searching_from_the_page_loads_in_that_page_only(window, server):
    first = window.manager.current_id
    window.new_page()
    second = window.manager.current_id
    window.manager.activate(first)
    assert wait_until(lambda: marker(window) == "light")
    type_and_submit(window, "primeira")
    assert wait_until(lambda: window.manager.graph.get(first).title == "Resultado")
    assert window.manager.graph.get(second).url == "about:blank"

def test_the_search_request_carries_the_node_and_the_text(window):
    spy = QSignalSpy(window.manager.search_requested)
    type_and_submit(window, "abc")
    assert wait_until(lambda: spy.count() == 1)
    assert spy.at(0) == [window.manager.current_id, "abc"]

def test_back_from_the_search_result_returns_to_the_start_page(window):
    type_and_submit(window, "gatos")
    assert wait_until(lambda: window.page.title() == "Resultado")
    window.view.back()
    assert wait_until(lambda: window.view.url().toString() == "about:blank")
    assert wait_until(lambda: marker(window) == "light")
    assert wait_until(lambda: window.manager.graph.active.title == "")
    assert window.address.text() == ""

def test_forward_returns_to_the_result_after_going_back(window):
    type_and_submit(window, "gatos")
    assert wait_until(lambda: window.page.title() == "Resultado")
    window.view.back()
    assert wait_until(lambda: window.view.url().toString() == "about:blank")
    window.view.forward()
    assert wait_until(lambda: window.page.title() == "Resultado")

def test_the_start_page_is_never_recorded_but_the_search_result_is(window, storage):
    QTest.qWait(300)
    assert storage.visits() == []
    type_and_submit(window, "gatos")
    assert wait_until(lambda: [v.title for v in storage.visits()] == ["Resultado"])
    window.view.back()
    assert wait_until(lambda: window.view.url().toString() == "about:blank")
    QTest.qWait(400)
    assert [v.title for v in storage.visits()] == ["Resultado"]

def test_the_start_page_cannot_be_bookmarked(window):
    assert window._saveable_url() is None

def test_typing_about_blank_in_the_address_bar_shows_the_start_page(window, server):
    tmp_path, _ = server
    window.navigate(make_page(tmp_path, "a.html", "Pagina A"))
    assert wait_until(lambda: window.page.title() == "Pagina A")
    window.navigate("about:blank")
    assert wait_until(lambda: marker(window) == "light")
    assert window.address.text() == ""

def test_reloading_the_start_page_keeps_it(window):
    window.view.reload()
    QTest.qWait(500)
    assert wait_until(lambda: marker(window) == "light")
    assert window.view.url().toString() == "about:blank"

def test_switching_theme_repaints_the_start_page_without_a_new_history_entry(app, window):
    count = window.page.history().count()
    apply_theme(app, "dark")
    assert wait_until(lambda: marker(window) == "dark")
    assert window.page.history().count() == count
    apply_theme(app, "light")
    assert wait_until(lambda: marker(window) == "light")
    assert window.page.history().count() == count

def test_the_repainted_page_shows_the_new_gradient_and_logo(app, window):
    apply_theme(app, "dark")
    assert wait_until(lambda: marker(window) == "dark")
    QTest.qWait(300)
    assert window.view.grab().toImage().pixelColor(8, 4).red() <= 6
    same_logo = run_js(window.page, "document.querySelector('img').src")
    dark_logo = "data:image/png;base64," + base64.b64encode((start_page.ASSETS_DIR / "start_logo_dark.png").read_bytes()).decode()
    assert same_logo == dark_logo

def test_going_back_to_a_start_page_saved_with_the_old_theme_repaints_it(app, window):
    type_and_submit(window, "gatos")
    assert wait_until(lambda: window.page.title() == "Resultado")
    apply_theme(app, "dark")
    window.view.back()
    assert wait_until(lambda: window.view.url().toString() == "about:blank")
    assert wait_until(lambda: marker(window) == "dark")

def test_a_scripted_blank_page_is_left_alone(app, window):
    window.view.load(QUrl("about:blank"))
    QTest.qWait(400)
    run_js(window.page, "document.body.innerHTML='<p id=\"x\">meu</p>';0")
    apply_theme(app, "dark")
    QTest.qWait(500)
    assert run_js(window.page, "document.getElementById('x') && document.getElementById('x').textContent") == "meu"
    assert not marker(window)

def test_a_site_cannot_trigger_a_search_through_its_own_form(window, server):
    tmp_path, _ = server
    form = f'<form id="f" action="{start_page.SEARCH_URL}" method="get"><input name="q" value="roubo"><button id="b">ir</button></form>'
    window.navigate(make_page(tmp_path, "form.html", "Formulario", form))
    assert wait_until(lambda: window.page.title() == "Formulario")
    spy = QSignalSpy(window.manager.search_requested)
    run_js(window.page, "document.getElementById('b').click();0")
    QTest.qWait(600)
    assert spy.count() == 0
    assert window.page.title() == "Formulario"
    assert window.view.url().path().endswith("form.html")

def test_the_reserved_search_address_is_never_accepted_as_a_navigation_target(window):
    kinds = window.page.NavigationType
    target = QUrl(f"{start_page.SEARCH_URL}?q=a")
    for kind in (kinds.NavigationTypeTyped, kinds.NavigationTypeLinkClicked, kinds.NavigationTypeFormSubmitted):
        assert window.page.acceptNavigationRequest(target, kind, True) is False
    assert window.page.acceptNavigationRequest(QUrl("https://example.com/"), kinds.NavigationTypeLinkClicked, True) is True

def test_a_link_to_the_reserved_address_on_a_scripted_blank_page_is_not_a_search(window):
    window.view.load(QUrl("about:blank"))
    QTest.qWait(400)
    spy = QSignalSpy(window.manager.search_requested)
    link = f'<a id="l" href="{start_page.SEARCH_URL}?q=x">x</a>'
    run_js(window.page, f"document.body.innerHTML='{link}';document.getElementById('l').click();0")
    QTest.qWait(600)
    assert spy.count() == 0

@BOTH
def test_the_start_page_is_drawn_in_the_current_theme_from_the_first_paint(app, window, monkeypatch, dark):
    apply_theme(app, "dark" if dark else "light")
    captured = []
    monkeypatch.setattr(window.page, "setHtml", lambda html, base: captured.append((html, base.toString())))
    window.page.show_start_page()
    assert captured == [(start_page.html_for(dark), "about:blank")]

def test_a_page_that_already_matches_the_theme_is_not_redrawn(window):
    run_js(window.page, "document.querySelector('input').value='abc';0")
    theme.notifier.changed.emit()
    QTest.qWait(500)
    assert run_js(window.page, "document.querySelector('input').value") == "abc"
