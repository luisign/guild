from __future__ import annotations
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")
pytest.importorskip("PySide6.QtPdf")

from pathlib import Path
from PySide6.QtCore import QByteArray, QObject, QTimer, QUrl, Signal
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QPageLayout, QPageRanges, QPageSize, QPainter, QPdfWriter
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineSettings
from shiboken6 import delete as delete_qobject
from guild.core import printing
from guild.core.downloads import DownloadState
from guild.core.printing import (
    BACKGROUNDS,
    MAX_PAGE,
    PrintController,
    PrintJob,
    PrintOptions,
    available_printers,
    page_layout,
    page_ranges,
    parse_ranges,
    pdf_page_count,
    restore_script,
    suggested_name,
    zoom_script,
)
from guild.i18n import tr
from guild.ui.browser_page import BrowserPage
from guild.ui.browser_profile import create_private_profile
from guild.ui.download_toast import status_text
from guild.ui.web_view import GuildWebView
from tests.helpers import make_page, run_js, wait_until

MM = QPageLayout.Unit.Millimeter

SECTIONS = "".join(f"<div style='height:300px;background:#cde;margin-bottom:8px'>Secao {i}</div>" for i in range(1, 13))
TALL = f"<h1>Relatorio</h1>{SECTIONS}"
TARGET = "<p id='alvo' style='font-size:40px;margin:0'>Alvo</p>"
RED = "<div style='height:300px;background:#ff0000'></div>"

def read_pdf(path: Path):
    document = QPdfDocument()
    assert document.load(str(path)) == QPdfDocument.Error.None_
    return document

def text_width(document) -> float:
    return document.getAllText(0).boundingRectangle().width()

def has_red(document) -> bool:
    size = document.pagePointSize(0).toSize()
    image = document.render(0, size)
    for y in range(0, size.height(), 4):
        for x in range(0, size.width(), 4):
            color = image.pixelColor(x, y)
            if color.alpha() > 200 and color.red() > 200 and color.green() < 60 and color.blue() < 60:
                return True
    return False

def make_pdf(pages: int) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(buffer)
    painter = QPainter(writer)
    for number in range(pages):
        if number:
            writer.newPage()
        painter.drawText(200, 400, f"pagina {number + 1}")
    painter.end()
    buffer.close()
    return bytes(buffer.data())

def approx(value: float, expected: float, tolerance: float = 3.0) -> bool:
    return abs(value - expected) <= tolerance

@pytest.fixture
def folder(tmp_path):
    return tmp_path / "Baixados"

@pytest.fixture
def engine(app):
    state = {"views": [], "profiles": []}

    def make(url: str):
        profile = create_private_profile()
        view = GuildWebView()
        page = BrowserPage(profile, view)
        view.setPage(page)
        view.resize(900, 700)
        view.show()
        loaded = []
        view.loadFinished.connect(loaded.append)
        view.load(QUrl(url))
        assert wait_until(lambda: loaded)
        QTest.qWait(300)
        state["views"].append(view)
        state["profiles"].append(profile)
        return view

    yield make
    for view in state["views"]:
        view.close()
        delete_qobject(view)
    QTest.qWait(150)
    for profile in state["profiles"]:
        delete_qobject(profile)

@pytest.fixture
def controller(app, folder):
    value = PrintController(lambda: folder)
    value.jobs = []
    value.job_added.connect(value.jobs.append)
    yield value
    value.deleteLater()

def run_job(controller, view, options, timeout=40000):
    job = controller.start(view, options)
    assert job is not None
    assert wait_until(lambda: not job.active, timeout)
    return job

class FakeSettings:
    def __init__(self, value: bool = True):
        self.value = value
        self.history: list[bool] = []

    def testAttribute(self, attribute):
        return self.value

    def setAttribute(self, attribute, value):
        self.value = value
        self.history.append(value)

class FakePage:
    def __init__(self, previous_zoom: str | None = ""):
        self._settings = FakeSettings()
        self.previous_zoom = previous_zoom
        self.scripts: list[str] = []
        self.pdf_calls: list[tuple] = []
        self.pdf_answer: bytes | None = b"%PDF-1.4 fake"
        self.answers = True

    def settings(self):
        return self._settings

    def runJavaScript(self, script, callback=None):
        self.scripts.append(script)
        if callback is not None:
            value = self.previous_zoom if script.startswith("(function") else 0
            QTimer.singleShot(0, lambda: callback(value))

    def printToPdf(self, callback, layout, ranges=None):
        self.pdf_calls.append((layout, ranges))
        if not self.answers:
            return
        data = None if self.pdf_answer is None else QByteArray(self.pdf_answer)
        QTimer.singleShot(0, lambda: callback(data))

