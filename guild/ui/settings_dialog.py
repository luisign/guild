from __future__ import annotations
from functools import partial
from pathlib import Path
from typing import Callable
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from guild.core.settings import (
    SCALES,
    STARTUP_BLANK,
    STARTUP_RESTORE,
    THEME_DARK,
    THEME_LIGHT,
    THEME_SYSTEM,
    Settings,
)
from guild.i18n import LANGUAGE_NAMES, tr
from guild.ui.download_toast import ElidedLabel
from guild.ui.glass import GlassFrame
from guild.utils.constants import SEARCH_ENGINES

MAX_WIDTH = 440
MIN_WIDTH = 340
CHOICE_HEIGHT = 32
COMPACT_WIDTH = 60
FOLDER_HEIGHT = 18
MIN_BODY_HEIGHT = 48

def theme_labels() -> dict[str, str]:
    return {
        THEME_SYSTEM: tr("settings.theme.system"),
        THEME_LIGHT: tr("settings.theme.light"),
        THEME_DARK: tr("settings.theme.dark"),
    }

def startup_labels() -> dict[str, str]:
    return {STARTUP_RESTORE: tr("settings.startup.restore"), STARTUP_BLANK: tr("settings.startup.blank")}

def language_labels() -> dict[str, str]:
    return dict(LANGUAGE_NAMES)

def scale_labels() -> dict[str, str]:
    return {str(percent): f"{percent}%" for percent in SCALES}

def pick_folder(parent: QWidget | None, start: Path) -> str | None:
    chosen = QFileDialog.getExistingDirectory(parent, tr("settings.downloads.picker"), str(start))
    return chosen or None

class ChoiceRow(QWidget):
    chosen = Signal(str)

    def __init__(self, options: dict[str, str], parent=None, compact: bool = False):
        super().__init__(parent)
        self.buttons: dict[str, QPushButton] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        for key, label in options.items():
            button = QPushButton(label)
            button.setObjectName("SettingsChoice")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(CHOICE_HEIGHT)
            if compact:
                button.setProperty("compact", True)
                button.setFixedWidth(COMPACT_WIDTH)
            button.clicked.connect(partial(self._on_clicked, key))
            self._group.addButton(button)
            self.buttons[key] = button
            layout.addWidget(button)
        layout.addStretch(1)

    @property
    def current(self) -> str | None:
        for key, button in self.buttons.items():
            if button.isChecked():
                return key
        return None

    def set_current(self, key: str) -> None:
        self.buttons[key].setChecked(True)

    def _on_clicked(self, key: str, _checked: bool = False) -> None:
        self.chosen.emit(key)

