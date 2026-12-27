import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from guild.core import map_layout
from guild.ui.main_window import MainWindow
from tests.helpers import element_center, make_page, run_js, show_and_settle, wait_until

LEFT = Qt.MouseButton.LeftButton
MIDDLE = Qt.MouseButton.MiddleButton
RIGHT = Qt.MouseButton.RightButton
NO_MOD = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier

BODY = """
<style>a,button{display:block;font-size:28px;margin:26px 20px}</style>
<a id="plain" href="NEXT">plain</a>
<a id="blank" href="NEXT" target="_blank">blank</a>
<a id="same" href="NEXT" target="_self">same</a>
<button id="open" onclick="window.open('NEXT')">open</button>
<a id="winself" href="#" onclick="window.open('NEXT', '_self'); return false">winself</a>
<p id="text">texto qualquer</p>
"""

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    win.activateWindow()
    yield win
    win.close()

def links_page(tmp_path, name: str, title: str, next_name: str) -> str:
    return make_page(tmp_path, name, title, BODY.replace("NEXT", next_name))

def go(window, url: str, title: str) -> None:
    window.navigate(url)
    assert wait_until(lambda: window.page.title() == title)
    QTest.qWait(300)

def mouse(window, point: QPoint, button=LEFT, modifiers=NO_MOD) -> None:
    target = window.view.focusProxy() or window.view
    QTest.mouseClick(target, button, modifiers, point)

def aim(window, element_id: str) -> QPoint:
    return element_center(window.page, element_id)

def graph(window):
    return window.manager.graph

def others(window, *known):
    return [n for n in graph(window).nodes() if n.id not in known]

def open_origin(window, tmp_path) -> int:
    make_page(tmp_path, "b.html", "Pagina B")
    go(window, links_page(tmp_path, "links.html", "Links", "b.html"), "Links")
    return window.manager.current_id

def back_to(window, node_id: int, title: str) -> None:
    window.manager.activate(node_id)
    assert wait_until(lambda: window.page.title() == title)
    QTest.qWait(200)

def open_context_menu(window, element_id: str):
    window.view.last_menu = None
    mouse(window, aim(window, element_id), RIGHT)
    assert wait_until(lambda: window.view.last_menu is not None)
    menu = window.view.last_menu
    assert wait_until(menu.isVisible)
    return menu

def action_named(menu, text: str):
    for action in menu.actions():
        if action.text() == text:
            return action
    raise AssertionError(f"sem a entrada {text!r}: {[a.text() for a in menu.actions()]}")

def test_middle_click_opens_a_background_child_and_lights_the_map_dot(window, tmp_path):
    origin = open_origin(window, tmp_path)
    assert not window.map_button.unseen
    mouse(window, aim(window, "plain"), MIDDLE)
    assert wait_until(lambda: len(graph(window)) == 2)
    assert window.manager.current_id == origin
    assert window.page.title() == "Links"
    child = others(window, origin)[0]
    assert child.parent_id == origin and child.unseen
    assert window.map_button.unseen

def test_ctrl_click_also_lights_the_map_dot(window, tmp_path):
    open_origin(window, tmp_path)
    mouse(window, aim(window, "plain"), LEFT, CTRL)
    assert wait_until(lambda: len(graph(window)) == 2)
    assert window.map_button.unseen

def test_visiting_the_background_page_turns_the_dot_off(window, tmp_path):
    origin = open_origin(window, tmp_path)
    mouse(window, aim(window, "plain"), MIDDLE)
    assert wait_until(lambda: len(graph(window)) == 2)
    assert window.map_button.unseen
    window.manager.activate(others(window, origin)[0].id)
    assert not window.map_button.unseen

def test_opening_the_map_turns_the_dot_off_but_marks_the_new_card(window, tmp_path):
    origin = open_origin(window, tmp_path)
    mouse(window, aim(window, "plain"), MIDDLE)
    assert wait_until(lambda: len(graph(window)) == 2)
    child = others(window, origin)[0]
    window.open_map()
    assert not window.map_button.unseen
    assert window.map_view.item_for(child.id).fresh
    assert not window.map_view.item_for(origin).fresh
    window.close_map()
    window.open_map()
    assert not window.map_view.item_for(child.id).fresh

def test_context_menu_on_a_link_has_the_new_page_entry(window, tmp_path):
    open_origin(window, tmp_path)
    menu = open_context_menu(window, "plain")
    texts = [a.text() for a in menu.actions() if a.text()]
    assert texts[:3] == ["Abrir link em nova página", "Abrir link em nova janela", "Copiar endereço do link"]
    assert "Voltar" in texts and "Avançar" in texts and "Recarregar" in texts
    menu.close()

def test_context_menu_opens_the_link_in_the_background(window, tmp_path):
    origin = open_origin(window, tmp_path)
    menu = open_context_menu(window, "plain")
    action_named(menu, "Abrir link em nova página").trigger()
    menu.close()
    assert wait_until(lambda: len(graph(window)) == 2)
    assert window.manager.current_id == origin
    child = others(window, origin)[0]
    assert child.parent_id == origin and child.unseen
    assert wait_until(lambda: graph(window).get(child.id).url.endswith("b.html"))
    assert window.map_button.unseen

def test_context_menu_away_from_links_has_no_link_entries(window, tmp_path):
    open_origin(window, tmp_path)
    menu = open_context_menu(window, "text")
    texts = [a.text() for a in menu.actions() if a.text()]
    assert texts == ["Voltar", "Avançar", "Recarregar", "Ver código-fonte", "Inspecionar"]
    menu.close()