class FakeView(QObject):
    printFinished = Signal(bool)

    def __init__(self, title="Titulo", url="https://exemplo.org/a", page=None):
        super().__init__()
        self._title = title
        self._url = QUrl(url)
        self._page = page or FakePage()
        self.printed: list = []
        self.results: list[bool] = []

    def title(self):
        return self._title

    def url(self):
        return self._url

    def page(self):
        return self._page

    def print(self, printer):
        self.printed.append(printer)
        ok = self.results.pop(0) if self.results else True
        QTimer.singleShot(0, lambda: self.printFinished.emit(ok))

class FakeInfo:
    def __init__(self, null: bool = False):
        self._null = null

    def isNull(self):
        return self._null

class FakePrinter:
    instances: list["FakePrinter"] = []
    accepts_layout = True
    multiple_copies = False

    def __init__(self, info, mode):
        self.info = info
        self.mode = mode
        self.layout = None
        self.ranges = None
        self.copies = 1
        FakePrinter.instances.append(self)

    def setPageLayout(self, layout):
        self.layout = layout
        return FakePrinter.accepts_layout

    def setPageRanges(self, ranges):
        self.ranges = ranges

    def supportsMultipleCopies(self):
        return FakePrinter.multiple_copies

    def setCopyCount(self, count):
        self.copies = count

@pytest.fixture
def fake_printers(monkeypatch):
    FakePrinter.instances = []
    FakePrinter.accepts_layout = True
    FakePrinter.multiple_copies = False
    info = FakeInfo()

    class Lookup:
        @staticmethod
        def printerInfo(name):
            return info

        @staticmethod
        def availablePrinterNames():
            return ["Sala"]

    monkeypatch.setattr(printing, "QPrinterInfo", Lookup)
    monkeypatch.setattr(printing, "QPrinter", FakePrinter)
    return Lookup

@pytest.mark.parametrize(
    "text, expected",
    [
        ("", ()),
        ("   ", ()),
        ("3", ((3, 3),)),
        (" 7 ", ((7, 7),)),
        ("1-3", ((1, 3),)),
        ("1 - 3", ((1, 3),)),
        ("2-2", ((2, 2),)),
        ("1-3, 5", ((1, 3), (5, 5))),
        ("1,3,5", ((1, 1), (3, 3), (5, 5))),
        ("4-", ((4, MAX_PAGE),)),
        ("-4", ((1, 4),)),
        ("1-2,4-", ((1, 2), (4, MAX_PAGE))),
        ("999999", ((999999, 999999),)),
    ],
)
def test_page_ranges_that_are_accepted(text, expected):
    assert parse_ranges(text) == expected

@pytest.mark.parametrize(
    "text",
    ["x", "0", "-", "1,,2", "1,", ",1", "3-2", "1-a", "a-2", "0-3", "1 2", "1;2", "1..3", "-0", "1--3", "9999999", "１２", "1-2-3", "--"],
)
def test_page_ranges_that_are_rejected(text):
    assert parse_ranges(text) is None

@pytest.mark.parametrize(
    "paper, width, height",
    [("a4", 210, 297), ("a3", 297, 420), ("a5", 148, 210), ("letter", 215.9, 279.4), ("legal", 215.9, 355.6)],
)
def test_every_paper_has_its_size(paper, width, height):
    layout = page_layout(PrintOptions(paper=paper))
    size = layout.pageSize().size(QPageSize.Unit.Millimeter)
    assert approx(size.width(), width, 0.6) and approx(size.height(), height, 0.6)

def test_the_layout_follows_orientation_and_margins():
    portrait = page_layout(PrintOptions())
    landscape = page_layout(PrintOptions(orientation="landscape"))
    assert portrait.orientation() == QPageLayout.Orientation.Portrait
    assert landscape.orientation() == QPageLayout.Orientation.Landscape
    assert landscape.fullRect(MM).width() > landscape.fullRect(MM).height()
    for name, expected in (("default", 10.0), ("minimal", 5.0), ("none", 0.0)):
        margins = page_layout(PrintOptions(margins=name)).margins(MM)
        assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (expected,) * 4

def test_page_ranges_become_a_qt_selection():
    assert page_ranges(((1, 2), (4, 4))).toString() == "1-2,4"
    assert page_ranges(()).isEmpty()

def test_options_have_safe_defaults():
    options = PrintOptions()
    assert options.printer is None
    assert (options.paper, options.orientation, options.margins, options.scale) == ("a4", "portrait", "default", "auto")
    assert options.backgrounds is True and options.ranges == () and options.copies == 1

@pytest.mark.parametrize("pages", [1, 2, 5])
def test_the_page_count_of_a_pdf_is_read(app, pages):
    assert pdf_page_count(make_pdf(pages)) == pages

