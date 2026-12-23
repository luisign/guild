from __future__ import annotations
import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMarginsF, QObject, QTimer, Signal
from PySide6.QtGui import QPageLayout, QPageRanges, QPageSize
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtWebEngineCore import QWebEngineSettings
from guild.core.downloads import DownloadItem, DownloadState, clean_file_name, unique_name
from guild.i18n import tr

logger = logging.getLogger("guild.printing")

PAPERS = {
    "a4": QPageSize.PageSizeId.A4,
    "a3": QPageSize.PageSizeId.A3,
    "a5": QPageSize.PageSizeId.A5,
    "letter": QPageSize.PageSizeId.Letter,
    "legal": QPageSize.PageSizeId.Legal,
}
ORIENTATIONS = {
    "portrait": QPageLayout.Orientation.Portrait,
    "landscape": QPageLayout.Orientation.Landscape,
}
MARGINS_MM = {"default": 10.0, "minimal": 5.0, "none": 0.0}
SCALES = {"auto": None, "50": 0.5, "75": 0.75, "125": 1.25, "150": 1.5}

DEFAULT_PAPER = "a4"
DEFAULT_ORIENTATION = "portrait"
DEFAULT_MARGINS = "default"
DEFAULT_SCALE = "auto"
MAX_PAGE = 100000
MAX_COPIES = 99
MAX_NAME_ATTEMPTS = 50
JOB_TIMEOUT_MS = 180000
SETTLE_SCRIPT = "0"
PDF_SUFFIX = ".pdf"

BACKGROUNDS = QWebEngineSettings.WebAttribute.PrintElementBackgrounds
HIGH_RESOLUTION = QPrinter.PrinterMode.HighResolution

_SINGLE = re.compile(r"[0-9]{1,6}")
_SPAN = re.compile(r"([0-9]{1,6})?\s*-\s*([0-9]{1,6})?")

@dataclass(frozen=True)
class PrintOptions:
    printer: str | None = None
    paper: str = DEFAULT_PAPER
    orientation: str = DEFAULT_ORIENTATION
    margins: str = DEFAULT_MARGINS
    scale: str = DEFAULT_SCALE
    backgrounds: bool = True
    ranges: tuple[tuple[int, int], ...] = ()
    copies: int = 1

def parse_ranges(text: str) -> tuple[tuple[int, int], ...] | None:
    text = text.strip()
    if not text:
        return ()
    ranges = []
    for token in text.split(","):
        token = token.strip()
        if _SINGLE.fullmatch(token):
            first = last = int(token)
        else:
            match = _SPAN.fullmatch(token)
            if match is None or not any(match.groups()):
                return None
            first = int(match.group(1) or 1)
            last = int(match.group(2) or MAX_PAGE)
        if first < 1 or last < first:
            return None
        ranges.append((first, last))
    return tuple(ranges)

def page_layout(options: PrintOptions) -> QPageLayout:
    margin = MARGINS_MM[options.margins]
    return QPageLayout(
        QPageSize(PAPERS[options.paper]),
        ORIENTATIONS[options.orientation],
        QMarginsF(margin, margin, margin, margin),
        QPageLayout.Unit.Millimeter,
    )

def page_ranges(ranges: tuple[tuple[int, int], ...]) -> QPageRanges:
    result = QPageRanges()
    for first, last in ranges:
        result.addRange(first, last)
    return result

def available_printers() -> list[str]:
    return [str(name) for name in QPrinterInfo.availablePrinterNames()]

def pdf_page_count(data: bytes) -> int | None:
    try:
        from PySide6.QtPdf import QPdfDocument
    except ImportError:
        return None
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    document = QPdfDocument()
    document.load(buffer)
    if document.error() != QPdfDocument.Error.None_ or document.status() != QPdfDocument.Status.Ready:
        return None
    count = document.pageCount()
    document.close()
    return count

def zoom_script(factor: float) -> str:
    value = json.dumps(str(factor))
    return f"(function(){{var e=document.documentElement;var p=e.style.zoom;e.style.zoom={value};return p;}})()"

def restore_script(previous: str) -> str:
    return f"document.documentElement.style.zoom={json.dumps(previous)};0"

def suggested_name(title: str, url: str) -> str:
    base = (title or "").strip()
    if not base or base == url:
        try:
            base = urlsplit(url).hostname or ""
        except ValueError:
            base = ""
    name = clean_file_name(base or tr("print.default_name"))
    if not name.lower().endswith(PDF_SUFFIX):
        name += PDF_SUFFIX
    return name

