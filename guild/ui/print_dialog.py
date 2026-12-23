from __future__ import annotations
from typing import Callable
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from guild.core.printing import (
    DEFAULT_MARGINS,
    DEFAULT_ORIENTATION,
    DEFAULT_PAPER,
    DEFAULT_SCALE,
    MAX_COPIES,
    PrintOptions,
    available_printers,
    parse_ranges,
)
from guild.i18n import tr
from guild.ui.download_toast import ElidedLabel
from guild.ui.glass import GlassFrame
from guild.ui.settings_dialog import ChoiceRow

MAX_WIDTH = 440
MIN_WIDTH = 400
MIN_BODY_HEIGHT = 48
CHOICE_HEIGHT = 32
NAME_WIDTH = 330
PAGE_LABEL_HEIGHT = 18
PDF_KEY = "pdf"
PRINTER_PREFIX = "printer:"

def paper_labels() -> dict[str, str]:
    return {
        "a4": "A4",
        "a3": "A3",
        "a5": "A5",
        "letter": tr("print.paper.letter"),
        "legal": tr("print.paper.legal"),
    }

def orientation_labels() -> dict[str, str]:
    return {"portrait": tr("print.orientation.portrait"), "landscape": tr("print.orientation.landscape")}

def margin_labels() -> dict[str, str]:
    return {
        "default": tr("print.margins.default"),
        "minimal": tr("print.margins.minimal"),
        "none": tr("print.margins.none"),
    }

def scale_labels() -> dict[str, str]:
    return {"50": "50%", "75": "75%", "auto": tr("print.scale.auto"), "125": "125%", "150": "150%"}

def background_labels() -> dict[str, str]:
    return {"on": tr("print.backgrounds.on"), "off": tr("print.backgrounds.off")}

class ChoiceColumn(QWidget):
    chosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.buttons: dict[str, QPushButton] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)

    @property
    def current(self) -> str | None:
        for key, button in self.buttons.items():
            if button.isChecked():
                return key
        return None

    def set_options(self, options: dict[str, str], current: str) -> None:
        for button in self.buttons.values():
            self._group.removeButton(button)
            self._layout.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.buttons = {}
        for key, label in options.items():
            button = QPushButton(self.fontMetrics().elidedText(label, Qt.TextElideMode.ElideMiddle, NAME_WIDTH))
            button.setObjectName("SettingsChoice")
            button.setProperty("wide", True)
            button.setToolTip(label)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(CHOICE_HEIGHT)
            button.clicked.connect(lambda _checked=False, key=key: self.chosen.emit(key))
            self._group.addButton(button)
            self._layout.addWidget(button)
            self.buttons[key] = button
        self.buttons[current if current in self.buttons else next(iter(self.buttons))].setChecked(True)
        self.updateGeometry()