@pytest.mark.parametrize("data", [b"", b"nao e um pdf", b"%PDF-1.4 truncado"])
def test_a_broken_pdf_has_no_page_count(app, data):
    assert pdf_page_count(data) is None

def test_options_cannot_be_changed_after_creation():
    with pytest.raises(Exception):
        PrintOptions().paper = "a3"

@pytest.mark.parametrize(
    "title, url, expected",
    [
        ("Notícias de hoje", "https://exemplo.org/a", "Notícias de hoje.pdf"),
        ("", "https://www.exemplo.org/a", "www.exemplo.org.pdf"),
        ("https://exemplo.org/a", "https://exemplo.org/a", "exemplo.org.pdf"),
        ("   ", "file:///tmp/a.html", "Página.pdf"),
        ("", "about:blank", "Página.pdf"),
        ("a/b\\c", "https://exemplo.org", "a_b_c.pdf"),
        ("relatorio.pdf", "https://exemplo.org", "relatorio.pdf"),
        ("RELATORIO.PDF", "https://exemplo.org", "RELATORIO.PDF"),
        ("relatorio.pdf.txt", "https://exemplo.org", "relatorio.pdf.txt.pdf"),
    ],
)
def test_the_pdf_name_comes_from_the_title_or_the_site(title, url, expected):
    assert suggested_name(title, url) == expected

def test_the_pdf_name_is_never_too_long():
    name = suggested_name("ã" * 300, "https://exemplo.org")
    assert len(name.encode()) <= 255 and name.endswith(".pdf")

def test_the_pdf_name_follows_the_language():
    from guild import i18n

    i18n.set_language("en")
    assert suggested_name("", "about:blank") == "Page.pdf"

def test_the_scale_script_keeps_the_old_value_and_the_restore_script_puts_it_back():
    script = zoom_script(0.75)
    assert '"0.75"' in script and "return p" in script
    assert restore_script("") == 'document.documentElement.style.zoom="";0'
    assert restore_script('0.9"; alert(1); "') == 'document.documentElement.style.zoom="0.9\\"; alert(1); \\"";0'

def test_listing_printers_never_fails_without_cups(app):
    names = available_printers()
    assert isinstance(names, list) and all(isinstance(name, str) for name in names)

def test_a_job_starts_active_and_cannot_be_cancelled(app, tmp_path):
    job = PrintJob("a.pdf", tmp_path, "Gerando o PDF…")
    assert job.active and not job.cancellable and job.progress is None
    assert status_text(job) == "Gerando o PDF…"
    job.cancel()
    assert job.active

def test_a_job_that_completes_reports_its_size_and_note(app, tmp_path):
    job = PrintJob("a.pdf", tmp_path, "Gerando o PDF…")
    changes = []
    job.changed.connect(lambda: changes.append(1))
    job.complete(2048)
    assert job.state is DownloadState.DONE and job.total == job.received == 2048
    assert status_text(job) == "Concluído · 2,0 kB · em " + tmp_path.name
    assert len(changes) == 1

def test_a_job_with_a_final_note_shows_it(app, tmp_path):
    job = PrintJob("Pagina", Path(), "Enviando…")
    job.complete(0, "Enviado para Sala")
    assert status_text(job) == "Enviado para Sala"

def test_a_failed_job_shows_the_reason(app, tmp_path):
    job = PrintJob("a.pdf", tmp_path, "Gerando o PDF…")
    job.fail("sem espaço")
    assert job.state is DownloadState.FAILED
    assert status_text(job) == "Falhou: sem espaço"

def test_a_job_ends_only_once(app, tmp_path):
    job = PrintJob("a.pdf", tmp_path)
    job.complete(10)
    job.fail("tarde demais")
    assert job.state is DownloadState.DONE and job.failure == ""
    other = PrintJob("b.pdf", tmp_path)
    other.fail("erro")
    other.complete(10)
    assert other.state is DownloadState.FAILED and other.failure == "erro"

def test_renaming_a_job_announces_the_change_once(app, tmp_path):
    job = PrintJob("a.pdf", tmp_path)
    changes = []
    job.changed.connect(lambda: changes.append(job.name))
    job.rename("a.pdf")
    job.rename("a (1).pdf")
    assert changes == ["a (1).pdf"] and job.path == tmp_path / "a (1).pdf"

def test_a_pdf_is_written_to_the_downloads_folder(controller, folder, fake_printers):
    view = FakeView(title="Minha página")
    job = run_job(controller, view, PrintOptions())
    assert job.state is DownloadState.DONE
    assert (folder / "Minha página.pdf").read_bytes() == b"%PDF-1.4 fake"
    assert job.total == len(b"%PDF-1.4 fake")
    assert controller.jobs == [job] and not controller.busy(view)