class PrintJob(DownloadItem):
    def __init__(self, name: str, folder: Path, note: str = "", parent: QObject | None = None):
        super().__init__(name, folder, None, parent=parent)
        self.state = DownloadState.ACTIVE
        self.failure = ""
        self.note = note
        self.cancellable = False

    def complete(self, size: int = 0, note: str = "") -> None:
        if not self.active:
            return
        self.received = self.total = max(size, 0)
        self.note = note
        self._finish(DownloadState.DONE)

    def fail(self, reason: str) -> None:
        if not self.active:
            return
        self._finish(DownloadState.FAILED, reason)

    def rename(self, name: str) -> None:
        if name != self.name:
            self.name = name
            self.changed.emit()

@dataclass
class _Run:
    job: PrintJob
    view: object
    options: PrintOptions
    path: Path | None = None
    previous_backgrounds: bool = True
    previous_zoom: str | None = None
    zoom_applied: bool = False
    copies_left: int = 0
    counted: bool = False
    timer: QTimer | None = None
    printer: QPrinter | None = None
    connected: bool = False
    cleanups: list = field(default_factory=list)

class PrintController(QObject):
    job_added = Signal(object)

    def __init__(self, folder: Callable[[], Path], parent: QObject | None = None):
        super().__init__(parent)
        self._folder = folder
        self._runs: dict[object, _Run] = {}

    @property
    def active_jobs(self) -> list[PrintJob]:
        return [run.job for run in self._runs.values()]

    def busy(self, view) -> bool:
        return view in self._runs

    def cancel_all(self) -> None:
        for run in list(self._runs.values()):
            self._finish(run, tr("print.fail.closed"))

    def _taken(self, folder: Path, name: str) -> bool:
        path = folder / name
        return any(run.path == path for run in self._runs.values()) or path.exists()

    def start(self, view, options: PrintOptions) -> PrintJob | None:
        if view in self._runs:
            return None
        if options.printer is None:
            return self._start_pdf(view, options)
        return self._start_printer(view, options)

    def _start_pdf(self, view, options: PrintOptions) -> PrintJob:
        name = suggested_name(view.title(), view.url().toString())
        folder = Path(self._folder())
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if not os.access(folder, os.W_OK):
                raise PermissionError(str(folder))
        except OSError as error:
            logger.warning("Pasta de downloads indisponível (%s): %s", folder, error)
            job = PrintJob(name, folder, parent=self)
            job.fail(tr("download.folder_unavailable", folder=folder.name or folder))
            self.job_added.emit(job)
            return job
        name = unique_name(name, lambda candidate: self._taken(folder, candidate))
        job = PrintJob(name, folder, tr("print.pdf_preparing"), self)
        self._begin(_Run(job, view, options, folder / name))
        return job

    def _start_printer(self, view, options: PrintOptions) -> PrintJob:
        title = (view.title() or "").strip()
        url = view.url().toString()
        label = title if title and title != url else (urlsplit(url).hostname or tr("print.default_name"))
        job = PrintJob(label, Path(), tr("print.sending"), self)
        run = _Run(job, view, options)
        run.copies_left = options.copies
        self._begin(run)
        return job

    def _begin(self, run: _Run) -> None:
        view = run.view
        self._runs[view] = run
        self.job_added.emit(run.job)
        page = view.page()
        run.previous_backgrounds = page.settings().testAttribute(BACKGROUNDS)
        page.settings().setAttribute(BACKGROUNDS, run.options.backgrounds)
        closed = lambda *_args: self._finish(run, tr("print.fail.closed"))
        view.destroyed.connect(closed)
        run.cleanups.append(lambda: view.destroyed.disconnect(closed))
        run.timer = QTimer(self)
        run.timer.setSingleShot(True)
        run.timer.timeout.connect(lambda: self._finish(run, tr("download.fail.timeout")))
        run.timer.start(JOB_TIMEOUT_MS)
        factor = SCALES[run.options.scale]
        script = SETTLE_SCRIPT if factor is None else zoom_script(factor)
        page.runJavaScript(script, lambda previous: self._after_zoom(run, previous))

    def _after_zoom(self, run: _Run, previous) -> None:
        if self._runs.get(run.view) is not run:
            return
        if isinstance(previous, str):
            run.previous_zoom = previous
            run.zoom_applied = True
        QTimer.singleShot(0, self, lambda: self._go(run))

    def _go(self, run: _Run) -> None:
        if self._runs.get(run.view) is not run:
            return
        if run.options.ranges and not run.counted:
            self._count_pages(run)
        elif run.options.printer is None:
            self._print_pdf(run)
        else:
            self._print_to_printer(run)

    def _count_pages(self, run: _Run) -> None:
        run.view.page().printToPdf(lambda data: self._on_counted(run, data), page_layout(run.options))

    def _on_counted(self, run: _Run, data) -> None:
        if self._runs.get(run.view) is not run:
            return
        run.counted = True
        content = bytes(data) if data is not None else b""
        total = pdf_page_count(content) if content else None
        if total is not None and min(first for first, _last in run.options.ranges) > total:
            self._finish(run, tr("print.fail.range", pages=total))
            return
        QTimer.singleShot(0, self, lambda: self._go(run))

    def _print_pdf(self, run: _Run) -> None:
        page = run.view.page()
        layout = page_layout(run.options)
        callback = lambda data: self._on_pdf_data(run, data)
        if run.options.ranges:
            page.printToPdf(callback, layout, page_ranges(run.options.ranges))
        else:
            page.printToPdf(callback, layout)

    def _on_pdf_data(self, run: _Run, data) -> None:
        if self._runs.get(run.view) is not run:
            return
        content = bytes(data) if data is not None else b""
        if not content:
            self._finish(run, tr("print.fail.pdf"))
            return
        try:
            path = self._write(run, content)
        except OSError as error:
            logger.warning("Não foi possível gravar o PDF (%s): %s", run.path, error)
            self._finish(run, tr("download.fail.file_failed"))
            return
        run.job.rename(path.name)
        self._finish(run, None, len(content))

    def _write(self, run: _Run, content: bytes) -> Path:
        folder = run.path.parent
        name = run.path.name
        for _attempt in range(MAX_NAME_ATTEMPTS):
            path = folder / name
            try:
                with open(path, "xb") as handle:
                    handle.write(content)
                return path
            except FileExistsError:
                name = unique_name(name, lambda candidate: self._taken(folder, candidate))
        raise FileExistsError(str(run.path))

    def _make_printer(self, run: _Run) -> QPrinter | None:
        info = QPrinterInfo.printerInfo(run.options.printer)
        if info.isNull():
            return None
        printer = QPrinter(info, HIGH_RESOLUTION)
        if not printer.setPageLayout(page_layout(run.options)):
            return None
        if run.options.ranges:
            printer.setPageRanges(page_ranges(run.options.ranges))
        return printer

    def _print_to_printer(self, run: _Run) -> None:
        view = run.view
        printer = self._make_printer(run)
        if printer is None:
            self._finish(run, tr("print.fail.printer_missing"))
            return
        if run.copies_left > 1 and printer.supportsMultipleCopies():
            printer.setCopyCount(run.copies_left)
            run.copies_left = 1
        if not run.connected:
            handler = lambda ok: self._on_printed(run, ok)
            view.printFinished.connect(handler)
            run.cleanups.append(lambda: view.printFinished.disconnect(handler))
            run.connected = True
        run.printer = printer
        view.print(printer)

    def _on_printed(self, run: _Run, ok: bool) -> None:
        if self._runs.get(run.view) is not run:
            return
        if not ok:
            self._finish(run, tr("print.fail.printer"))
            return
        run.copies_left -= 1
        if run.copies_left > 0:
            QTimer.singleShot(0, self, lambda: self._go(run))
            return
        self._finish(run, None, 0, tr("print.sent", printer=run.options.printer))

    def _restore(self, run: _Run) -> None:
        try:
            page = run.view.page()
            page.settings().setAttribute(BACKGROUNDS, run.previous_backgrounds)
            if run.zoom_applied:
                page.runJavaScript(restore_script(run.previous_zoom or ""))
        except RuntimeError:
            pass

    def _finish(self, run: _Run, failure: str | None, size: int = 0, note: str = "") -> None:
        if self._runs.get(run.view) is not run:
            return
        del self._runs[run.view]
        try:
            run.timer.stop()
            run.timer.deleteLater()
        except RuntimeError:
            pass
        for cleanup in run.cleanups:
            try:
                cleanup()
            except (RuntimeError, TypeError):
                pass
        self._restore(run)
        try:
            if failure is None:
                run.job.complete(size, note)
            else:
                run.job.fail(failure)
        except RuntimeError:
            pass
