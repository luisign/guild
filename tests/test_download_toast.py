from __future__ import annotations
import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest
from guild.core.downloads import DownloadItem, DownloadState
from guild.ui.download_toast import (
    BAR_STEPS,
    MAX_ROWS,
    MAX_WIDTH,
    MIN_WIDTH,
    NAME_HEIGHT,
    ROW_HEIGHT,
    ROW_SPACING,
    DownloadRow,
    DownloadToast,
    status_text,
)
from guild.ui.theme import stylesheet
from guild.i18n import tr
from tests.helpers import wait_until
from tests.test_downloads import FakeRequest, record

_State = QWebEngineDownloadRequest.DownloadState
_Reason = QWebEngineDownloadRequest.DownloadInterruptReason

@pytest.fixture
def toast(app):
    widget = DownloadToast(done_ms=150, cancelled_ms=100, failed_ms=250)
    yield widget
    widget.deleteLater()

@pytest.fixture
def make_item(app, tmp_path):
    def make(name="file.bin"):
        request = FakeRequest(name)
        return DownloadItem(name, tmp_path / "Baixados", request), request

    return make

def test_the_toast_starts_hidden_and_empty(toast):
    assert not toast.isVisible()
    assert toast.rows == []

def test_adding_an_item_shows_a_row_and_reports_the_change(toast, make_item):
    changes = record(toast.changed)
    item, _ = make_item("report.pdf")
    toast.add_item(item)
    toast.show()
    assert len(toast.rows) == 1
    row = toast.rows[0]
    assert row.name.full_text == "report.pdf"
    assert row.status.full_text == "Iniciando…"
    assert len(changes) == 1
    assert toast.isVisible()

def test_status_text_for_every_state(make_item, tmp_path):
    item, request = make_item()
    assert status_text(item) == "Iniciando…"
    request.push(250, 1000)
    assert status_text(item) == "250 B de 1,0 kB · 25%"
    request.push(500, 0)
    assert status_text(item) == "500 B"
    request.stateChanged.emit(_State.DownloadCompleted)
    assert status_text(item) == "Concluído · 500 B · em Baixados"

    cancelled, _ = make_item()
    cancelled.cancel()
    assert status_text(cancelled) == "Cancelado"

    failed, failing = make_item()
    failing.reason = _Reason.FileNoSpace
    failing.stateChanged.emit(_State.DownloadInterrupted)
    assert status_text(failed) == "Falhou: sem espaço em disco"

def test_the_percentage_never_goes_past_a_hundred(make_item):
    item, request = make_item()
    request.push(150, 100)
    assert status_text(item) == "150 B de 100 B · 100%"

def test_the_row_follows_the_item(toast, make_item):
    item, request = make_item()
    toast.add_item(item)
    toast.show()
    row = toast.rows[0]
    request.push(400, 1000)
    assert row.status.full_text == "400 B de 1,0 kB · 40%"
    assert (row.bar.minimum(), row.bar.maximum()) == (0, BAR_STEPS)
    assert row.bar.value() == int(0.4 * BAR_STEPS)
    assert row.bar.isVisibleTo(toast)

def test_the_bar_is_busy_while_the_total_is_unknown(toast, make_item):
    item, request = make_item()
    toast.add_item(item)
    toast.show()
    request.push(400, 0)
    row = toast.rows[0]
    assert (row.bar.minimum(), row.bar.maximum()) == (0, 0)

def test_the_bar_disappears_when_the_download_ends(toast, make_item):
    item, request = make_item()
    toast.add_item(item)
    toast.show()
    request.stateChanged.emit(_State.DownloadCompleted)
    assert not toast.rows[0].bar.isVisibleTo(toast)

def test_the_button_cancels_an_active_download(toast, make_item):
    item, request = make_item()
    toast.add_item(item)
    toast.show()
    row = toast.rows[0]
    assert row.button.toolTip() == tr("download.cancel_tip")
    row.button.click()
    assert request.cancelled == 1
    assert item.state is DownloadState.CANCELLED
    assert row.status.full_text == "Cancelado"
    assert toast.rows == [row]