def test_the_folder_is_created_when_missing(controller, folder):
    assert not folder.exists()
    run_job(controller, FakeView(), PrintOptions())
    assert folder.is_dir()

def test_an_existing_file_is_never_overwritten(controller, folder):
    folder.mkdir()
    (folder / "Titulo.pdf").write_bytes(b"antigo")
    (folder / "Titulo (1).pdf").write_bytes(b"antigo")
    job = run_job(controller, FakeView(), PrintOptions())
    assert job.name == "Titulo (2).pdf"
    assert (folder / "Titulo.pdf").read_bytes() == b"antigo"
    assert (folder / "Titulo (2).pdf").read_bytes() == b"%PDF-1.4 fake"

def test_a_file_that_appears_while_generating_is_not_overwritten(controller, folder):
    view = FakeView()
    page = view.page()
    page.answers = False
    job = controller.start(view, PrintOptions())
    folder.mkdir(exist_ok=True)
    (folder / "Titulo.pdf").write_bytes(b"chegou antes")
    assert wait_until(lambda: len(page.pdf_calls) == 1)
    controller._on_pdf_data(controller._runs[view], QByteArray(b"%PDF-novo"))
    assert job.state is DownloadState.DONE
    assert (folder / "Titulo.pdf").read_bytes() == b"chegou antes"
    assert job.name == "Titulo (1).pdf" and (folder / "Titulo (1).pdf").read_bytes() == b"%PDF-novo"

def test_two_pdfs_started_together_get_different_names(controller, folder):
    first, second = FakeView(), FakeView()
    one = controller.start(first, PrintOptions())
    two = controller.start(second, PrintOptions())
    assert {one.name, two.name} == {"Titulo.pdf", "Titulo (1).pdf"}
    assert wait_until(lambda: not one.active and not two.active)
    assert sorted(path.name for path in folder.iterdir()) == ["Titulo (1).pdf", "Titulo.pdf"]

def test_a_page_already_printing_refuses_a_second_job(controller):
    view = FakeView()
    view.page().answers = False
    first = controller.start(view, PrintOptions())
    assert controller.busy(view)
    assert controller.start(view, PrintOptions()) is None
    assert controller.active_jobs == [first]

def test_the_toast_hears_about_every_job(controller):
    run_job(controller, FakeView(), PrintOptions())
    run_job(controller, FakeView(url="https://outro.org"), PrintOptions())
    assert len(controller.jobs) == 2

def test_an_empty_answer_from_the_engine_fails_the_job(controller, folder):
    view = FakeView()
    view.page().pdf_answer = None
    job = run_job(controller, view, PrintOptions())
    assert job.state is DownloadState.FAILED
    assert job.failure == tr("print.fail.pdf")
    assert not list(folder.iterdir())

def test_an_empty_byte_array_also_fails_the_job(controller):
    view = FakeView()
    view.page().pdf_answer = b""
    job = run_job(controller, view, PrintOptions())
    assert job.failure == tr("print.fail.pdf")

def test_a_folder_the_user_cannot_write_to_fails_even_if_it_exists(controller, folder, monkeypatch):
    folder.mkdir(parents=True)
    monkeypatch.setattr(printing.os, "access", lambda *_args: False)
    view = FakeView()
    job = run_job(controller, view, PrintOptions())
    assert job.state is DownloadState.FAILED
    assert job.failure == tr("download.folder_unavailable", folder=folder.name)
    assert view.page().pdf_calls == []

def test_the_copies_limit_is_ninety_nine():
    assert printing.MAX_COPIES == 99

def test_an_unwritable_folder_fails_without_calling_the_engine(controller, tmp_path):
    blocker = tmp_path / "arquivo"
    blocker.write_text("x")
    controller._folder = lambda: blocker / "sub"
    view = FakeView()
    job = controller.start(view, PrintOptions())
    assert job.state is DownloadState.FAILED
    assert job.failure == tr("download.folder_unavailable", folder="sub")
    assert view.page().pdf_calls == [] and not controller.busy(view)
    assert controller.jobs == [job]

def test_a_write_error_fails_the_job(controller, monkeypatch):
    def refuse(*args, **kwargs):
        raise OSError("disco cheio")

    monkeypatch.setattr(printing, "open", refuse, raising=False)
    job = run_job(controller, FakeView(), PrintOptions())
    assert job.state is DownloadState.FAILED
    assert job.failure == tr("download.fail.file_failed")

def test_the_engine_receives_the_layout_and_the_pages(controller):
    view = FakeView()
    options = PrintOptions(paper="letter", orientation="landscape", margins="none", ranges=((2, 3), (5, 5)))
    run_job(controller, view, options)
    assert len(view.page().pdf_calls) == 2
    assert view.page().pdf_calls[0][1] is None
    layout, ranges = view.page().pdf_calls[-1]
    assert layout.orientation() == QPageLayout.Orientation.Landscape
    assert layout.margins(MM).left() == 0
    assert ranges.toString() == "2-3,5"

