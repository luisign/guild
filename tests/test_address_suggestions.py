import pytest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFontMetrics, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit, QWidget
from guild.ui import theme
from guild.ui.address_suggestions import PADDING, ROW_HEIGHT, AddressSuggestions

def record(signal):
    calls = []
    signal.connect(lambda *args: calls.append(args))
    return calls

@pytest.fixture
def host(app):
    app.setStyleSheet(theme.stylesheet())
    widget = QWidget()
    widget.resize(600, 300)
    field = QLineEdit(widget)
    field.setGeometry(20, 10, 400, 30)
    widget.field = field
    suggestions = AddressSuggestions(widget)
    widget.suggestions = suggestions
    widget.show()
    QTest.qWait(50)
    yield widget
    widget.deleteLater()
    app.setStyleSheet("")

def fill(host, entries):
    host.suggestions.set_entries(entries)
    host.suggestions.fit_to(400)
    host.suggestions.move(20 - host.suggestions._pad, 44 - host.suggestions._pad)
    host.suggestions.show()
    QTest.qWait(30)

def test_it_starts_hidden_empty_and_without_a_highlight(host):
    assert not host.suggestions.isVisible()
    assert host.suggestions.entries == []
    assert host.suggestions.current_row == -1
    assert host.suggestions.current_text() is None

def test_it_is_a_solid_card_that_never_takes_keyboard_focus(host):
    assert host.suggestions.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert host.suggestions._solid is True

def test_height_follows_the_number_of_rows_and_the_width_follows_the_field(host):
    heights = []
    for count in range(1, 6):
        host.suggestions.set_entries([f"t{n}" for n in range(count)])
        host.suggestions.fit_to(400)
        heights.append(host.suggestions.height())
        assert host.suggestions.width() == 400 + host.suggestions._pad * 2
    assert [b - a for a, b in zip(heights, heights[1:])] == [ROW_HEIGHT] * 4
    margins = host.suggestions.contentsMargins()
    assert heights[0] == ROW_HEIGHT + PADDING * 2 + margins.top() + margins.bottom()

def test_the_rows_fill_the_card_without_overflowing_it(host):
    fill(host, ["a", "b", "c"])
    rows = host.suggestions._rows
    assert rows.height() == ROW_HEIGHT * 3
    assert rows.geometry().bottom() < host.suggestions.height()
    assert rows.geometry().right() < host.suggestions.width()

def test_arrow_stepping_walks_down_then_back_to_no_highlight(host):
    fill(host, ["a", "b", "c"])
    seen = []
    for _ in range(5):
        host.suggestions.step(1)
        seen.append(host.suggestions.current_row)
    assert seen == [0, 1, 2, -1, 0]

def test_arrow_stepping_up_starts_at_the_last_row_and_wraps_to_no_highlight(host):
    fill(host, ["a", "b", "c"])
    seen = []
    for _ in range(5):
        host.suggestions.step(-1)
        seen.append(host.suggestions.current_row)
    assert seen == [2, 1, 0, -1, 2]

def test_the_highlighted_text_is_reported(host):
    fill(host, ["a", "b"])
    host.suggestions.step(1)
    host.suggestions.step(1)
    assert host.suggestions.current_text() == "b"

def test_stepping_with_no_rows_does_nothing(host):
    host.suggestions.step(1)
    host.suggestions.step(-1)
    assert host.suggestions.current_row == -1

def test_new_entries_clear_the_highlight(host):
    fill(host, ["a", "b"])
    host.suggestions.step(1)
    host.suggestions.set_entries(["c"])
    assert host.suggestions.current_row == -1
    assert host.suggestions.entries == ["c"]