class CopiesRow(QWidget):
    changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._value = 1
        self.less_button = self._button("\u2212", tr("print.copies.less"))
        self.more_button = self._button("+", tr("print.copies.more"))
        self.value_label = QLabel("1")
        self.value_label.setObjectName("PrintCopies")
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.value_label.setMinimumWidth(36)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.less_button)
        layout.addWidget(self.value_label)
        layout.addWidget(self.more_button)
        layout.addStretch(1)
        self.less_button.clicked.connect(lambda: self.set_value(self._value - 1))
        self.more_button.clicked.connect(lambda: self.set_value(self._value + 1))
        self.set_value(1)

    @staticmethod
    def _button(text: str, tip: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("PrintStep")
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedSize(CHOICE_HEIGHT, CHOICE_HEIGHT)
        return button

    @property
    def value(self) -> int:
        return self._value

    def set_value(self, value: int) -> None:
        value = max(1, min(MAX_COPIES, value))
        self.less_button.setEnabled(value > 1)
        self.more_button.setEnabled(value < MAX_COPIES)
        if value == self._value and self.value_label.text() == str(value):
            return
        self._value = value
        self.value_label.setText(str(value))
        self.changed.emit(value)

class PrintDialog(GlassFrame):
    confirmed = Signal(object)
    dismissed = Signal()

    def __init__(self, parent=None, list_printers: Callable[[], list[str]] = available_printers):
        super().__init__(parent, radius=14.0, solid=True)
        self.setObjectName("PrintDialog")
        self._list_printers = list_printers
        self._printers: list[str] = []

        self.title = self._label(tr("print.title"), "SettingsTitle")
        self.page_label = ElidedLabel()
        self.page_label.setObjectName("PrintPage")
        self.page_label.setFixedHeight(PAGE_LABEL_HEIGHT)
        self.destination = ChoiceColumn()
        self.destination_note = self._label("", "SettingsNote")
        self.destination_note.setWordWrap(True)
        self.paper_row = ChoiceRow(paper_labels())
        self.orientation_row = ChoiceRow(orientation_labels())
        self.margins_row = ChoiceRow(margin_labels())
        self.scale_row = ChoiceRow(scale_labels(), compact=True)
        self.backgrounds_row = ChoiceRow(background_labels())
        self.pages_field = QLineEdit()
        self.pages_field.setObjectName("PrintPages")
        self.pages_field.setPlaceholderText(tr("print.pages.placeholder"))
        self.pages_error = self._label(tr("print.pages.invalid"), "PrintError")
        self.pages_error.setWordWrap(True)
        self.pages_error.hide()
        self.copies_heading = self._label(tr("print.copies.heading"), "SettingsHeading")
        self.copies = CopiesRow()
        self.cancel_button = QPushButton(tr("print.cancel"))
        self.confirm_button = QPushButton(tr("print.confirm_pdf"))
        self.confirm_button.setObjectName("PrintConfirm")
        for button in (self.cancel_button, self.confirm_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)

        self.paper_row.set_current(DEFAULT_PAPER)
        self.orientation_row.set_current(DEFAULT_ORIENTATION)
        self.margins_row.set_current(DEFAULT_MARGINS)
        self.scale_row.set_current(DEFAULT_SCALE)
        self.backgrounds_row.set_current("on")

        self.body = QWidget()
        self.body.setObjectName("SettingsBody")
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(8)
        body.addWidget(self._label(tr("print.destination.heading"), "SettingsHeading"))
        body.addWidget(self.destination)
        body.addWidget(self.destination_note)
        body.addSpacing(4)
        body.addWidget(self._label(tr("print.pages.heading"), "SettingsHeading"))
        body.addWidget(self.pages_field)
        body.addWidget(self.pages_error)
        body.addWidget(self.copies_heading)
        body.addWidget(self.copies)
        body.addSpacing(4)
        body.addWidget(self._label(tr("print.paper.heading"), "SettingsHeading"))
        body.addWidget(self.paper_row)
        body.addSpacing(4)
        body.addWidget(self._label(tr("print.orientation.heading"), "SettingsHeading"))
        body.addWidget(self.orientation_row)
        body.addSpacing(4)
        body.addWidget(self._label(tr("print.margins.heading"), "SettingsHeading"))
        body.addWidget(self.margins_row)
        body.addSpacing(4)
        body.addWidget(self._label(tr("print.scale.heading"), "SettingsHeading"))
        body.addWidget(self.scale_row)
        body.addSpacing(4)
        body.addWidget(self._label(tr("print.backgrounds.heading"), "SettingsHeading"))
        body.addWidget(self.backgrounds_row)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("SettingsScroll")
        self.scroll.setWidget(self.body)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addStretch(1)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.confirm_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(self.title)
        layout.addWidget(self.page_label)
        layout.addWidget(self.scroll)
        layout.addLayout(footer)

        self.destination.chosen.connect(lambda _key: self._sync())
        self.pages_field.textChanged.connect(lambda _text: self._sync())
        self.cancel_button.clicked.connect(self.dismissed)
        self.confirm_button.clicked.connect(self._confirm)
        self.prepare("")
        self.hide()

    @staticmethod
    def _label(text: str, name: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName(name)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        return label

    @property
    def printer(self) -> str | None:
        key = self.destination.current or PDF_KEY
        return key[len(PRINTER_PREFIX):] if key.startswith(PRINTER_PREFIX) else None

    @property
    def options(self) -> PrintOptions | None:
        ranges = parse_ranges(self.pages_field.text())
        if ranges is None:
            return None
        printer = self.printer
        return PrintOptions(
            printer=printer,
            paper=self.paper_row.current or DEFAULT_PAPER,
            orientation=self.orientation_row.current or DEFAULT_ORIENTATION,
            margins=self.margins_row.current or DEFAULT_MARGINS,
            scale=self.scale_row.current or DEFAULT_SCALE,
            backgrounds=self.backgrounds_row.current != "off",
            ranges=ranges,
            copies=self.copies.value if printer is not None else 1,
        )

    def prepare(self, page_title: str) -> None:
        self.page_label.set_full_text(page_title)
        self.page_label.setToolTip(page_title)
        self._printers = list(self._list_printers())
        options = {PDF_KEY: tr("print.destination.pdf")}
        for name in self._printers:
            options[PRINTER_PREFIX + name] = name
        self.destination.set_options(options, self.destination.current or PDF_KEY)
        self._sync()

    def _sync(self) -> None:
        printer = self.printer
        if not self._printers:
            self.destination_note.setText(tr("print.destination.none"))
            self.destination_note.show()
        elif printer is None:
            self.destination_note.setText(tr("print.destination.pdf_note"))
            self.destination_note.show()
        else:
            self.destination_note.hide()
        self.copies_heading.setVisible(printer is not None)
        self.copies.setVisible(printer is not None)
        self.confirm_button.setText(tr("print.confirm_pdf") if printer is None else tr("print.confirm_printer"))
        valid = parse_ranges(self.pages_field.text()) is not None
        self.pages_error.setVisible(not valid)
        self.confirm_button.setEnabled(valid)

    def _confirm(self) -> None:
        options = self.options
        if options is not None:
            self.confirmed.emit(options)

    def fit_to(self, available_width: int, available_height: int | None = None) -> None:
        width = max(MIN_WIDTH, min(MAX_WIDTH, available_width))
        layout = self.layout()
        margins = layout.contentsMargins()
        fixed = (
            margins.top()
            + margins.bottom()
            + self.title.sizeHint().height()
            + PAGE_LABEL_HEIGHT
            + self.confirm_button.sizeHint().height()
            + layout.spacing() * 3
        )
        outer = self._pad * 2 + self._shadow_dy
        inner = width - outer - margins.left() - margins.right() - 10
        natural = max(self.body.layout().sizeHint().height(), self.body.layout().heightForWidth(inner))
        body_height = natural
        if available_height is not None:
            body_height = min(natural, max(MIN_BODY_HEIGHT, available_height - outer - fixed))
        self.scroll.setFixedHeight(body_height)
        self.setFixedWidth(width)
        self.setFixedHeight(fixed + body_height + outer)

    def focus_default(self) -> None:
        self.confirm_button.setFocus()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.dismissed.emit()
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.cancel_button.hasFocus():
                self.dismissed.emit()
            elif self.confirm_button.isEnabled():
                self._confirm()
            event.accept()
            return
        super().keyPressEvent(event)