def test_without_a_selection_the_engine_prints_everything(controller):
    view = FakeView()
    run_job(controller, view, PrintOptions())
    assert view.page().pdf_calls[0][1] is None

def test_backgrounds_follow_the_option_and_are_restored(controller):
    view = FakeView()
    page = view.page()
    page._settings.value = True
    run_job(controller, view, PrintOptions(backgrounds=False))
    assert page._settings.history == [False, True] and page._settings.value is True

def test_a_page_that_had_backgrounds_off_keeps_them_off(controller):
    view = FakeView()
    page = view.page()
    page._settings.value = False
    run_job(controller, view, PrintOptions(backgrounds=True))
    assert page._settings.history == [True, False] and page._settings.value is False

def test_the_default_scale_does_not_touch_the_page(controller):
    view = FakeView()
    run_job(controller, view, PrintOptions(scale="auto"))
    assert view.page().scripts == [printing.SETTLE_SCRIPT]

@pytest.mark.parametrize("scale, factor", [("50", "0.5"), ("75", "0.75"), ("125", "1.25"), ("150", "1.5")])
def test_a_scale_is_applied_and_undone_around_the_print(controller, scale, factor):
    view = FakeView()
    page = view.page()
    page.previous_zoom = "0.9"
    run_job(controller, view, PrintOptions(scale=scale))
    assert len(page.scripts) == 2
    assert f'"{factor}"' in page.scripts[0]
    assert page.scripts[1] == restore_script("0.9")
    assert len(page.pdf_calls) == 1

def test_a_page_that_refuses_the_script_is_still_printed_and_not_touched_again(controller):
    view = FakeView()
    page = view.page()
    page.previous_zoom = None
    job = run_job(controller, view, PrintOptions(scale="75"))
    assert job.state is DownloadState.DONE and len(page.scripts) == 1

def test_a_timeout_fails_the_job_and_restores_the_page(controller, monkeypatch):
    monkeypatch.setattr(printing, "JOB_TIMEOUT_MS", 120)
    view = FakeView()
    page = view.page()
    page.answers = False
    page._settings.value = True
    job = run_job(controller, view, PrintOptions(backgrounds=False, scale="75"))
    assert job.state is DownloadState.FAILED and job.failure == tr("download.fail.timeout")
    assert page._settings.value is True
    assert page.scripts[-1] == restore_script("")
    assert not controller.busy(view)

def test_an_answer_that_arrives_after_the_timeout_is_ignored(controller, monkeypatch, folder):
    monkeypatch.setattr(printing, "JOB_TIMEOUT_MS", 100)
    view = FakeView()
    page = view.page()
    page.answers = False
    job = run_job(controller, view, PrintOptions())
    controller._on_pdf_data(printing._Run(job, view, PrintOptions(), folder / "x.pdf"), QByteArray(b"%PDF"))
    assert not folder.exists() or not list(folder.iterdir())

def test_closing_the_page_fails_the_job(controller):
    view = FakeView()
    view.page().answers = False
    job = controller.start(view, PrintOptions())
    delete_qobject(view)
    assert wait_until(lambda: not job.active)
    assert job.failure == tr("print.fail.closed")
    assert controller.active_jobs == []

def test_cancel_all_fails_every_job(controller):
    views = [FakeView(), FakeView(url="https://b.org")]
    for view in views:
        view.page().answers = False
    jobs = [controller.start(view, PrintOptions()) for view in views]
    controller.cancel_all()
    assert all(job.failure == tr("print.fail.closed") for job in jobs)
    assert controller.active_jobs == []

def test_a_late_script_answer_after_the_end_does_nothing(controller):
    view = FakeView()
    page = view.page()
    job = controller.start(view, PrintOptions(scale="75"))
    controller.cancel_all()
    QTest.qWait(100)
    assert job.failure == tr("print.fail.closed") and page.pdf_calls == []

def test_printing_sends_the_job_to_the_chosen_printer(controller, fake_printers):
    view = FakeView(title="Contas")
    view.page().pdf_answer = make_pdf(4)
    options = PrintOptions(printer="Sala", paper="a3", orientation="landscape", margins="minimal", ranges=((1, 2),))
    job = run_job(controller, view, options)
    printer = FakePrinter.instances[0]
    assert job.state is DownloadState.DONE
    assert status_text(job) == tr("print.sent", printer="Sala")
    assert job.name == "Contas" and view.printed == [printer]
    assert printer.layout.orientation() == QPageLayout.Orientation.Landscape
    assert printer.layout.margins(MM).left() == 5
    assert printer.ranges.toString() == "1-2"
    assert printer.mode == printing.HIGH_RESOLUTION
    assert len(view.page().pdf_calls) == 1

