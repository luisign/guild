from __future__ import annotations
import os
import subprocess
import sys
from pathlib import Path
import pytest
pytest.importorskip("PySide6.QtWebEngineWidgets")
from PySide6.QtTest import QTest
from shiboken6 import delete as delete_qobject
from guild.core.downloads import DownloadState, default_download_folder
from guild.core.settings import Settings
from guild.ui.browser_profile import create_private_profile
from guild.ui.download_toast import BAR_STEPS
from guild.ui.main_window import MainWindow
from guild.ui.window_manager import WindowManager
from tests.download_server import DownloadServer
from tests.helpers import click, element_center, show_and_settle, wait_until

ROOT = Path(__file__).resolve().parent.parent

APP_SCRIPT = """
import sys
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from guild.core import paths
from guild.core.storage import open_storage
from guild.ui.browser_profile import create_normal_profile
from guild.ui.window_manager import WindowManager
from tests.helpers import click, element_center, wait_until

app = QApplication([])
paths.ensure_dirs()
storage = open_storage(paths.database_path())
profile = create_normal_profile(app)
folder = Path(sys.argv[2])
windows = WindowManager(profile=profile, storage=storage, download_folder=lambda: folder)
window = windows.open_window(sys.argv[1])
wait_until(lambda: window.page.title() == "Downloads")
QTest.qWait(400)
click(window.view, element_center(window.page, "plain"))
wait_until(lambda: window.download_toast.rows and not window.download_toast.rows[0].item.active)
print("BAIXADO", flush=True)
QTimer.singleShot(0, app.quit)
app.exec()
windows.shutdown()
storage.close()
"""

@pytest.fixture(scope="module")
def server():
    running = DownloadServer()
    yield running
    running.stop()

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

    def make(profile=None, private=False, where=None):
        window = MainWindow(
            start_url=server.url("/page.html"),
            profile=profile or shared_profile,
            private=private,
            download_folder=lambda: where or folder,
        )
        show_and_settle(window)
        assert wait_until(lambda: window.page.title() == "Downloads")
        QTest.qWait(300)
        made.append(window)
        return window

    yield make
    for window in made:
        window.close()
        delete_qobject(window)
        QTest.qWait(100)

def files(folder):
    return sorted(path.name for path in folder.iterdir()) if folder.exists() else []

def start(window, link_id, rows):
    click(window.view, element_center(window.page, link_id))
    assert wait_until(lambda: len(window.download_toast.rows) >= rows, 10000)
    return window.download_toast.rows[rows - 1]

def finished(row):
    return wait_until(lambda: not row.item.active, 20000)

def test_a_link_to_a_file_saves_it_and_shows_the_result(make_window, folder):
    window = make_window()
    row = start(window, "plain", 1)
    assert finished(row)
    assert row.item.state is DownloadState.DONE
    assert files(folder) == ["report.bin"]
    assert (folder / "report.bin").stat().st_size == 60000
    assert row.status.full_text == "Concluído · 60,0 kB · em Downloads"
    assert row.name.full_text == "report.bin"
    assert window.download_toast.isVisible()
    assert window.downloads.active_items == []
    assert window.page.url().path() == "/page.html"

def test_the_toast_sits_in_the_lower_left_corner_inside_the_window(make_window):
    window = make_window()
    start(window, "plain", 1)
    toast, area = window.download_toast, window.content.geometry()
    assert toast.parent() is window._body
    assert toast.x() + toast._pad == area.left() + 12
    assert toast.y() + toast.height() - toast._pad - toast._shadow_dy == area.bottom() + 1 - 12
    assert window._body.rect().contains(toast.geometry())

def test_the_toast_follows_the_window_when_it_is_resized(make_window):
    window = make_window()
    start(window, "plain", 1)
    window.resize(900, 600)
    QTest.qWait(300)
    toast, area = window.download_toast, window.content.geometry()
    assert toast.y() + toast.height() - toast._pad - toast._shadow_dy == area.bottom() + 1 - 12
    assert window._body.rect().contains(toast.geometry())

def test_the_toast_stays_under_the_scrim_and_above_the_page(make_window):
    window = make_window()
    start(window, "plain", 1)
    children = window._body.children()
    assert children.index(window.content) < children.index(window.download_toast) < children.index(window.panel_scrim)

def test_the_toast_stays_visible_in_the_map(make_window):
    window = make_window()
    start(window, "slow", 1)
    window.open_map()
    QTest.qWait(200)
    assert window.in_map_mode
    assert window.download_toast.isVisible()