def test_the_button_dismisses_a_finished_download(toast, make_item):
    item, request = make_item()
    toast.add_item(item)
    toast.show()
    request.stateChanged.emit(_State.DownloadCompleted)
    row = toast.rows[0]
    assert row.button.toolTip() == tr("download.dismiss_tip")
    row.button.click()
    assert toast.rows == []
    assert not toast.isVisible()
    assert request.cancelled == 0

def test_an_active_download_never_expires(toast, make_item):
    item, request = make_item()
    toast.add_item(item)
    toast.show()
    QTest.qWait(400)
    assert len(toast.rows) == 1
    assert not toast.rows[0].expiring

@pytest.mark.parametrize("ending", ["done", "cancelled", "failed"])
def test_a_finished_row_goes_away_by_itself(toast, make_item, ending):
    item, request = make_item()
    toast.add_item(item)
    toast.show()
    if ending == "done":
        request.stateChanged.emit(_State.DownloadCompleted)
    elif ending == "cancelled":
        item.cancel()
    else:
        request.reason = _Reason.NetworkFailed
        request.stateChanged.emit(_State.DownloadInterrupted)
    assert toast.rows[0].expiring
    assert wait_until(lambda: toast.rows == [], 2000)
    assert not toast.isVisible()

@pytest.mark.parametrize("ending, expected", [("done", 150), ("cancelled", 100), ("failed", 250)])
def test_each_ending_stays_on_screen_for_its_own_time(toast, make_item, ending, expected):
    item, request = make_item()
    toast.add_item(item)
    toast.show()
    if ending == "done":
        request.stateChanged.emit(_State.DownloadCompleted)
    elif ending == "cancelled":
        item.cancel()
    else:
        request.stateChanged.emit(_State.DownloadInterrupted)
    assert toast.rows[0]._timer.interval() == expected

def test_failures_stay_longer_than_successes_and_cancellations(toast, make_item):
    done_item, done_request = make_item("done.bin")
    failed_item, failed_request = make_item("failed.bin")
    cancelled_item, _ = make_item("cancelled.bin")
    for item in (done_item, failed_item, cancelled_item):
        toast.add_item(item)
    toast.show()
    done_request.stateChanged.emit(_State.DownloadCompleted)
    failed_request.stateChanged.emit(_State.DownloadInterrupted)
    cancelled_item.cancel()
    assert wait_until(lambda: [row.item for row in toast.rows] == [failed_item], 2000)

def test_a_late_change_does_not_restart_the_countdown(toast, make_item):
    item, request = make_item()
    toast.add_item(item)
    toast.show()
    request.stateChanged.emit(_State.DownloadCompleted)
    row = toast.rows[0]
    QTest.qWait(60)
    before = row._timer.remainingTime()
    item.changed.emit()
    assert 0 < row._timer.remainingTime() <= before
    assert wait_until(lambda: toast.rows == [], 500)

def test_dismissing_a_row_before_its_timer_fires_is_harmless(toast, make_item):
    item, request = make_item()
    toast.add_item(item)
    toast.show()
    request.stateChanged.emit(_State.DownloadCompleted)
    toast.rows[0].button.click()
    QTest.qWait(300)
    assert toast.rows == []
    item.changed.emit()

def test_dismissing_the_same_row_twice_is_harmless(toast, make_item):
    item, request = make_item()
    toast.add_item(item)
    toast.show()
    request.stateChanged.emit(_State.DownloadCompleted)
    row = toast.rows[0]
    changes = record(toast.changed)
    toast._remove(row)
    toast._remove(row)
    assert toast.rows == []
    assert not toast.isVisible()
    assert len(changes) == 1

def test_a_dismissed_row_is_hidden_and_then_deleted(toast, make_item):
    item, request = make_item()
    other, _ = make_item("other.bin")
    toast.add_item(item)
    toast.add_item(other)
    toast.show()
    request.stateChanged.emit(_State.DownloadCompleted)
    row = toast.rows[0]
    row.button.click()
    assert not row.isVisible()
    assert toast.rows != [] and row not in toast.rows
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert toast.findChildren(DownloadRow) == toast.rows