def test_context_menu_copies_the_link_address(window, tmp_path):
    open_origin(window, tmp_path)
    QGuiApplication.clipboard().setText("")
    menu = open_context_menu(window, "plain")
    action_named(menu, "Copiar endereço do link").trigger()
    menu.close()
    assert wait_until(lambda: QGuiApplication.clipboard().text().endswith("b.html"))

def test_context_menu_back_and_forward_follow_the_history(window, tmp_path):
    origin = open_origin(window, tmp_path)
    mouse(window, aim(window, "plain"))
    assert wait_until(lambda: window.page.title() == "Pagina B")
    QTest.qWait(300)
    run_js(window.page, "document.body.insertAdjacentHTML('beforeend','<p id=\"text\">fim</p>');1")
    menu = open_context_menu(window, "text")
    assert action_named(menu, "Voltar").isEnabled()
    assert not action_named(menu, "Avançar").isEnabled()
    action_named(menu, "Voltar").trigger()
    menu.close()
    assert wait_until(lambda: window.page.title() == "Links")
    QTest.qWait(300)
    menu = open_context_menu(window, "text")
    assert action_named(menu, "Avançar").isEnabled()
    action_named(menu, "Avançar").trigger()
    menu.close()
    assert wait_until(lambda: window.page.title() == "Pagina B")
    assert len(graph(window)) == 1 and window.manager.current_id == origin

def test_every_trigger_creates_a_child_of_the_origin(window, tmp_path):
    origin = open_origin(window, tmp_path)
    known = [origin]

    def new_child():
        assert wait_until(lambda: len(graph(window)) == len(known) + 1)
        child = others(window, *known)[0]
        known.append(child.id)
        return child

    mouse(window, aim(window, "blank"))
    blank = new_child()
    assert window.manager.current_id == blank.id
    back_to(window, origin, "Links")

    mouse(window, aim(window, "open"))
    popup = new_child()
    assert window.manager.current_id == popup.id
    back_to(window, origin, "Links")

    mouse(window, aim(window, "plain"), LEFT, CTRL)
    ctrl = new_child()
    mouse(window, aim(window, "plain"), MIDDLE)
    middle = new_child()
    menu = open_context_menu(window, "plain")
    action_named(menu, "Abrir link em nova página").trigger()
    menu.close()
    contextual = new_child()
    assert window.manager.current_id == origin

    children = [blank, popup, ctrl, middle, contextual]
    assert all(c.parent_id == origin for c in children)
    assert [c.unseen for c in children] == [False, False, True, True, True]
    root = graph(window).get(origin)
    assert all(c.x == root.x + map_layout.H for c in children)
    assert len({c.y for c in children}) == 5
    for i, first in enumerate(children):
        for second in children[i + 1 :]:
            apart = abs(first.y - second.y) >= map_layout.CARD_H
            assert apart, (first.id, second.id)

def test_branches_from_different_pages_form_the_right_tree(window, tmp_path):
    make_page(tmp_path, "c.html", "Pagina C")
    links_page(tmp_path, "b.html", "Pagina B", "c.html")
    a_url = links_page(tmp_path, "a.html", "Origem A", "b.html")
    go(window, a_url, "Origem A")
    a = window.manager.current_id

    mouse(window, aim(window, "blank"))
    assert wait_until(lambda: len(graph(window)) == 2)
    b = others(window, a)[0].id
    assert wait_until(lambda: window.manager.current_id == b and window.page.title() == "Pagina B")
    QTest.qWait(300)

    mouse(window, aim(window, "plain"), LEFT, CTRL)
    assert wait_until(lambda: len(graph(window)) == 3)
    c = others(window, a, b)[0].id
    assert window.manager.current_id == b

    back_to(window, a, "Origem A")
    mouse(window, aim(window, "plain"), MIDDLE)
    assert wait_until(lambda: len(graph(window)) == 4)
    d = others(window, a, b, c)[0].id

    nodes = {i: graph(window).get(i) for i in (a, b, c, d)}
    assert nodes[a].parent_id is None
    assert (nodes[b].parent_id, nodes[c].parent_id, nodes[d].parent_id) == (a, b, a)
    assert nodes[b].x == nodes[a].x + map_layout.H
    assert nodes[c].x == nodes[b].x + map_layout.H
    assert nodes[d].x == nodes[a].x + map_layout.H and nodes[d].y != nodes[b].y
    assert (nodes[b].unseen, nodes[c].unseen, nodes[d].unseen) == (False, True, True)

    window.open_map()
    view = window.map_view
    assert set(view.node_items()) == {a, b, c, d}
    assert view.edge_count() == 3
    assert view.item_for(c).fresh and view.item_for(d).fresh
    assert not view.item_for(b).fresh

@pytest.mark.parametrize("element", ["plain", "same", "winself"])
def test_links_in_the_current_page_do_not_create_nodes(window, tmp_path, element):
    origin = open_origin(window, tmp_path)
    mouse(window, aim(window, element))
    assert wait_until(lambda: window.page.title() == "Pagina B")
    QTest.qWait(300)
    assert len(graph(window)) == 1
    assert window.manager.current_id == origin
    assert graph(window).get(origin).url.endswith("b.html")
    assert not window.map_button.unseen

def test_navigation_by_script_and_history_does_not_create_nodes(window, tmp_path):
    origin = open_origin(window, tmp_path)
    mouse(window, aim(window, "text"))
    run_js(window.page, "location.href = 'b.html'; 1")
    assert wait_until(lambda: window.page.title() == "Pagina B")
    window.view.back()
    assert wait_until(lambda: window.page.title() == "Links")
    window.view.forward()
    assert wait_until(lambda: window.page.title() == "Pagina B")
    QTest.qWait(300)
    assert len(graph(window)) == 1 and window.manager.current_id == origin
