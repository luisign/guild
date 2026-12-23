import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from guild import i18n
from guild.core.printing import MAX_COPIES, MAX_PAGE, PrintOptions
from guild.i18n import tr
from guild.ui import theme
from guild.ui.print_dialog import MAX_WIDTH, MIN_BODY_HEIGHT, MIN_WIDTH, PrintDialog
from tests.helpers import wait_until

PRINTERS = ["Sala", "Escritório"]

@pytest.fixture
def printers():
    return list(PRINTERS)

@pytest.fixture(autouse=True)
def styled(app):
    app.setStyleSheet(theme.stylesheet())
    yield
    app.setStyleSheet("")

def build(printers):
    return PrintDialog(list_printers=lambda: list(printers))

@pytest.fixture
def dialog(app, printers):
    widget = build(printers)
    yield widget
    widget.deleteLater()

def record(signal):
    calls = []
    signal.connect(lambda *args: calls.append(args))
    return calls

def click(button):
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)

def choose_printer(dialog, name="Sala"):
    click(dialog.destination.buttons["printer:" + name])

def test_the_dialog_starts_hidden_with_the_default_choices(dialog):
    assert not dialog.isVisible()
    assert dialog.title.text() == tr("print.title")
    assert dialog.options == PrintOptions()
    assert dialog.printer is None
    assert dialog.cancel_button.text() == "Cancelar"
    assert dialog.confirm_button.text() == "Salvar PDF"

def test_the_destinations_list_the_pdf_first_and_then_each_printer(dialog):
    assert list(dialog.destination.buttons) == ["pdf", "printer:Sala", "printer:Escritório"]
    assert dialog.destination.buttons["pdf"].text() == "Salvar como PDF"
    assert dialog.destination.current == "pdf"

def test_choosing_a_printer_changes_the_options_and_the_button(dialog):
    choose_printer(dialog)
    assert dialog.printer == "Sala"
    assert dialog.options.printer == "Sala"
    assert dialog.confirm_button.text() == "Imprimir"
    click(dialog.destination.buttons["pdf"])
    assert dialog.printer is None
    assert dialog.confirm_button.text() == "Salvar PDF"

def test_the_note_tells_where_the_pdf_goes_and_hides_for_printers(dialog):
    dialog.show()
    assert dialog.destination_note.isVisible()
    assert dialog.destination_note.text() == tr("print.destination.pdf_note")
    choose_printer(dialog)
    assert not dialog.destination_note.isVisible()

@pytest.mark.parametrize("printers", [[]])
def test_without_printers_only_the_pdf_remains_and_the_note_says_so(dialog):
    dialog.show()
    assert list(dialog.destination.buttons) == ["pdf"]
    assert dialog.destination_note.isVisible()
    assert dialog.destination_note.text() == tr("print.destination.none")

def test_copies_only_show_for_printers(dialog):
    dialog.show()
    assert not dialog.copies.isVisible() and not dialog.copies_heading.isVisible()
    choose_printer(dialog)
    assert dialog.copies.isVisible() and dialog.copies_heading.isVisible()
    click(dialog.destination.buttons["pdf"])
    assert not dialog.copies.isVisible()

def test_the_copy_buttons_count_within_the_limits(dialog):
    choose_printer(dialog)
    dialog.show()
    assert dialog.copies.value == 1
    assert not dialog.copies.less_button.isEnabled()
    click(dialog.copies.more_button)
    click(dialog.copies.more_button)
    assert dialog.copies.value == 3 and dialog.copies.value_label.text() == "3"
    assert dialog.copies.less_button.isEnabled()
    click(dialog.copies.less_button)
    assert dialog.copies.value == 2
    dialog.copies.set_value(500)
    assert dialog.copies.value == MAX_COPIES
    assert not dialog.copies.more_button.isEnabled()
    dialog.copies.set_value(-4)
    assert dialog.copies.value == 1

def test_the_copy_buttons_have_a_name_for_screen_readers(dialog):
    assert dialog.copies.less_button.accessibleName() == tr("print.copies.less")
    assert dialog.copies.more_button.accessibleName() == tr("print.copies.more")

def test_the_copies_go_into_the_options_only_for_a_printer(dialog):
    dialog.copies.set_value(4)
    assert dialog.options.copies == 1
    choose_printer(dialog)
    assert dialog.options.copies == 4

def test_each_choice_row_changes_the_options(dialog):
    click(dialog.paper_row.buttons["letter"])
    click(dialog.orientation_row.buttons["landscape"])
    click(dialog.margins_row.buttons["none"])
    click(dialog.scale_row.buttons["125"])
    click(dialog.backgrounds_row.buttons["off"])
    assert dialog.options == PrintOptions(
        paper="letter", orientation="landscape", margins="none", scale="125", backgrounds=False
    )