def test_the_same_download_twice_never_overwrites_the_first(make_window, folder):
    window = make_window()
    assert finished(start(window, "plain", 1))
    assert finished(start(window, "again", 2))
    assert files(folder) == ["report (1).bin", "report.bin"]
    assert window.download_toast.rows[1].name.full_text == "report (1).bin"
    assert (folder / "report.bin").stat().st_size == 60000

def test_a_file_in_the_browsers_own_default_folder_does_not_rename_the_download(make_window, shared_profile, folder, tmp_path):
    elsewhere = tmp_path / "Elsewhere"
    elsewhere.mkdir()
    (elsewhere / "report.bin").write_bytes(b"old")
    previous = shared_profile.downloadPath()
    shared_profile.setDownloadPath(str(elsewhere))
    try:
        window = make_window()
        assert finished(start(window, "plain", 1))
    finally:
        shared_profile.setDownloadPath(previous)
    assert files(folder) == ["report.bin"]
    assert files(elsewhere) == ["report.bin"]

def test_a_double_extension_is_kept_together(make_window, folder):
    window = make_window()
    assert finished(start(window, "tar", 1))
    assert finished(start(window, "tar", 2))
    assert files(folder) == ["data (1).tar.gz", "data.tar.gz"]

def test_the_download_attribute_chooses_the_name(make_window, folder):
    window = make_window()
    assert finished(start(window, "named", 1))
    assert files(folder) == ["renamed.txt"]
    assert (folder / "renamed.txt").stat().st_size == 500

def test_a_link_for_a_new_page_downloads_and_leaves_no_empty_page(make_window, folder):
    window = make_window()
    row = start(window, "blank", 1)
    assert finished(row)
    assert files(folder) == ["popup.bin"]
    assert wait_until(lambda: len(window.manager.graph) == 1)
    assert window.page.url().path() == "/page.html"
    assert (folder / "popup.bin").stat().st_size == 60000

def test_progress_is_shown_and_cancelling_leaves_no_file_behind(make_window, folder):
    window = make_window()
    row = start(window, "slow", 1)
    assert wait_until(lambda: row.item.received > 0 and row.bar.value() > 0, 10000)
    assert row.bar.maximum() == BAR_STEPS
    assert "de 400 kB" in row.status.full_text
    assert row.item.active
    row.button.click()
    assert row.item.state is DownloadState.CANCELLED
    assert row.status.full_text == "Cancelado"
    assert wait_until(lambda: files(folder) == [], 10000)
    assert window.downloads.active_items == []

def test_a_cancelled_name_can_be_used_again(make_window, folder):
    window = make_window()
    row = start(window, "slow", 1)
    assert wait_until(lambda: row.item.received > 0, 10000)
    row.button.click()
    assert wait_until(lambda: files(folder) == [], 10000)
    again = start(window, "slow", 2)
    assert again.name.full_text == "slow.bin"
    again.button.click()

def test_an_interrupted_download_fails_with_a_reason_and_leaves_nothing(make_window, folder):
    window = make_window()
    row = start(window, "cut", 1)
    assert wait_until(lambda: not row.item.active, 40000)
    assert row.item.state is DownloadState.FAILED
    assert row.status.full_text == "Falhou: o servidor encerrou antes do fim"
    assert row.expiring
    assert wait_until(lambda: files(folder) == [], 10000)

def test_an_unknown_size_shows_a_busy_bar_and_finishes(make_window, folder):
    window = make_window()
    row = start(window, "unknown", 1)
    assert row.item.active
    assert (row.bar.minimum(), row.bar.maximum()) == (0, 0)
    assert finished(row)
    assert row.status.full_text == "Concluído · 100 kB · em Downloads"
    assert files(folder) == ["unknown.bin"]

def test_a_hostile_file_name_cannot_leave_the_folder(make_window, folder, tmp_path):
    window = make_window()
    assert finished(start(window, "hostile", 1))
    saved = files(folder)
    assert len(saved) == 1
    assert "/" not in saved[0]
    assert list(tmp_path.rglob("evil.bin")) in ([], [folder / saved[0]])
    assert not (tmp_path.parent / "evil.bin").exists()

def test_the_folder_is_created_when_it_does_not_exist(make_window, folder):
    window = make_window()
    assert not folder.exists()
    assert finished(start(window, "plain", 1))
    assert folder.is_dir()