def test_a_printer_job_without_a_title_is_named_after_the_site(controller, fake_printers):
    job = run_job(controller, FakeView(title="", url="https://www.exemplo.org/x"), PrintOptions(printer="Sala"))
    assert job.name == "www.exemplo.org"

def test_a_printer_job_leaves_no_file_behind(controller, fake_printers, folder):
    run_job(controller, FakeView(), PrintOptions(printer="Sala"))
    assert not folder.exists()

def test_a_printer_that_supports_copies_gets_them_in_one_job(controller, fake_printers):
    FakePrinter.multiple_copies = True
    view = FakeView()
    run_job(controller, view, PrintOptions(printer="Sala", copies=3))
    assert len(FakePrinter.instances) == 1 and FakePrinter.instances[0].copies == 3
    assert len(view.printed) == 1

def test_a_printer_without_copies_gets_one_job_per_copy(controller, fake_printers):
    view = FakeView()
    job = run_job(controller, view, PrintOptions(printer="Sala", copies=3))
    assert job.state is DownloadState.DONE
    assert len(view.printed) == 3 and len(FakePrinter.instances) == 3
    assert all(printer.copies == 1 for printer in FakePrinter.instances)

def test_a_single_copy_never_sets_the_copy_count(controller, fake_printers):
    FakePrinter.multiple_copies = True
    run_job(controller, FakeView(), PrintOptions(printer="Sala", copies=1))
    assert FakePrinter.instances[0].copies == 1

def test_a_refused_print_fails_the_job_and_stops_the_copies(controller, fake_printers):
    view = FakeView()
    view.results = [True, False, True]
    job = run_job(controller, view, PrintOptions(printer="Sala", copies=3))
    assert job.failure == tr("print.fail.printer")
    assert len(view.printed) == 2

def test_a_printer_that_disappeared_fails_the_job(controller, fake_printers, monkeypatch):
    class Gone:
        @staticmethod
        def printerInfo(name):
            return FakeInfo(null=True)

    monkeypatch.setattr(printing, "QPrinterInfo", Gone)
    view = FakeView()
    job = run_job(controller, view, PrintOptions(printer="Sala"))
    assert job.failure == tr("print.fail.printer_missing") and view.printed == []

def test_a_paper_the_printer_refuses_fails_the_job(controller, fake_printers):
    FakePrinter.accepts_layout = False
    view = FakeView()
    job = run_job(controller, view, PrintOptions(printer="Sala"))
    assert job.failure == tr("print.fail.printer_missing") and view.printed == []

def test_a_range_wholly_outside_the_document_fails_before_anything_is_printed(controller, folder):
    view = FakeView()
    view.page().pdf_answer = make_pdf(3)
    job = run_job(controller, view, PrintOptions(ranges=((4, 6),)))
    assert job.state is DownloadState.FAILED and job.failure == tr("print.fail.range", pages=3)
    assert len(view.page().pdf_calls) == 1 and list(folder.iterdir()) == []

def test_a_range_wholly_outside_the_document_is_also_refused_for_printers(controller, fake_printers):
    view = FakeView()
    view.page().pdf_answer = make_pdf(2)
    job = run_job(controller, view, PrintOptions(printer="Sala", ranges=((3, 3),)))
    assert job.failure == tr("print.fail.range", pages=2)
    assert view.printed == [] and FakePrinter.instances == []

@pytest.mark.parametrize("ranges", [((3, 3),), ((2, 99),), ((1, 1), (50, 60)), ((3, 10), (1, 1))])
def test_a_range_that_touches_the_document_goes_on(controller, folder, ranges):
    view = FakeView()
    view.page().pdf_answer = make_pdf(3)
    job = controller.start(view, PrintOptions(ranges=ranges))
    assert wait_until(lambda: len(view.page().pdf_calls) == 2)
    assert wait_until(lambda: not job.active)
    assert job.state is DownloadState.DONE

def test_a_page_count_that_cannot_be_read_does_not_block_the_print(controller):
    view = FakeView()
    view.page().pdf_answer = b"%PDF-1.4 fake"
    job = run_job(controller, view, PrintOptions(ranges=((9, 9),)))
    assert job.state is DownloadState.DONE and len(view.page().pdf_calls) == 2

def test_an_empty_count_answer_does_not_block_the_print(controller):
    view = FakeView()
    view.page().pdf_answer = None
    job = run_job(controller, view, PrintOptions(ranges=((9, 9),)))
    assert job.failure == tr("print.fail.pdf") and len(view.page().pdf_calls) == 2

