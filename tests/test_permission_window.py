import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEnginePermission, QWebEngineProfile
from shiboken6 import delete as delete_qobject

from guild.core.permissions import LOCAL_ORIGIN_LABEL
from guild.ui.browser_profile import create_normal_profile, create_private_profile
from guild.ui.main_window import MainWindow
from guild.ui.window_manager import WindowManager
from tests.helpers import make_page, run_js, serve_directory, show_and_settle, wait_until
from tests.test_permissions import FakePermission

PAGE = """<!doctype html><title>{name}</title><h1>{name}</h1>
<script>
window.log = [];
function notif() {{
  Notification.requestPermission().then(r => log.push('notif-' + r));
}}
</script>"""

@pytest.fixture
def site(tmp_path):
    for name in ("a", "b"):
        (tmp_path / f"{name}.html").write_text(PAGE.format(name=name.upper()), encoding="utf-8")
    server, port = serve_directory(tmp_path)
    yield f"http://localhost:{port}", tmp_path
    server.shutdown()

@pytest.fixture(scope="module")
def shared_profile(app):
    profile = create_private_profile()
    yield profile
    QTest.qWait(200)
    delete_qobject(profile)

@pytest.fixture
def make_window(app, shared_profile):
    made = []

    def make(url, scripted=True):
        window = MainWindow(start_url=url, profile=shared_profile)
        made.append(window)
        show_and_settle(window)
        if scripted:
            wait_until(lambda: run_js(window.page, "typeof notif") == "function")
        return window

    yield make
    for window in made:
        window.close()
        delete_qobject(window)
    QTest.qWait(100)
    for permission in shared_profile.listAllPermissions():
        permission.reset()

def ask(window):
    run_js(window.page, "notif();0")

def popover_shown(window) -> bool:
    return wait_until(lambda: window.permission_popover.isVisible(), 6000)

def log_of(window):
    return run_js(window.page, "JSON.stringify(log)")

def log_has(window, entry) -> bool:
    return wait_until(lambda: entry in log_of(window), 6000)

def click(button):
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)

