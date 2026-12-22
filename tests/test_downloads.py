from __future__ import annotations
import os
from pathlib import Path
import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest
from guild.core import downloads as downloads_module
from guild.i18n import tr
from guild.core.downloads import (
    MAX_NAME_BYTES,
    DownloadController,
    DownloadItem,
    DownloadState,
    clean_file_name,
    default_download_folder,
    describe_failure,
    format_size,
    split_name,
    unique_name,
    with_image_extension,
)

_State = QWebEngineDownloadRequest.DownloadState
_Reason = QWebEngineDownloadRequest.DownloadInterruptReason

class FakeRequest(QObject):
    receivedBytesChanged = Signal()
    totalBytesChanged = Signal()
    downloadFileNameChanged = Signal()
    stateChanged = Signal(object)

    def __init__(self, name="file.bin", page=None, save_page=False, suggested=None, mime="application/octet-stream"):
        super().__init__()
        self._mime = mime
        self._name = name
        self._suggested = name if suggested is None else suggested
        self._page = page
        self._save_page = save_page
        self.received = 0
        self.total = 0
        self.directory = ""
        self.accepted = False
        self.cancelled = 0
        self.reason = _Reason.NoReason
        self.deleted = False

    def _alive(self):
        if self.deleted:
            raise RuntimeError("Internal C++ object already deleted.")

    def isSavePageDownload(self):
        return self._save_page

    def page(self):
        return self._page

    def mimeType(self):
        return self._mime

    def downloadFileName(self):
        self._alive()
        return self._name

    def suggestedFileName(self):
        self._alive()
        return self._suggested

    def setDownloadFileName(self, name):
        self._name = name

    def setDownloadDirectory(self, directory):
        self.directory = directory

    def accept(self):
        self.accepted = True
        self.stateChanged.emit(_State.DownloadInProgress)

    def cancel(self):
        self._alive()
        self.cancelled += 1
        self.stateChanged.emit(_State.DownloadCancelled)

    def receivedBytes(self):
        self._alive()
        return self.received

    def totalBytes(self):
        self._alive()
        return self.total

    def interruptReason(self):
        return self.reason

    def push(self, received, total=None):
        self.received = received
        if total is not None:
            self.total = total
            self.totalBytesChanged.emit()
        self.receivedBytesChanged.emit()

class FakeProfile(QObject):
    downloadRequested = Signal(object)

class FakeManager:
    def __init__(self):
        self.pages = {}
        self.blank = set()
        self.closed = []

    def own(self, page, node_id=1):
        self.pages[id(page)] = node_id
        return page

    def node_of(self, page):
        return self.pages.get(id(page))

    def is_blank_child(self, node_id):
        return node_id in self.blank

    def close_page(self, node_id):
        self.closed.append(node_id)
        self.blank.discard(node_id)

def record(signal):
    calls = []
    signal.connect(lambda *args: calls.append(args))
    return calls

@pytest.mark.parametrize(
    "raw, expected",
    [
        ("report.pdf", "report.pdf"),
        ("  spaced name.txt  ", "spaced name.txt"),
        ("../../etc/passwd", ".._.._etc_passwd"),
        ("a\\b\\c.txt", "a_b_c.txt"),
        ("bad\x00name\x1f.bin", "bad_name_.bin"),
        ("", "download"),
        ("   ", "download"),
        (".", "download"),
        ("..", "download"),
        ("relatório final.pdf", "relatório final.pdf"),
        (".bashrc", ".bashrc"),
    ],
)
def test_clean_file_name(raw, expected):
    assert clean_file_name(raw) == expected

def test_a_long_name_is_shortened_keeping_the_extension():
    cleaned = clean_file_name("a" * 400 + ".tar.gz")
    assert len(cleaned.encode()) <= MAX_NAME_BYTES
    assert cleaned.endswith(".tar.gz")
    assert cleaned.startswith("aaa")

def test_shortening_never_splits_a_multibyte_character():
    cleaned = clean_file_name("ã" * 300 + ".pdf")
    assert len(cleaned.encode()) <= MAX_NAME_BYTES
    assert cleaned.endswith(".pdf")
    assert set(cleaned[: -len(".pdf")]) == {"ã"}

def test_a_name_exactly_at_the_limit_is_left_untouched():
    name = "a" * (MAX_NAME_BYTES - 5) + " .pdf"
    assert len(name.encode()) == MAX_NAME_BYTES
    assert clean_file_name(name) == name