def test_the_count_is_made_with_the_chosen_paper(controller):
    view = FakeView()
    view.page().pdf_answer = make_pdf(2)
    run_job(controller, view, PrintOptions(paper="a3", ranges=((1, 1),)))
    first_layout = view.page().pdf_calls[0][0]
    assert first_layout.pageSize().id() == QPageSize.PageSizeId.A3

def test_a_job_closed_while_counting_ends_quietly(controller):
    view = FakeView()
    page = view.page()
    page.answers = False
    job = controller.start(view, PrintOptions(ranges=((1, 1),)))
    assert wait_until(lambda: len(page.pdf_calls) == 1)
    controller.cancel_all()
    controller._on_counted(printing._Run(job, view, PrintOptions(ranges=((1, 1),))), QByteArray(make_pdf(1)))
    assert job.failure == tr("print.fail.closed") and len(page.pdf_calls) == 1

def test_a_printer_job_restores_the_page_too(controller, fake_printers):
    view = FakeView()
    page = view.page()
    page.previous_zoom = ""
    run_job(controller, view, PrintOptions(printer="Sala", scale="125", backgrounds=False))
    assert page._settings.history == [False, True]
    assert len(page.scripts) == 2 and page.scripts[1] == restore_script("")

def test_an_unrelated_print_signal_after_the_end_is_ignored(controller, fake_printers):
    view = FakeView()
    job = run_job(controller, view, PrintOptions(printer="Sala"))
    view.printFinished.emit(False)
    QTest.qWait(50)
    assert job.state is DownloadState.DONE

def test_the_real_engine_creates_a_pdf_with_the_page_text(engine, controller, folder, tmp_path):
    view = engine(make_page(tmp_path, "relatorio.html", "Relatório", TALL))
    job = run_job(controller, view, PrintOptions())
    path = job.path
    assert job.state is DownloadState.DONE and job.total == path.stat().st_size > 1000
    assert path.parent == folder and path.suffix == ".pdf"
    document = read_pdf(path)
    assert "Relatorio" in document.getAllText(0).text()
    assert document.pageCount() >= 3

@pytest.mark.parametrize(
    "paper, width, height",
    [("a4", 595, 842), ("a3", 842, 1191), ("a5", 420, 595), ("letter", 612, 792), ("legal", 612, 1008)],
)
def test_the_real_engine_uses_the_chosen_paper(engine, controller, folder, tmp_path, paper, width, height):
    view = engine(make_page(tmp_path, "a.html", "Papel", TALL))
    run_job(controller, view, PrintOptions(paper=paper))
    size = read_pdf(next(folder.iterdir())).pagePointSize(0)
    assert approx(size.width(), width) and approx(size.height(), height)

def test_the_real_engine_turns_the_page_sideways(engine, controller, folder, tmp_path):
    view = engine(make_page(tmp_path, "a.html", "Lado", TALL))
    run_job(controller, view, PrintOptions(orientation="landscape"))
    size = read_pdf(folder / "Lado.pdf").pagePointSize(0)
    assert approx(size.width(), 842) and approx(size.height(), 595)

def test_the_real_engine_counts_pages_by_orientation_and_margins(engine, controller, folder, tmp_path):
    view = engine(make_page(tmp_path, "a.html", "Contagem", TALL))
    counts = {}
    for name, options in (
        ("retrato", PrintOptions()),
        ("paisagem", PrintOptions(orientation="landscape")),
        ("sem margens", PrintOptions(margins="none")),
        ("largas", PrintOptions(margins="default", paper="a5")),
    ):
        job = run_job(controller, view, options)
        counts[name] = read_pdf(job.path).pageCount()
    assert counts["paisagem"] > counts["retrato"]
    assert counts["sem margens"] <= counts["retrato"]
    assert counts["largas"] > counts["retrato"]

@pytest.mark.parametrize(
    "ranges, expected",
    [(((2, 2),), 1), (((1, 2),), 2), (((1, 1), (3, 3)), 2), (((2, 99),), None), (((1, 1), (90, 99)), 1)],
)
def test_the_real_engine_prints_only_the_chosen_pages(engine, controller, folder, tmp_path, ranges, expected):
    view = engine(make_page(tmp_path, "a.html", "Intervalo", TALL))
    total = read_pdf(run_job(controller, view, PrintOptions()).path).pageCount()
    job = run_job(controller, view, PrintOptions(ranges=ranges))
    pages = read_pdf(job.path).pageCount()
    assert pages == (total - 1 if expected is None else expected)

def test_the_real_engine_refuses_a_range_outside_the_document(engine, controller, folder, tmp_path):
    view = engine(make_page(tmp_path, "a.html", "Fora", TALL))
    total = read_pdf(run_job(controller, view, PrintOptions()).path).pageCount()
    job = run_job(controller, view, PrintOptions(ranges=((total + 1, total + 5),)))
    assert job.state is DownloadState.FAILED
    assert job.failure == tr("print.fail.range", pages=total)
    assert len(list(folder.iterdir())) == 1