@pytest.mark.parametrize("paper", ["a4", "a3", "a5", "letter", "legal"])
def test_every_paper_size_can_be_chosen(dialog, paper):
    click(dialog.paper_row.buttons[paper])
    assert dialog.options.paper == paper

def test_the_scale_row_uses_the_compact_buttons(dialog):
    assert all(button.property("compact") for button in dialog.scale_row.buttons.values())
    assert dialog.scale_row.sizeHint().width() < 340

@pytest.mark.parametrize("scale", ["50", "75", "auto", "125", "150"])
def test_every_scale_can_be_chosen(dialog, scale):
    click(dialog.scale_row.buttons[scale])
    assert dialog.options.scale == scale

def test_the_scales_are_listed_from_small_to_large(dialog):
    assert list(dialog.scale_row.buttons) == ["50", "75", "auto", "125", "150"]
    assert [button.text() for button in dialog.scale_row.buttons.values()][::4] == ["50%", "150%"]

@pytest.mark.parametrize(
    "text, expected",
    [
        ("", ()),
        ("2", ((2, 2),)),
        ("1-3, 5", ((1, 3), (5, 5))),
        ("4-", ((4, MAX_PAGE),)),
    ],
)
def test_a_valid_page_range_reaches_the_options(dialog, text, expected):
    dialog.show()
    dialog.pages_field.setText(text)
    assert dialog.options.ranges == expected
    assert dialog.confirm_button.isEnabled()
    assert not dialog.pages_error.isVisible()

@pytest.mark.parametrize("text", ["abc", "0", "3-1", "1--2", "1,,2", "-", "1 2", "٣"])
def test_an_invalid_page_range_blocks_the_button_and_shows_the_error(dialog, text):
    dialog.show()
    dialog.pages_field.setText(text)
    assert dialog.options is None
    assert not dialog.confirm_button.isEnabled()
    assert dialog.pages_error.isVisible()
    assert dialog.pages_error.text() == tr("print.pages.invalid")

def test_fixing_the_range_brings_the_button_back(dialog):
    dialog.show()
    dialog.pages_field.setText("x")
    assert not dialog.confirm_button.isEnabled()
    dialog.pages_field.setText("1-2")
    assert dialog.confirm_button.isEnabled() and not dialog.pages_error.isVisible()

def test_confirming_sends_the_chosen_options(dialog):
    dialog.show()
    confirmed, dismissed = record(dialog.confirmed), record(dialog.dismissed)
    click(dialog.paper_row.buttons["a5"])
    dialog.pages_field.setText("2-3")
    click(dialog.confirm_button)
    assert dismissed == []
    assert confirmed == [(PrintOptions(paper="a5", ranges=((2, 3),)),)]

def test_confirming_with_an_invalid_range_sends_nothing(dialog):
    dialog.show()
    confirmed = record(dialog.confirmed)
    dialog.pages_field.setText("zzz")
    dialog._confirm()
    assert confirmed == []

def test_cancel_only_dismisses(dialog):
    dialog.show()
    confirmed, dismissed = record(dialog.confirmed), record(dialog.dismissed)
    click(dialog.cancel_button)
    assert len(dismissed) == 1 and confirmed == []

def test_escape_dismisses(dialog):
    dialog.show()
    dismissed = record(dialog.dismissed)
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert len(dismissed) == 1

@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_enter_confirms(dialog, key):
    dialog.show()
    confirmed, dismissed = record(dialog.confirmed), record(dialog.dismissed)
    QTest.keyClick(dialog, key)
    assert len(confirmed) == 1 and dismissed == []

def test_enter_on_the_cancel_button_dismisses(dialog):
    dialog.show()
    dialog.activateWindow()
    dialog.cancel_button.setFocus()
    assert wait_until(dialog.cancel_button.hasFocus)
    confirmed, dismissed = record(dialog.confirmed), record(dialog.dismissed)
    QTest.keyClick(dialog, Qt.Key.Key_Return)
    assert len(dismissed) == 1 and confirmed == []

def test_enter_does_nothing_while_the_range_is_invalid(dialog):
    dialog.show()
    dialog.pages_field.setText("q")
    confirmed, dismissed = record(dialog.confirmed), record(dialog.dismissed)
    QTest.keyClick(dialog, Qt.Key.Key_Return)
    assert confirmed == [] and dismissed == []

def test_the_confirm_button_has_the_focus_when_it_opens(dialog):
    dialog.show()
    dialog.activateWindow()
    dialog.focus_default()
    assert wait_until(dialog.confirm_button.hasFocus)

def test_preparing_shows_the_page_name_in_full_as_a_tooltip(dialog):
    title = "Um título de página bem longo " * 8
    dialog.prepare(title)
    assert dialog.page_label.full_text == title
    assert dialog.page_label.toolTip() == title