def test_shortening_does_not_leave_a_space_before_the_extension():
    cleaned = clean_file_name("a" * 195 + " " + "b" * 50 + ".pdf")
    assert cleaned == "a" * 195 + ".pdf"

def test_a_name_that_is_only_a_long_extension_is_still_shortened():
    cleaned = clean_file_name("." + "e" * 400)
    assert 0 < len(cleaned.encode()) <= MAX_NAME_BYTES

@pytest.mark.parametrize(
    "name, expected",
    [
        ("report.pdf", ("report", ".pdf")),
        ("noextension", ("noextension", "")),
        ("archive.tar.gz", ("archive", ".tar.gz")),
        ("ARCHIVE.TAR.XZ", ("ARCHIVE", ".TAR.XZ")),
        ("my.file.name.txt", ("my.file.name", ".txt")),
        (".bashrc", (".bashrc", "")),
        ("file." + "x" * 30, ("file." + "x" * 30, "")),
        ("file." + "x" * 15, ("file", "." + "x" * 15)),
        ("file." + "x" * 16, ("file." + "x" * 16, "")),
        (".tar.gz", (".tar.gz", "")),
    ],
)
def test_split_name(name, expected):
    assert split_name(name) == expected

def test_unique_name_keeps_a_free_name():
    assert unique_name("report.pdf", lambda candidate: False) == "report.pdf"

def test_unique_name_adds_a_number_before_the_extension():
    taken = {"report.pdf", "report (1).pdf"}
    assert unique_name("report.pdf", taken.__contains__) == "report (2).pdf"

def test_unique_name_numbers_names_without_extension():
    assert unique_name("notes", {"notes"}.__contains__) == "notes (1)"

def test_unique_name_keeps_a_double_extension_together():
    assert unique_name("data.tar.gz", {"data.tar.gz"}.__contains__) == "data (1).tar.gz"

@pytest.mark.parametrize(
    "value, expected",
    [
        (0, "0 B"),
        (999, "999 B"),
        (1000, "1,0 kB"),
        (1500, "1,5 kB"),
        (99_999, "100 kB"),
        (100_000, "100 kB"),
        (999_400, "999 kB"),
        (999_600, "1,0 MB"),
        (999_949, "1,0 MB"),
        (15_300_000, "15,3 MB"),
        (2_500_000_000, "2,5 GB"),
        (7_000_000_000_000_000, "7000 TB"),
        (-5, "0 B"),
    ],
)
def test_format_size(value, expected):
    assert format_size(value) == expected

@pytest.mark.parametrize(
    "reason, expected",
    [
        (_Reason.FileNoSpace, "sem espaço em disco"),
        (_Reason.FileAccessDenied, "sem permissão para gravar na pasta"),
        (_Reason.NetworkDisconnected, "conexão perdida"),
        (38, "o servidor encerrou antes do fim"),
        (_Reason.NoReason, tr("download.fail.default")),
        (999, tr("download.fail.default")),
        ("lixo", tr("download.fail.default")),
        (None, tr("download.fail.default")),
    ],
)
def test_describe_failure(reason, expected):
    assert describe_failure(reason) == expected

def test_the_default_folder_is_the_users_download_folder(tmp_path, monkeypatch):
    config = tmp_path / "config"
    config.mkdir()
    (config / "user-dirs.dirs").write_text(f'XDG_DOWNLOAD_DIR="{tmp_path / "Baixados"}"\n', encoding="utf-8")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    assert default_download_folder() == tmp_path / "Baixados"

def test_the_default_folder_falls_back_to_the_home_folder(monkeypatch):
    class Nothing:
        class StandardLocation:
            DownloadLocation = 0

        @staticmethod
        def writableLocation(_location):
            return ""

    monkeypatch.setattr(downloads_module, "QStandardPaths", Nothing)
    assert default_download_folder() == Path.home()

def test_the_default_folder_is_always_a_path():
    folder = default_download_folder()
    assert folder.is_absolute()

@pytest.fixture
def request_for_item(app):
    return FakeRequest()