def test_a_request_opens_the_popover_naming_the_site_and_the_feature(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    assert not window.permission_popover.isVisible()
    ask(window)
    assert popover_shown(window)
    assert window.permission_popover.message.text() == "<b>localhost</b> quer mostrar notificações"

def test_allow_grants_and_closes_the_popover(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    click(window.permission_popover.allow_button)
    assert log_has(window, "notif-granted")
    assert not window.permission_popover.isVisible()
    assert window.manager.permissions.count(window.manager.current_id) == 0
    assert run_js(window.page, "Notification.permission") == "granted"

def test_block_denies_and_remembers_the_decision(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    click(window.permission_popover.block_button)
    assert log_has(window, "notif-denied")
    assert not window.permission_popover.isVisible()
    assert run_js(window.page, "Notification.permission") == "denied"
    ask(window)
    QTest.qWait(500)
    assert not window.permission_popover.isVisible()

def test_a_granted_decision_is_remembered_for_the_next_request(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    click(window.permission_popover.allow_button)
    assert log_has(window, "notif-granted")
    run_js(window.page, "log.length = 0; notif(); 0")
    assert log_has(window, "notif-granted")
    assert not window.permission_popover.isVisible()

def test_closing_without_choosing_blocks_this_time_only(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    click(window.permission_popover.close_button)
    assert log_has(window, "notif-denied")
    assert not window.permission_popover.isVisible()
    assert run_js(window.page, "Notification.permission") == "default"
    run_js(window.page, "log.length = 0; notif(); 0")
    assert popover_shown(window)

def test_escape_in_the_popover_blocks_this_time_only(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    window.permission_popover.setFocus()
    QTest.keyClick(window.permission_popover, Qt.Key.Key_Escape)
    assert log_has(window, "notif-denied")
    assert not window.permission_popover.isVisible()
    assert run_js(window.page, "Notification.permission") == "default"

def test_the_page_gets_the_focus_back_after_the_answer(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    window.address.setFocus()
    assert wait_until(lambda: window.address.hasFocus())
    window.permission_popover.allow_button.click()
    assert wait_until(lambda: not window.permission_popover.isVisible())
    assert wait_until(lambda: not window.address.hasFocus())

def test_the_popover_sits_under_the_address_field_inside_the_window(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    popover = window.permission_popover
    field_left = window.address_field.mapTo(window._body, QPoint(0, 0)).x()
    body = window._body.rect()
    assert abs(popover.geometry().left() + popover._pad - field_left) <= 1
    bar_bottom = window.top_bar.mapTo(window._body, QPoint(0, 0)).y() + window.top_bar.height()
    assert bar_bottom - 8 <= popover.geometry().top() + popover._pad <= bar_bottom + 12
    assert body.contains(popover.geometry())
    assert popover.parent() is window._body

def test_the_popover_stays_inside_the_window_when_it_shrinks(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    window.resize(560, 500)
    QTest.qWait(300)
    assert window._body.rect().contains(window.permission_popover.geometry())
    window.resize(1200, 800)
    QTest.qWait(300)
    assert window._body.rect().contains(window.permission_popover.geometry())

def test_the_popover_is_above_the_page(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    assert window.permission_popover.isVisibleTo(window)
    siblings = window._body.children()
    assert siblings.index(window.permission_popover) > siblings.index(window.content)

def test_navigating_away_drops_the_request(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    window.navigate(f"{site[0]}/b.html")
    assert wait_until(lambda: not window.permission_popover.isVisible())
    assert window.manager.permissions.count(window.manager.current_id) == 0

def test_reloading_drops_the_request(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    window.view.reload()
    assert wait_until(lambda: not window.permission_popover.isVisible())

def test_changing_only_the_fragment_keeps_the_request(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    run_js(window.page, "location.hash = 'x'; 0")
    QTest.qWait(500)
    assert window.permission_popover.isVisible()

def test_the_request_waits_for_its_page_to_be_active_again(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    first = window.manager.current_id
    ask(window)
    assert popover_shown(window)
    second = window.manager.open_page(f"{site[0]}/b.html")
    assert window.manager.current_id == second
    assert wait_until(lambda: not window.permission_popover.isVisible())
    assert window.manager.permissions.count(first) == 1
    window.manager.activate(first)
    assert window.permission_popover.isVisible()
    click(window.permission_popover.allow_button)
    assert log_has(window, "notif-granted")

def test_a_request_from_a_hidden_page_shows_when_the_page_becomes_active(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    first = window.manager.current_id
    second = window.manager.open_page(f"{site[0]}/b.html", activate=False)
    wait_until(lambda: run_js(window.manager.page_of(second), "typeof notif") == "function")
    run_js(window.manager.page_of(second), "notif();0")
    assert wait_until(lambda: window.manager.permissions.count(second) == 1)
    assert not window.permission_popover.isVisible()
    window.manager.activate(second)
    assert window.permission_popover.isVisible()
    assert window.manager.current_id == second
    assert window.manager.permissions.count(first) == 0

def test_the_popover_is_hidden_in_the_map_and_comes_back(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    window.open_map()
    assert not window.permission_popover.isVisible()
    window.close_map()
    assert window.permission_popover.isVisible()

def test_the_popover_is_hidden_while_a_panel_is_open(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    ask(window)
    assert popover_shown(window)
    window.open_history()
    assert not window.permission_popover.isVisible()
    window.dismiss_panels()
    assert window.permission_popover.isVisible()

def test_a_request_that_arrives_in_the_map_waits_for_the_page(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    window.open_map()
    ask(window)
    assert wait_until(lambda: window.manager.permissions.count(window.manager.current_id) == 1)
    assert not window.permission_popover.isVisible()
    window.close_map()
    assert window.permission_popover.isVisible()

def test_closing_the_page_forgets_its_requests(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    other = window.manager.open_page(f"{site[0]}/b.html", activate=False)
    first = window.manager.current_id
    ask(window)
    assert popover_shown(window)
    window.manager.close_page(first)
    assert window.manager.permissions.count(first) == 0
    assert not window.permission_popover.isVisible()
    assert window.manager.current_id == other

def test_a_late_request_for_a_closed_page_is_denied(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    node = window.manager.current_id
    denied = []

    class Late:
        def isValid(self):
            return True

        def deny(self):
            denied.append(True)

    window.manager.close_page(node)
    window.manager._on_permission_requested(node, Late())
    assert denied == [True]

def test_several_requests_are_shown_one_after_the_other(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    node = window.manager.current_id
    queue = window.manager.permissions
    first = FakePermission(QWebEnginePermission.PermissionType.MediaVideoCapture, "https://cam.example")
    second = FakePermission(QWebEnginePermission.PermissionType.MediaAudioCapture, "https://cam.example")
    queue.add(node, first)
    queue.add(node, second)
    popover = window.permission_popover
    assert popover.isVisible()
    assert popover.message.text() == "<b>cam.example</b> quer usar sua câmera"
    assert popover.more.isVisible()
    assert popover.more.text() == "Mais 1 pedido"
    click(popover.allow_button)
    assert first.actions() == ["grant"]
    assert popover.isVisible()
    assert popover.message.text() == "<b>cam.example</b> quer usar seu microfone"
    assert not popover.more.isVisible()
    click(popover.block_button)
    assert second.actions() == ["deny"]
    assert not popover.isVisible()

def test_a_local_file_is_named_as_a_local_page(make_window, tmp_path):
    window = make_window(make_page(tmp_path, "local.html", "Local"), scripted=False)
    window.manager.permissions.add(window.manager.current_id, FakePermission(origin="file:///"))
    assert window.permission_popover.isVisible()
    assert window.permission_popover.message.text() == f"<b>{LOCAL_ORIGIN_LABEL}</b> quer mostrar notificações"

def test_an_answer_with_no_current_page_is_harmless(make_window, site):
    window = make_window(f"{site[0]}/a.html")
    window._answer_permission("allow")
    assert not window.permission_popover.isVisible()

def test_a_private_window_asks_too_and_forgets_when_it_closes(app, site):
    windows = WindowManager(search_template="https://example.com/?q={}")
    first = windows.open_private_window(f"{site[0]}/a.html")
    show_and_settle(first)
    wait_until(lambda: run_js(first.page, "typeof notif") == "function")
    ask(first)
    assert popover_shown(first)
    click(first.permission_popover.allow_button)
    assert log_has(first, "notif-granted")
    second = windows.open_private_window(f"{site[0]}/a.html")
    show_and_settle(second)
    wait_until(lambda: run_js(second.page, "typeof notif") == "function")
    assert run_js(second.page, "Notification.permission") == "default"
    ask(second)
    assert popover_shown(second)
    assert not first.permission_popover.isVisible()
    windows.shutdown()
    QTest.qWait(300)

def test_the_normal_profile_stores_permissions_on_disk_and_the_private_one_in_memory(app, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    policy = QWebEngineProfile.PersistentPermissionsPolicy
    normal = create_normal_profile()
    private = create_private_profile()
    try:
        assert normal.persistentPermissionsPolicy() == policy.StoreOnDisk
        assert private.persistentPermissionsPolicy() == policy.StoreInMemory
    finally:
        delete_qobject(private)
        delete_qobject(normal)