class SettingsDialog(GlassFrame):
    dismissed = Signal()
    clear_data_requested = Signal()
    logins_requested = Signal()

    def __init__(
        self,
        settings: Settings,
        private: bool = False,
        parent=None,
        choose_folder: Callable[[QWidget | None, Path], str | None] = pick_folder,
        logins: bool | None = None,
    ):
        super().__init__(parent, radius=14.0, solid=True)
        self.setObjectName("SettingsDialog")
        self._settings = settings
        self._choose_folder = choose_folder

        self.title = QLabel(tr("settings.title"))
        self.title.setObjectName("SettingsTitle")
        self.theme_row = ChoiceRow(theme_labels())
        self.language_row = ChoiceRow(language_labels())
        self.language_note = self._label(tr("settings.applies_next_start"), "SettingsNote")
        self.scale_row = ChoiceRow(scale_labels(), compact=True)
        self.scale_row.setToolTip(tr("settings.scale.tip"))
        self.scale_note = self._label(tr("settings.applies_next_start"), "SettingsNote")
        self.startup_row = ChoiceRow(startup_labels())
        self.startup_note = self._label(tr("settings.applies_next_start"), "SettingsNote")
        self.search_row = ChoiceRow({name: name for name in SEARCH_ENGINES})
        self.folder_label = ElidedLabel()
        self.folder_label.setObjectName("SettingsFolder")
        self.folder_label.setFixedHeight(FOLDER_HEIGHT)
        self.folder_button = self._button(tr("settings.downloads.change"))
        self.folder_reset_button = self._button(tr("settings.downloads.reset"))
        self.clear_button = self._button(tr("settings.privacy.clear"))
        self.clear_button.setEnabled(not private)
        if private:
            self.clear_button.setToolTip(tr("settings.privacy.clear_private_tip"))
        self.logins_button = self._button(tr("settings.privacy.logins"))
        self.logins_button.setEnabled(not private if logins is None else logins)
        if private:
            self.logins_button.setToolTip(tr("settings.privacy.clear_private_tip"))
        elif not self.logins_button.isEnabled():
            self.logins_button.setToolTip(tr("panel.unavailable"))
        self.close_button = self._button(tr("settings.close"))

        folder_buttons = QHBoxLayout()
        folder_buttons.setSpacing(8)
        folder_buttons.addWidget(self.folder_button)
        folder_buttons.addWidget(self.folder_reset_button)
        folder_buttons.addStretch(1)
        privacy = QVBoxLayout()
        privacy.setSpacing(6)
        for button in (self.clear_button, self.logins_button):
            line = QHBoxLayout()
            line.addWidget(button)
            line.addStretch(1)
            privacy.addLayout(line)

        self.body = QWidget()
        self.body.setObjectName("SettingsBody")
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(8)
        body.addWidget(self._label(tr("settings.theme.heading"), "SettingsHeading"))
        body.addWidget(self.theme_row)
        body.addSpacing(4)
        body.addWidget(self._label(tr("settings.language.heading"), "SettingsHeading"))
        body.addWidget(self.language_row)
        body.addWidget(self.language_note)
        body.addSpacing(4)
        body.addWidget(self._label(tr("settings.scale.heading"), "SettingsHeading"))
        body.addWidget(self.scale_row)
        body.addWidget(self.scale_note)
        body.addSpacing(4)
        body.addWidget(self._label(tr("settings.startup.heading"), "SettingsHeading"))
        body.addWidget(self.startup_row)
        body.addWidget(self.startup_note)
        body.addSpacing(4)
        body.addWidget(self._label(tr("settings.search.heading"), "SettingsHeading"))
        body.addWidget(self.search_row)
        body.addSpacing(4)
        body.addWidget(self._label(tr("settings.downloads.heading"), "SettingsHeading"))
        body.addWidget(self.folder_label)
        body.addLayout(folder_buttons)
        body.addSpacing(4)
        body.addWidget(self._label(tr("settings.privacy.heading"), "SettingsHeading"))
        body.addLayout(privacy)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("SettingsScroll")
        self.scroll.setWidget(self.body)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)

        footer = QHBoxLayout()
        footer.addStretch(1)
        footer.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(self.title)
        layout.addWidget(self.scroll)
        layout.addLayout(footer)

        self.theme_row.chosen.connect(self._settings.set_theme)
        self.language_row.chosen.connect(self._settings.set_language)
        self.scale_row.chosen.connect(self._choose_scale)
        self.startup_row.chosen.connect(self._settings.set_startup)
        self.search_row.chosen.connect(self._settings.set_search_engine)
        self.folder_button.clicked.connect(self._pick_folder)
        self.folder_reset_button.clicked.connect(self._reset_folder)
        self.clear_button.clicked.connect(self.clear_data_requested)
        self.logins_button.clicked.connect(self.logins_requested)
        self.close_button.clicked.connect(self.dismissed)
        self._settings.changed.connect(self._on_settings_changed)
        self.refresh()
        self.hide()

    @staticmethod
    def _label(text: str, name: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName(name)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        return label

    @staticmethod
    def _button(text: str) -> QPushButton:
        button = QPushButton(text)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    def refresh(self) -> None:
        settings = self._settings
        self.theme_row.set_current(settings.theme)
        self.language_row.set_current(settings.language)
        self.scale_row.set_current(str(settings.ui_scale))
        self.startup_row.set_current(settings.startup)
        self.search_row.set_current(settings.search_engine)
        folder = str(settings.download_folder())
        self.folder_label.set_full_text(folder)
        self.folder_label.setToolTip(folder)
        self.folder_reset_button.setVisible(settings.custom_download_folder() is not None)

    def fit_to(self, available_width: int, available_height: int | None = None) -> None:
        width = max(MIN_WIDTH, min(MAX_WIDTH, available_width))
        layout = self.layout()
        margins = layout.contentsMargins()
        fixed = (
            margins.top()
            + margins.bottom()
            + self.title.sizeHint().height()
            + self.close_button.sizeHint().height()
            + layout.spacing() * 2
        )
        outer = self._pad * 2 + self._shadow_dy
        natural = self.body.layout().sizeHint().height()
        body_height = natural
        if available_height is not None:
            body_height = min(natural, max(MIN_BODY_HEIGHT, available_height - outer - fixed))
        self.scroll.setFixedHeight(body_height)
        self.setFixedWidth(width)
        self.setFixedHeight(fixed + body_height + outer)

    def focus_default(self) -> None:
        self.close_button.setFocus()

    def _choose_scale(self, key: str) -> None:
        self._settings.set_ui_scale(int(key))

    def _on_settings_changed(self, _key: str) -> None:
        self.refresh()

    def _pick_folder(self) -> None:
        chosen = self._choose_folder(self.window(), self._settings.download_folder())
        if chosen:
            self._settings.set_download_folder(Path(chosen))

    def _reset_folder(self) -> None:
        self._settings.set_download_folder(None)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.dismissed.emit()
            return
        super().keyPressEvent(event)