def test_a_new_item_is_active_and_empty(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    assert item.active
    assert item.progress is None
    assert item.path == tmp_path / "file.bin"

def test_progress_follows_the_received_bytes(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    changes = record(item.changed)
    request_for_item.push(250, 1000)
    assert (item.received, item.total, item.progress) == (250, 1000, 0.25)
    assert changes
    request_for_item.push(1000)
    assert item.progress == 1.0

def test_progress_never_goes_over_one(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    request_for_item.push(1500, 1000)
    assert item.progress == 1.0

def test_an_unknown_total_has_no_progress(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    request_for_item.push(500, 0)
    assert item.progress is None
    assert item.received == 500

def test_unchanged_numbers_do_not_signal(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    request_for_item.push(100, 1000)
    changes = record(item.changed)
    request_for_item.receivedBytesChanged.emit()
    assert changes == []

def test_completion_finishes_the_item(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    request_for_item.received = 700
    request_for_item.total = 0
    request_for_item.stateChanged.emit(_State.DownloadCompleted)
    assert item.state is DownloadState.DONE
    assert (item.received, item.total) == (700, 700)
    assert item.progress == 1.0

def test_cancelling_asks_the_request_and_finishes(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    item.cancel()
    assert request_for_item.cancelled == 1
    assert item.state is DownloadState.CANCELLED
    assert item.failure == ""

def test_cancelling_twice_asks_only_once(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    item.cancel()
    item.cancel()
    assert request_for_item.cancelled == 1

def test_a_cancel_that_the_request_never_confirms_still_finishes(tmp_path):
    class Silent(FakeRequest):
        def cancel(self):
            self.cancelled += 1

    request = Silent()
    item = DownloadItem("file.bin", tmp_path, request)
    item.cancel()
    assert item.state is DownloadState.CANCELLED

def test_an_interruption_fails_with_the_reason_and_cleans_up(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    request_for_item.received = 50
    request_for_item.reason = _Reason.FileNoSpace
    request_for_item.stateChanged.emit(_State.DownloadInterrupted)
    assert item.state is DownloadState.FAILED
    assert item.failure == "sem espaço em disco"
    assert item.received == 50
    assert request_for_item.cancelled == 1

def test_signals_after_the_end_are_ignored(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    request_for_item.stateChanged.emit(_State.DownloadCompleted)
    changes = record(item.changed)
    request_for_item.push(10, 20)
    request_for_item.stateChanged.emit(_State.DownloadCancelled)
    request_for_item.downloadFileNameChanged.emit()
    assert item.state is DownloadState.DONE
    assert changes == []

def test_a_request_deleted_by_qt_fails_the_item_instead_of_crashing(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    request_for_item.deleted = True
    request_for_item.receivedBytesChanged.emit()
    assert item.state is DownloadState.FAILED
    assert item.failure == tr("download.fail.default")

def test_cancelling_a_request_deleted_by_qt_does_not_crash(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    request_for_item.deleted = True
    item.cancel()
    assert item.state is DownloadState.CANCELLED

def test_a_rename_by_qt_updates_the_name(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    changes = record(item.changed)
    request_for_item.setDownloadFileName("file (1).bin")
    request_for_item.downloadFileNameChanged.emit()
    assert item.name == "file (1).bin"
    assert changes

def test_a_name_notification_without_a_new_name_changes_nothing(request_for_item, tmp_path):
    item = DownloadItem("file.bin", tmp_path, request_for_item)
    changes = record(item.changed)
    request_for_item.downloadFileNameChanged.emit()
    assert changes == []
    assert item.name == "file.bin"

def test_an_item_that_never_started_is_already_failed(tmp_path):
    item = DownloadItem("file.bin", tmp_path, None, "motivo")
    assert item.state is DownloadState.FAILED
    assert item.failure == "motivo"
    item.cancel()
    assert item.state is DownloadState.FAILED

@pytest.fixture
def setup(app, tmp_path):
    profile = FakeProfile()
    manager = FakeManager()
    folder = tmp_path / "Downloads"
    controller = DownloadController(profile, manager, lambda: folder)
    page = manager.own(object())
    added = record(controller.item_added)
    yield profile, manager, folder, controller, page, added
    controller.deleteLater()
    profile.deleteLater()

def ask(profile, request):
    profile.downloadRequested.emit(request)
    return request

def test_a_request_from_one_of_our_pages_is_accepted_into_the_folder(setup):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("report.pdf", page))
    assert request.accepted
    assert request.directory == str(folder)
    assert request._name == "report.pdf"
    assert folder.is_dir()
    assert len(added) == 1
    item = added[0][0]
    assert item.path == folder / "report.pdf"
    assert controller.active_items == [item]

def test_a_request_from_another_window_is_left_alone(setup):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("report.pdf", object()))
    assert not request.accepted
    assert added == []
    assert not folder.exists()

def test_a_request_without_a_page_is_left_alone(setup):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("report.pdf", None))
    assert not request.accepted
    assert added == []

def test_saving_the_page_itself_is_not_handled(setup):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("page.mhtml", page, save_page=True))
    assert not request.accepted
    assert added == []

def test_an_existing_file_is_never_overwritten(setup):
    profile, manager, folder, controller, page, added = setup
    folder.mkdir()
    (folder / "report.pdf").write_text("old", encoding="utf-8")
    (folder / "report (1).pdf").write_text("old", encoding="utf-8")
    request = ask(profile, FakeRequest("report.pdf", page))
    assert request._name == "report (2).pdf"
    assert (folder / "report.pdf").read_text(encoding="utf-8") == "old"

@pytest.mark.parametrize(
    "name, mime, expected",
    [
        ("foto", "image/png", "foto.png"),
        ("foto.png", "image/png", "foto.png"),
        ("FOTO.PNG", "image/png", "FOTO.PNG"),
        ("foto", "image/jpeg", "foto.jpg"),
        ("foto.jpeg", "image/jpeg", "foto.jpeg"),
        ("foto.jfif", "image/jpeg", "foto.jfif"),
        ("foto.jpg", "image/png", "foto.jpg.png"),
        ("image.php", "image/webp", "image.php.webp"),
        ("images", "image/gif", "images.gif"),
        ("logo", "image/svg+xml", "logo.svg"),
        ("logo.svg", "image/svg+xml", "logo.svg"),
        ("icone", "image/x-icon", "icone.ico"),
        ("icone", "image/vnd.microsoft.icon", "icone.ico"),
        ("foto", "image/avif", "foto.avif"),
        ("foto", "image/bmp", "foto.bmp"),
        ("foto", "image/tiff", "foto.tif"),
        ("foto.tiff", "image/tiff", "foto.tiff"),
        ("foto", "image/png; charset=binary", "foto.png"),
        ("foto", "IMAGE/PNG", "foto.png"),
        ("foto", " image/png ", "foto.png"),
        ("foto", "image/desconhecida", "foto"),
        ("relatorio", "application/pdf", "relatorio"),
        ("relatorio", "application/octet-stream", "relatorio"),
        ("foto", "", "foto"),
        ("foto", None, "foto"),
        ("a.b.c", "image/png", "a.b.c.png"),
        ("download", "image/jpeg", "download.jpg"),
    ],
)
def test_an_image_without_its_extension_gets_the_one_of_its_type(name, mime, expected):
    assert with_image_extension(name, mime) == expected

def test_an_image_without_an_extension_is_saved_with_the_one_of_its_type(setup):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("images", page, mime="image/jpeg"))
    assert request._name == "images.jpg"
    assert added[0][0].path == folder / "images.jpg"

def test_an_image_with_no_name_at_all_is_called_download_with_its_extension(setup):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("", page, mime="image/png"))
    assert request._name == "download.png"

def test_the_extension_of_an_image_is_added_before_looking_for_a_free_name(setup):
    profile, manager, folder, controller, page, added = setup
    folder.mkdir()
    (folder / "foto.png").write_text("old", encoding="utf-8")
    request = ask(profile, FakeRequest("foto", page, mime="image/png"))
    assert request._name == "foto (1).png"
    assert (folder / "foto.png").read_text(encoding="utf-8") == "old"

def test_a_file_that_is_not_an_image_keeps_its_name(setup):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("relatorio", page, mime="application/pdf"))
    assert request._name == "relatorio"

def test_a_very_long_image_name_keeps_room_for_its_extension(setup):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("x" * 400, page, mime="image/png"))
    assert request._name.endswith(".png")
    assert len(request._name.encode()) <= 255

def test_a_partial_file_from_another_download_counts_as_taken(setup):
    profile, manager, folder, controller, page, added = setup
    folder.mkdir()
    (folder / "big.iso.download").write_text("partial", encoding="utf-8")
    request = ask(profile, FakeRequest("big.iso", page))
    assert request._name == "big (1).iso"

def test_two_downloads_of_the_same_name_at_once_get_different_names(setup):
    profile, manager, folder, controller, page, added = setup
    first = ask(profile, FakeRequest("report.pdf", page))
    second = ask(profile, FakeRequest("report.pdf", page))
    third = ask(profile, FakeRequest("report.pdf", page))
    assert [first._name, second._name, third._name] == ["report.pdf", "report (1).pdf", "report (2).pdf"]

def test_a_name_is_free_again_when_its_download_was_cancelled(setup):
    profile, manager, folder, controller, page, added = setup
    first = ask(profile, FakeRequest("report.pdf", page))
    added[0][0].cancel()
    assert first.cancelled == 1
    second = ask(profile, FakeRequest("report.pdf", page))
    assert second._name == "report.pdf"
    assert controller.active_items == [added[1][0]]

def test_a_finished_download_leaves_the_active_list(setup):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("report.pdf", page))
    request.stateChanged.emit(_State.DownloadCompleted)
    assert controller.active_items == []

def test_a_hostile_name_stays_inside_the_folder(setup):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("../../outside.bin", page))
    assert request._name == "outside.bin"
    assert added[0][0].path.parent == folder

@pytest.mark.parametrize(
    "offered, expected",
    [
        ("a/b/c.txt", "c.txt"),
        ("/etc/passwd", "passwd"),
        ("x/..", "download"),
        ("folder/", "download"),
        ("a\\b.txt", "a_b.txt"),
    ],
)
def test_only_the_last_part_of_an_offered_name_is_used(setup, offered, expected):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("ignored.bin", page, suggested=offered))
    assert request._name == expected

def test_the_name_the_site_offered_is_used_not_the_one_chromium_already_numbered(setup):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("report (2).bin", page, suggested="report.bin"))
    assert request._name == "report.bin"
    assert added[0][0].path == folder / "report.bin"

def test_the_numbered_name_is_used_when_the_site_offered_none(setup):
    profile, manager, folder, controller, page, added = setup
    request = ask(profile, FakeRequest("fallback.bin", page, suggested=""))
    assert request._name == "fallback.bin"

def test_the_folder_is_asked_for_on_every_request(app, tmp_path):
    profile, manager = FakeProfile(), FakeManager()
    folders = [tmp_path / "one", tmp_path / "two"]
    controller = DownloadController(profile, manager, lambda: folders.pop(0))
    page = manager.own(object())
    first = ask(profile, FakeRequest("a.bin", page))
    second = ask(profile, FakeRequest("a.bin", page))
    assert first.directory == str(tmp_path / "one")
    assert second.directory == str(tmp_path / "two")
    assert second._name == "a.bin"
    controller.deleteLater()

def test_a_missing_folder_is_created_together_with_its_parents(app, tmp_path):
    profile, manager = FakeProfile(), FakeManager()
    folder = tmp_path / "one" / "two" / "Downloads"
    controller = DownloadController(profile, manager, lambda: folder)
    page = manager.own(object())
    request = ask(profile, FakeRequest("a.bin", page))
    assert request.accepted
    assert folder.is_dir()
    controller.deleteLater()

def test_a_folder_that_cannot_be_created_fails_visibly(app, tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("file", encoding="utf-8")
    profile, manager = FakeProfile(), FakeManager()
    controller = DownloadController(profile, manager, lambda: blocker / "inside")
    added = record(controller.item_added)
    page = manager.own(object())
    request = ask(profile, FakeRequest("a.bin", page))
    assert not request.accepted
    item = added[0][0]
    assert item.state is DownloadState.FAILED
    assert "inside" in item.failure
    assert controller.active_items == []
    controller.deleteLater()

def test_a_folder_without_write_permission_fails_visibly(setup, monkeypatch):
    profile, manager, folder, controller, page, added = setup
    monkeypatch.setattr(os, "access", lambda path, mode: False)
    request = ask(profile, FakeRequest("a.bin", page))
    assert not request.accepted
    assert added[0][0].state is DownloadState.FAILED
    assert "Downloads" in added[0][0].failure

def test_cancel_all_cancels_only_what_is_active(setup):
    profile, manager, folder, controller, page, added = setup
    first = ask(profile, FakeRequest("a.bin", page))
    second = ask(profile, FakeRequest("b.bin", page))
    first.stateChanged.emit(_State.DownloadCompleted)
    controller.cancel_all()
    assert first.cancelled == 0
    assert second.cancelled == 1
    assert controller.active_items == []

def test_a_blank_child_page_is_closed_after_its_download_starts(setup):
    profile, manager, folder, controller, page, added = setup
    manager.blank.add(1)
    ask(profile, FakeRequest("a.bin", page))
    assert manager.closed == []
    QTest.qWait(50)
    assert manager.closed == [1]

def test_a_page_that_is_not_blank_stays_open(setup):
    profile, manager, folder, controller, page, added = setup
    ask(profile, FakeRequest("a.bin", page))
    QTest.qWait(50)
    assert manager.closed == []

def test_a_blank_page_that_got_content_meanwhile_stays_open(setup):
    profile, manager, folder, controller, page, added = setup
    manager.blank.add(1)
    ask(profile, FakeRequest("a.bin", page))
    manager.blank.discard(1)
    QTest.qWait(50)
    assert manager.closed == []