def test_the_failure_text_is_drawn_in_the_error_colour(toast, make_item):
    toast.setStyleSheet(stylesheet())
    ongoing, _ = make_item("ongoing.bin")
    failed, failing = make_item("failed.bin")
    toast.add_item(ongoing)
    toast.add_item(failed)
    toast.fit_to(MAX_WIDTH)
    toast.show()
    QTest.qWait(50)
    ongoing_row, failed_row = toast.rows
    before = failed_row.status.palette().windowText().color().name()
    assert before == ongoing_row.status.palette().windowText().color().name()
    failing.stateChanged.emit(_State.DownloadInterrupted)
    QTest.qWait(50)
    assert failed_row.status.property("state") == "failed"
    assert ongoing_row.status.property("state") == "active"
    assert failed_row.status.palette().windowText().color().name() != before
    assert ongoing_row.status.palette().windowText().color().name() == before

def test_an_item_that_never_started_shows_the_failure(toast, tmp_path):
    item = DownloadItem("file.bin", tmp_path, None, "não foi possível salvar em Baixados")
    toast.add_item(item)
    toast.show()
    row = toast.rows[0]
    assert row.status.full_text == "Falhou: não foi possível salvar em Baixados"
    assert not row.bar.isVisibleTo(toast)
    assert row.expiring

def test_only_the_first_rows_are_listed_and_the_rest_are_counted(toast, make_item):
    items = [make_item(f"file{i}.bin")[0] for i in range(MAX_ROWS + 2)]
    for item in items:
        toast.add_item(item)
    toast.show()
    assert [row.isVisibleTo(toast) for row in toast.rows] == [True] * MAX_ROWS + [False] * 2
    assert toast.more.isVisibleTo(toast)
    assert toast.more.text() == "e mais 2"

def test_a_hidden_row_appears_when_a_visible_one_leaves(toast, make_item):
    pairs = [make_item(f"file{i}.bin") for i in range(MAX_ROWS + 1)]
    for item, _ in pairs:
        toast.add_item(item)
    toast.show()
    pairs[0][1].stateChanged.emit(_State.DownloadCompleted)
    toast.rows[0].button.click()
    assert len(toast.rows) == MAX_ROWS
    assert all(row.isVisibleTo(toast) for row in toast.rows)
    assert not toast.more.isVisibleTo(toast)

def test_the_width_follows_the_space_available(toast, make_item):
    toast.add_item(make_item()[0])
    toast.fit_to(10_000)
    assert toast.width() == MAX_WIDTH
    toast.fit_to(300)
    assert toast.width() == 300
    toast.fit_to(10)
    assert toast.width() == MIN_WIDTH

@pytest.mark.parametrize("count", [1, 2, MAX_ROWS, MAX_ROWS + 2])
def test_the_height_fits_the_rows_exactly(toast, make_item, count):
    for index in range(count):
        toast.add_item(make_item(f"file{index}.bin")[0])
    toast.fit_to(MAX_WIDTH)
    toast.show()
    QTest.qWait(50)
    shown = min(count, MAX_ROWS)
    first, last = toast.rows[0], toast.rows[shown - 1]
    assert first.geometry().top() == toast.contentsMargins().top() + toast.layout().contentsMargins().top()
    assert last.geometry().bottom() + 1 - first.geometry().top() == shown * ROW_HEIGHT + (shown - 1) * ROW_SPACING
    card_bottom = toast.height() - toast._pad - toast._shadow_dy
    below = card_bottom - toast.layout().contentsMargins().bottom() - (last.geometry().bottom() + 1)
    if count > MAX_ROWS:
        assert toast.more.geometry().top() - (last.geometry().bottom() + 1) == ROW_SPACING
        below = card_bottom - toast.layout().contentsMargins().bottom() - (toast.more.geometry().bottom() + 1)
    assert below == 0
    for row in toast.rows[:shown]:
        assert row.height() == ROW_HEIGHT
        assert toast.rect().contains(row.geometry())