def test_a_folder_that_cannot_be_used_is_reported_in_the_toast(make_window, tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("file", encoding="utf-8")
    window = make_window(where=blocker / "inside")
    row = start(window, "plain", 1)
    assert row.item.state is DownloadState.FAILED
    assert row.status.full_text.startswith("Falhou: não foi possível salvar em inside")
    assert blocker.read_text(encoding="utf-8") == "file"

def test_closing_the_window_cancels_its_downloads(make_window, folder):
    window = make_window()
    row = start(window, "slow", 1)
    assert wait_until(lambda: row.item.received > 0, 10000)
    item = row.item
    window.close()
    assert item.state is DownloadState.CANCELLED
    assert wait_until(lambda: files(folder) == [], 10000)

def test_windows_sharing_a_profile_each_show_only_their_own_downloads(make_window, folder):
    first, second = make_window(), make_window()
    assert finished(start(first, "plain", 1))
    QTest.qWait(300)
    assert len(first.download_toast.rows) == 1
    assert second.download_toast.rows == []
    assert files(folder) == ["report.bin"]
    assert finished(start(second, "plain", 1))
    assert len(first.download_toast.rows) == 1
    assert files(folder) == ["report (1).bin", "report.bin"]

def test_a_private_window_downloads_too(make_window, folder):
    window = make_window(profile=create_private_profile(), private=True)
    assert window.private
    assert finished(start(window, "plain", 1))
    assert files(folder) == ["report.bin"]

def test_finished_rows_leave_by_themselves(make_window):
    window = make_window()
    window.download_toast._expiry[DownloadState.DONE] = 200
    row = start(window, "plain", 1)
    assert finished(row)
    assert wait_until(lambda: window.download_toast.rows == [], 10000)
    assert not window.download_toast.isVisible()

def test_the_window_manager_hands_the_folder_to_every_window(app, shared_profile, folder):
    windows = WindowManager(profile=shared_profile, download_folder=lambda: folder)
    normal = windows.open_window()
    private = windows.open_private_window()
    try:
        assert normal._download_folder() == folder
        assert private._download_folder() == folder
    finally:
        windows.shutdown()

def test_without_a_chosen_folder_a_window_uses_the_users_download_folder(app, shared_profile):
    window = MainWindow(profile=shared_profile)
    try:
        assert window._download_folder() == default_download_folder()
    finally:
        window.close()
        delete_qobject(window)

def test_the_folder_chosen_in_the_settings_receives_the_next_download(app, server, shared_profile, tmp_path):
    settings = Settings()
    first, second = tmp_path / "Primeira", tmp_path / "Segunda"
    window = MainWindow(start_url=server.url("/page.html"), profile=shared_profile, settings=settings)
    try:
        show_and_settle(window)
        assert wait_until(lambda: window.page.title() == "Downloads")
        QTest.qWait(300)
        picks = [first, second]
        window.settings_dialog._choose_folder = lambda parent, start: picks.pop(0)
        window.open_settings_dialog()
        window.settings_dialog.folder_button.click()
        assert settings.download_folder() == first
        row = start(window, "plain", 1)
        assert finished(row)
        assert files(first) == ["report.bin"]
        window.settings_dialog.folder_button.click()
        assert settings.download_folder() == second
        row = start(window, "plain", 2)
        assert finished(row)
        assert files(second) == ["report.bin"]
        assert files(first) == ["report.bin"]
    finally:
        window.close()
        delete_qobject(window)
        QTest.qWait(100)
        settings.deleteLater()

def test_the_real_app_downloads_with_a_normal_profile_exits_cleanly_and_keeps_no_record(server, tmp_path):
    env = dict(os.environ)
    for key in ("DATA", "CONFIG", "CACHE"):
        env[f"XDG_{key}_HOME"] = str(tmp_path / key.lower())
    folder = tmp_path / "Baixados"
    env["PYTHONPATH"] = str(ROOT)
    result = subprocess.run(
        [sys.executable, "-c", APP_SCRIPT, server.url("/page.html"), str(folder)],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "BAIXADO" in result.stdout
    assert files(folder) == ["report.bin"]
    assert (folder / "report.bin").stat().st_size == 60000
    keeping = [
        path
        for root in (tmp_path / "data", tmp_path / "config")
        if root.exists()
        for path in root.rglob("*")
        if path.is_file() and b"report.bin" in path.read_bytes()
    ]
    assert keeping == []