def test_the_real_engine_scales_the_content(engine, controller, folder, tmp_path):
    view = engine(make_page(tmp_path, "a.html", "Escala", TARGET))
    widths = {}
    for scale in ("50", "auto", "150"):
        job = run_job(controller, view, PrintOptions(scale=scale))
        widths[scale] = text_width(read_pdf(job.path))
    assert approx(widths["50"] / widths["auto"], 0.5, 0.06)
    assert approx(widths["150"] / widths["auto"], 1.5, 0.08)

def test_the_real_engine_gives_the_page_its_own_zoom_back(engine, controller, tmp_path):
    view = engine(make_page(tmp_path, "a.html", "Zoom", TARGET))
    run_js(view.page(), "document.documentElement.style.zoom = '0.9'")
    run_job(controller, view, PrintOptions(scale="150"))
    assert run_js(view.page(), "document.documentElement.style.zoom") == "0.9"
    run_js(view.page(), "document.documentElement.style.zoom = ''")
    run_job(controller, view, PrintOptions(scale="75"))
    assert run_js(view.page(), "document.documentElement.style.zoom") == ""

def test_the_real_engine_ignores_the_browser_zoom(engine, controller, tmp_path):
    view = engine(make_page(tmp_path, "a.html", "Zoom", TARGET))
    normal = text_width(read_pdf(run_job(controller, view, PrintOptions()).path))
    view.page().setZoomFactor(2.0)
    zoomed = text_width(read_pdf(run_job(controller, view, PrintOptions()).path))
    assert approx(zoomed, normal, 1.0)

def test_the_real_engine_prints_or_drops_backgrounds(engine, controller, tmp_path):
    view = engine(make_page(tmp_path, "a.html", "Fundo", RED))
    assert has_red(read_pdf(run_job(controller, view, PrintOptions(backgrounds=True, margins="none")).path))
    assert not has_red(read_pdf(run_job(controller, view, PrintOptions(backgrounds=False, margins="none")).path))

def test_the_real_engine_restores_the_background_setting(engine, controller, tmp_path):
    view = engine(make_page(tmp_path, "a.html", "Fundo", RED))
    settings = view.page().settings()
    assert settings.testAttribute(BACKGROUNDS)
    run_job(controller, view, PrintOptions(backgrounds=False))
    assert settings.testAttribute(BACKGROUNDS)
    settings.setAttribute(BACKGROUNDS, False)
    run_job(controller, view, PrintOptions(backgrounds=True))
    assert not settings.testAttribute(BACKGROUNDS)

def test_the_real_engine_sends_pages_to_a_printer(engine, controller, tmp_path, monkeypatch):
    view = engine(make_page(tmp_path, "a.html", "Fila", TALL))
    outputs = []

    class Lookup:
        @staticmethod
        def printerInfo(name):
            return FakeInfo()

    def factory(info, mode):
        printer = QPrinter(mode)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        target = tmp_path / f"saida{len(outputs)}.pdf"
        printer.setOutputFileName(str(target))
        outputs.append(target)
        return printer

    monkeypatch.setattr(printing, "QPrinterInfo", Lookup)
    monkeypatch.setattr(printing, "QPrinter", factory)
    options = PrintOptions(printer="Sala", paper="letter", orientation="landscape", ranges=((1, 1), (3, 3)), copies=2)
    job = run_job(controller, view, options)
    assert job.state is DownloadState.DONE and len(outputs) == 2
    for output in outputs:
        document = read_pdf(output)
        assert document.pageCount() == 2
        size = document.pagePointSize(0)
        assert approx(size.width(), 792) and approx(size.height(), 612)

def test_the_default_destination_is_a_pdf_in_the_downloads_folder(engine, controller, folder, tmp_path):
    view = engine(make_page(tmp_path, "a.html", "Padrão", TARGET))
    job = run_job(controller, view, PrintOptions())
    assert job.path == folder / "Padrão.pdf" and job.path.exists()

def test_jobs_leave_the_view_free_for_the_next_print(engine, controller, tmp_path):
    view = engine(make_page(tmp_path, "a.html", "Livre", TARGET))
    run_job(controller, view, PrintOptions())
    assert not controller.busy(view)
    run_job(controller, view, PrintOptions())
    assert len(controller.jobs) == 2

def test_the_engine_attribute_used_is_the_print_backgrounds_one():
    assert BACKGROUNDS == QWebEngineSettings.WebAttribute.PrintElementBackgrounds
    assert isinstance(page_ranges(((1, 1),)), QPageRanges)