def test_a_long_name_is_shortened_in_the_middle_and_keeps_its_ending(toast, make_item):
    long_name = "relatorio-anual-de-atividades-do-departamento-financeiro-2026.pdf"
    item, _ = make_item(long_name)
    toast.add_item(item)
    toast.fit_to(MIN_WIDTH)
    toast.show()
    QTest.qWait(50)
    row = toast.rows[0]
    assert "…" in row.name.text()
    assert row.name.text().endswith(".pdf")
    assert row.name.full_text == long_name
    assert row.name.fontMetrics().horizontalAdvance(row.name.text()) <= row.name.width()
    assert row.name.height() == NAME_HEIGHT

def test_a_long_name_does_not_widen_what_the_toast_needs(app, make_item):
    needs = []
    for name in ("a.txt", "x" * 120 + ".pdf"):
        widget = DownloadToast()
        item, _ = make_item(name)
        widget.add_item(item)
        widget.fit_to(MAX_WIDTH)
        widget.show()
        QTest.qWait(50)
        needs.append(widget.minimumSizeHint().width())
        widget.deleteLater()
    assert needs[0] == needs[1]
    assert needs[1] <= MIN_WIDTH

def test_a_short_name_is_left_alone(toast, make_item):
    item, _ = make_item("a.txt")
    toast.add_item(item)
    toast.fit_to(MAX_WIDTH)
    toast.show()
    QTest.qWait(50)
    assert toast.rows[0].name.text() == "a.txt"

def test_the_row_tooltip_shows_the_full_path(toast, make_item, tmp_path):
    item, _ = make_item("a.txt")
    toast.add_item(item)
    assert toast.rows[0].toolTip() == str(tmp_path / "Baixados" / "a.txt")

def test_a_rename_by_qt_reaches_the_row(toast, make_item):
    item, request = make_item("a.txt")
    toast.add_item(item)
    request.setDownloadFileName("a (1).txt")
    request.downloadFileNameChanged.emit()
    assert toast.rows[0].name.full_text == "a (1).txt"

def test_a_download_has_no_note_and_can_be_cancelled(make_item):
    item, _ = make_item()
    assert item.note == ""
    assert item.cancellable is True

def test_an_active_item_with_a_note_shows_the_note_instead_of_the_progress(make_item):
    item, _ = make_item()
    item.note = "Gerando o PDF…"
    assert status_text(item) == "Gerando o PDF…"

def test_a_finished_item_with_a_note_shows_the_note(make_item):
    item, request = make_item()
    item.note = "Enviado para Sala"
    request.stateChanged.emit(_State.DownloadCompleted)
    assert status_text(item) == "Enviado para Sala"

def test_a_failed_item_ignores_its_note_and_shows_the_failure(make_item):
    item, _ = make_item()
    item.note = "Gerando o PDF…"
    item._finish(DownloadState.FAILED, "sem espaço")
    assert status_text(item) != "Gerando o PDF…"
    assert "sem espaço" in status_text(item)

def test_a_job_that_cannot_be_cancelled_has_no_button_while_it_runs(toast, tmp_path):
    from guild.core.printing import PrintJob

    job = PrintJob("A.pdf", tmp_path, note=tr("print.pdf_preparing"))
    toast.add_item(job)
    toast.show()
    row = toast.rows[0]
    assert not row.button.isVisibleTo(toast)
    assert row.status.full_text == tr("print.pdf_preparing")
    job.complete(1234)
    assert row.button.isVisibleTo(toast)
    assert row.button.toolTip() == tr("download.dismiss_tip")

def test_a_failed_job_can_be_dismissed(toast, tmp_path):
    from guild.core.printing import PrintJob

    job = PrintJob("A.pdf", tmp_path)
    toast.add_item(job)
    toast.show()
    job.fail("a página foi fechada")
    row = toast.rows[0]
    assert row.button.isVisibleTo(toast)
    row.button.click()
    assert toast.rows == []

def test_an_ordinary_download_keeps_its_cancel_button(toast, make_item):
    item, _ = make_item()
    toast.add_item(item)
    toast.show()
    assert toast.rows[0].button.isVisibleTo(toast)