def test_preparing_keeps_the_chosen_printer_while_it_exists(dialog):
    choose_printer(dialog, "Escritório")
    dialog.prepare("Outra")
    assert dialog.printer == "Escritório"

def test_preparing_goes_back_to_the_pdf_when_the_printer_is_gone(dialog, printers):
    choose_printer(dialog, "Sala")
    printers.remove("Sala")
    dialog.prepare("Outra")
    assert dialog.printer is None
    assert list(dialog.destination.buttons) == ["pdf", "printer:Escritório"]
    assert dialog.confirm_button.text() == "Salvar PDF"

def test_preparing_lists_a_printer_that_appeared(dialog, printers):
    printers.append("Nova")
    dialog.prepare("Outra")
    assert "printer:Nova" in dialog.destination.buttons

def test_a_long_printer_name_is_shortened_but_keeps_its_full_name(dialog, printers):
    name = "Impressora do departamento financeiro do segundo andar " * 3
    printers.append(name)
    dialog.prepare("")
    button = dialog.destination.buttons["printer:" + name]
    assert button.toolTip() == name
    assert button.text() != name and "…" in button.text()
    choose_printer(dialog, name)
    assert dialog.printer == name

def test_the_other_choices_survive_a_new_preparation(dialog):
    click(dialog.paper_row.buttons["legal"])
    dialog.pages_field.setText("2")
    dialog.prepare("Outra")
    assert dialog.options.paper == "legal"
    assert dialog.options.ranges == ((2, 2),)

def test_fit_to_keeps_the_width_between_the_limits(dialog):
    dialog.fit_to(5000, 5000)
    assert dialog.width() == MAX_WIDTH
    dialog.fit_to(100, 5000)
    assert dialog.width() == MIN_WIDTH
    dialog.fit_to(420, 5000)
    assert dialog.width() == 420

def test_fit_to_shrinks_the_body_when_the_window_is_short(dialog):
    dialog.fit_to(MAX_WIDTH, 5000)
    tall = dialog.height()
    dialog.fit_to(MAX_WIDTH, 360)
    assert dialog.height() < tall
    assert dialog.height() <= 360
    assert dialog.scroll.height() >= MIN_BODY_HEIGHT

def test_fit_to_never_goes_below_the_smallest_body(dialog):
    dialog.fit_to(MAX_WIDTH, 10)
    assert dialog.scroll.height() == MIN_BODY_HEIGHT

def test_the_whole_body_is_reachable_when_there_is_room(dialog):
    dialog.fit_to(MAX_WIDTH, 5000)
    dialog.show()
    QTest.qWait(50)
    assert dialog.scroll.verticalScrollBar().maximum() == 0

@pytest.mark.parametrize("code", [i18n.PT_BR, i18n.EN, i18n.ES])
@pytest.mark.parametrize("width", [MIN_WIDTH, 420, MAX_WIDTH])
def test_every_choice_stays_inside_the_card(app, printers, code, width):
    i18n.set_language(code)
    widget = build(printers)
    try:
        widget.fit_to(width, 5000)
        widget.show()
        QTest.qWait(50)
        viewport = widget.scroll.viewport()
        rows = (widget.paper_row, widget.orientation_row, widget.margins_row, widget.scale_row, widget.backgrounds_row)
        for row in rows:
            for button in row.buttons.values():
                corner = button.mapTo(viewport, button.rect().bottomRight())
                assert corner.x() <= viewport.rect().right()
    finally:
        widget.deleteLater()

@pytest.mark.parametrize("code", [i18n.PT_BR, i18n.EN, i18n.ES])
def test_every_scale_label_fits_its_button(app, printers, code):
    i18n.set_language(code)
    widget = build(printers)
    try:
        widget.show()
        QTest.qWait(50)
        for button in widget.scale_row.buttons.values():
            assert widget.fontMetrics().horizontalAdvance(button.text()) + 12 <= button.width()
    finally:
        widget.deleteLater()

@pytest.mark.parametrize(
    "code, title, confirm, pdf",
    [("en", "Print", "Save PDF", "Save as PDF"), ("es", "Imprimir", "Guardar PDF", "Guardar como PDF")],
)
def test_the_dialog_follows_the_language(app, printers, code, title, confirm, pdf):
    i18n.set_language(code)
    widget = build(printers)
    try:
        assert widget.title.text() == title
        assert widget.confirm_button.text() == confirm
        assert widget.destination.buttons["pdf"].text() == pdf
        assert widget.cancel_button.text() == tr("print.cancel")
        assert widget.pages_field.placeholderText() == tr("print.pages.placeholder")
    finally:
        widget.deleteLater()