def test_clicking_a_row_chooses_its_text_and_does_not_steal_focus(host):
    host.field.setFocus()
    fill(host, ["a", "b", "c"])
    spy = record(host.suggestions.chosen)
    rows = host.suggestions._rows
    QTest.mouseClick(rows, Qt.MouseButton.LeftButton, pos=QPoint(40, ROW_HEIGHT + ROW_HEIGHT // 2))
    assert spy == [("b",)]
    assert host.suggestions.current_row == 1
    assert host.field.hasFocus() or not host.isActiveWindow()

def test_only_the_left_button_chooses(host):
    fill(host, ["a", "b"])
    spy = record(host.suggestions.chosen)
    rows = host.suggestions._rows
    QTest.mouseClick(rows, Qt.MouseButton.RightButton, pos=QPoint(40, 10))
    QTest.mouseClick(rows, Qt.MouseButton.MiddleButton, pos=QPoint(40, 10))
    assert len(spy) == 0

def test_clicking_below_the_last_row_chooses_nothing(host):
    fill(host, ["a"])
    spy = record(host.suggestions.chosen)
    rows = host.suggestions._rows
    QTest.mouseClick(rows, Qt.MouseButton.LeftButton, pos=QPoint(40, rows.height() - 1))
    assert len(spy) == 1
    QTest.mouseClick(rows, Qt.MouseButton.LeftButton, pos=QPoint(40, rows.height() + 5))
    assert len(spy) == 1

def test_a_position_maps_to_a_row_only_inside_the_rows(host):
    fill(host, ["a", "b", "c"])
    rows = host.suggestions._rows
    assert [rows.row_at(y) for y in (0, ROW_HEIGHT - 1, ROW_HEIGHT, ROW_HEIGHT * 3 - 1)] == [0, 0, 1, 2]
    assert rows.row_at(ROW_HEIGHT * 3) == -1
    assert rows.row_at(ROW_HEIGHT * 3 + 40) == -1
    assert rows.row_at(-1) == -1
    assert rows.row_at(-ROW_HEIGHT * 2) == -1

def test_hovering_highlights_a_row_without_changing_the_keyboard_choice(host):
    fill(host, ["a", "b", "c"])
    rows = host.suggestions._rows
    QTest.mouseMove(rows, QPoint(40, ROW_HEIGHT * 2 + 5))
    QTest.qWait(30)
    assert rows.hovered == 2
    assert host.suggestions.current_row == -1
    QTest.mouseMove(rows, QPoint(40, 5))
    QTest.qWait(30)
    assert rows.hovered == 0

def test_each_row_rect_sits_inside_the_card(host):
    fill(host, ["a", "b", "c"])
    for row in range(3):
        rect = host.suggestions.row_rect(row)
        assert host.suggestions.rect().contains(rect)
    assert host.suggestions.row_rect(1).top() > host.suggestions.row_rect(0).bottom()

def test_text_is_drawn_and_the_highlight_is_visible_in_both_themes(host):
    for mode in ("light", "dark"):
        theme.apply(mode)
        fill(host, ["abcdef", "ghijkl"])
        host.suggestions.step(1)
        plain = host.suggestions.grab().toImage()
        rect = host.suggestions.row_rect(0)
        other = host.suggestions.row_rect(1)
        marked = plain.pixelColor(rect.left() + 3, rect.center().y())
        unmarked = plain.pixelColor(other.left() + 3, other.center().y())
        assert marked != unmarked
        dark_pixels = 0
        image: QImage = plain
        for x in range(rect.left() + 12, rect.left() + 60):
            for y in range(rect.top(), rect.bottom()):
                color = image.pixelColor(x, y)
                if abs(color.lightness() - marked.lightness()) > 60:
                    dark_pixels += 1
        assert dark_pixels > 20
    theme.apply("light")

def test_a_long_text_is_elided_and_a_short_one_is_not(host):
    long_text = "https://exemplo.com/" + "a" * 400
    fill(host, [long_text, "google.com"])
    rows = host.suggestions._rows
    shown = rows.display_text(0)
    assert shown.endswith("\u2026") and shown != long_text and long_text.startswith(shown[:-1])
    assert QFontMetrics(rows.text_font()).horizontalAdvance(shown) <= rows.text_area(0).width()
    assert rows.display_text(1) == "google.com"

def test_the_keyboard_choice_the_hovered_row_and_a_plain_row_all_look_different(host):
    for mode in ("light", "dark"):
        theme.apply(mode)
        fill(host, ["abcdef", "ghijkl", "mnopqr"])
        host.suggestions.step(1)
        host.suggestions._rows.hovered = 1
        host.suggestions._rows.update()
        QTest.qWait(20)
        image = host.suggestions.grab().toImage()
        colors = [
            image.pixelColor(host.suggestions.row_rect(row).left() + 3, host.suggestions.row_rect(row).center().y())
            for row in range(3)
        ]
        assert len({color.rgb() for color in colors}) == 3
    theme.apply("light")
