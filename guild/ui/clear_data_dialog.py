from __future__ import annotations
from functools import partial
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from guild.core.data_cleaner import (
    ALL_KINDS,
    ALL_TIME,
    COOKIES,
    DAY,
    HOUR,
    MONTH,
    PERIODS,
    WEEK,
    WHOLE_PERIOD_KINDS,
)
from guild.i18n import tr
from guild.ui.glass import GlassFrame

MAX_WIDTH = 440
MIN_WIDTH = 400
MIN_BODY_HEIGHT = 48
CHOICE_HEIGHT = 32
COLUMN_GAP = 12
CHOICE_PADDING = 28

CONFIRM = "confirm"
DONE = "done"
FAILED = "failed"

def period_labels() -> dict[str, str]:
    return {
        HOUR: tr("clear.period.hour"),
        DAY: tr("clear.period.day"),
        WEEK: tr("clear.period.week"),
        MONTH: tr("clear.period.month"),
        ALL_TIME: tr("clear.period.all"),
    }

def kind_labels() -> dict[str, str]:
    return {kind: tr(f"clear.kind.{kind}") for kind in ALL_KINDS}

class ClearDataDialog(GlassFrame):
    confirmed = Signal()
    dismissed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, radius=14.0, solid=True)
        self.setObjectName("ClearDataDialog")
        self._state = CONFIRM
        self._busy = False
        self._marks = dict.fromkeys(ALL_KINDS, True)
        self._labels: dict[QPushButton, str] = {}

        self.title = QLabel(tr("clear.title"))
        self.title.setObjectName("ClearDataTitle")
        self.body = QLabel(tr("clear.body"))
        self.body.setObjectName("ClearDataBody")
        self.body.setWordWrap(True)
        self.note = QLabel(tr("clear.note"))
        self.note.setObjectName("ClearDataNote")
        self.note.setWordWrap(True)
        self.period_note = QLabel(tr("clear.period_note"))
        self.period_note.setObjectName("SettingsNote")
        self.period_note.setWordWrap(True)
        self.signout_note = QLabel(tr("clear.signout"))
        self.signout_note.setObjectName("SettingsNote")
        self.signout_note.setWordWrap(True)
        for label in (self.title, self.body, self.note, self.period_note, self.signout_note):
            label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)

        self._period_group = QButtonGroup(self)
        self._period_group.setExclusive(True)
        self.period_buttons = self._buttons(period_labels(), checkable_group=self._period_group)
        self.kind_buttons = self._buttons(kind_labels())
        self.period_buttons[ALL_TIME].setChecked(True)
        for key, button in self.period_buttons.items():
            button.clicked.connect(partial(self._on_period_clicked, key))
        for key, button in self.kind_buttons.items():
            button.clicked.connect(partial(self._on_kind_clicked, key))

        columns = QHBoxLayout()
        columns.setSpacing(COLUMN_GAP)
        columns.addLayout(self._column(tr("clear.period.heading"), self.period_buttons), 1)
        columns.addLayout(self._column(tr("clear.kinds.heading"), self.kind_buttons), 1)

        self.options = QWidget()
        self.options.setObjectName("SettingsBody")
        options = QVBoxLayout(self.options)
        options.setContentsMargins(0, 0, 0, 0)
        options.setSpacing(8)
        options.addLayout(columns)
        options.addWidget(self.period_note)
        options.addWidget(self.signout_note)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("SettingsScroll")
        self.scroll.setWidget(self.options)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)

        self.cancel_button = QPushButton(tr("clear.cancel"))
        self.confirm_button = QPushButton(tr("clear.confirm"))
        self.confirm_button.setObjectName("ClearDataConfirm")
        for button in (self.cancel_button, self.confirm_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.confirm_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(self.title)
        layout.addWidget(self.body)
        layout.addWidget(self.scroll)
        layout.addWidget(self.note)
        layout.addSpacing(4)
        layout.addLayout(buttons)

        self.cancel_button.clicked.connect(self.dismissed)
        self.confirm_button.clicked.connect(self._on_confirm_clicked)
        self._sync()
        self.hide()

    def _buttons(self, labels: dict[str, str], checkable_group: QButtonGroup | None = None) -> dict[str, QPushButton]:
        buttons = {}
        for key, label in labels.items():
            button = QPushButton(label)
            button.setObjectName("SettingsChoice")
            button.setProperty("wide", True)
            button.setCheckable(True)
            button.setToolTip(label)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(CHOICE_HEIGHT)
            if checkable_group is not None:
                checkable_group.addButton(button)
            self._labels[button] = label
            buttons[key] = button
        return buttons

    @staticmethod
    def _column(heading: str, buttons: dict[str, QPushButton]) -> QVBoxLayout:
        column = QVBoxLayout()
        column.setSpacing(6)
        label = QLabel(heading)
        label.setObjectName("SettingsHeading")
        label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        column.addWidget(label)
        for button in buttons.values():
            column.addWidget(button)
        column.addStretch(1)
        return column

    @property
    def state(self) -> str:
        return self._state

    @property
    def period(self) -> str:
        for key in PERIODS:
            if self.period_buttons[key].isChecked():
                return key
        return HOUR

    @property
    def kinds(self) -> tuple[str, ...]:
        return tuple(kind for kind in ALL_KINDS if self.kind_buttons[kind].isChecked())

    def show_confirmation(self) -> None:
        self._state = CONFIRM
        self._busy = False
        self._marks = dict.fromkeys(ALL_KINDS, True)
        self.period_buttons[ALL_TIME].setChecked(True)
        self.title.setText(tr("clear.title"))
        self.body.setText(tr("clear.body"))
        self.scroll.show()
        self.note.show()
        self.cancel_button.setText(tr("clear.cancel"))
        self.confirm_button.show()
        self._sync()

    def show_result(self, failed: list[str]) -> None:
        self.scroll.hide()
        self.note.hide()
        self.confirm_button.hide()
        self.cancel_button.setText(tr("clear.close"))
        if failed:
            self._state = FAILED
            self.title.setText(tr("clear.failed_title"))
            items = ", ".join(tr(f"clear.item.{name}") for name in failed)
            self.body.setText(tr("clear.failed_body", items=items))
        else:
            self._state = DONE
            self.title.setText(tr("clear.done_title"))
            items = ", ".join(tr(f"clear.item.{name}") for name in self.kinds)
            self.body.setText(tr("clear.done_body", items=items, period=period_labels()[self.period]))

    def fit_to(self, available_width: int, available_height: int | None = None) -> None:
        self.ensurePolished()
        for child in self.findChildren(QWidget):
            child.ensurePolished()
        width = max(MIN_WIDTH, min(MAX_WIDTH, available_width))
        layout = self.layout()
        margins = layout.contentsMargins()
        spacing = layout.spacing()
        inner = width - self._pad * 2 - margins.left() - margins.right()
        self._elide(inner)
        fixed = (
            margins.top()
            + margins.bottom()
            + self.title.sizeHint().height()
            + spacing
            + self.body.heightForWidth(inner)
            + 4
            + spacing
            + self.confirm_button.sizeHint().height()
        )
        if self.note.isVisibleTo(self):
            fixed += spacing + self.note.heightForWidth(inner)
        outer = self._pad * 2 + self._shadow_dy
        scroll_height = 0
        if self.scroll.isVisibleTo(self):
            options = self.options.layout()
            natural = max(options.sizeHint().height(), options.heightForWidth(inner))
            scroll_height = natural
            if available_height is not None:
                scroll_height = min(natural, max(MIN_BODY_HEIGHT, available_height - outer - fixed - spacing))
            self.scroll.setFixedHeight(scroll_height)
            fixed += spacing + scroll_height
        self.setFixedWidth(width)
        self.setFixedHeight(fixed + outer)

    def focus_default(self) -> None:
        self.cancel_button.setFocus()

    def _elide(self, inner: int) -> None:
        text_width = max(20, (inner - COLUMN_GAP) // 2 - CHOICE_PADDING)
        for button, label in self._labels.items():
            button.setText(button.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, text_width))

    def _sync(self) -> None:
        limited = self.period != ALL_TIME
        for kind, button in self.kind_buttons.items():
            locked = limited and kind in WHOLE_PERIOD_KINDS
            button.setEnabled(not locked)
            button.setChecked(not locked and self._marks[kind])
        self.period_note.setVisible(limited)
        self.signout_note.setVisible(COOKIES in self.kinds)
        self.confirm_button.setEnabled(not self._busy and bool(self.kinds))

    def _on_period_clicked(self, _key: str, _checked: bool = False) -> None:
        self._sync()

    def _on_kind_clicked(self, kind: str, _checked: bool = False) -> None:
        self._marks[kind] = self.kind_buttons[kind].isChecked()
        self._sync()

    def _on_confirm_clicked(self) -> None:
        self._busy = True
        self.confirm_button.setEnabled(False)
        self.confirmed.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.dismissed.emit()
            event.accept()
            return
        super().keyPressEvent(event)
