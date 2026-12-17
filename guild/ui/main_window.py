from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from guild.utils.constants import APP_NAME, BLANK_URL
from guild.utils.url_utils import DEFAULT_SEARCH_URL, resolve_input

class AddressBar(QLineEdit):

    restore_requested = Signal()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.restore_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

class MainWindow(QMainWindow):
    def __init__(self, start_url: str = BLANK_URL, search_template: str = DEFAULT_SEARCH_URL):
        super().__init__()
        self._search_template = search_template
        self._loading = False

        self.setWindowTitle(APP_NAME)
        self.resize(1200, 800)

        self.view = QWebEngineView(self)
        self._build_ui()
        self._connect_signals()
        self._install_shortcuts()
        self._update_nav_buttons()

        self.view.load(QUrl(start_url))
        if start_url == BLANK_URL:
            QTimer.singleShot(0, self.focus_address_bar)

    def _build_ui(self) -> None:
        self.back_button = self._make_button("←", "Voltar (Alt+←)")
        self.forward_button = self._make_button("→", "Avançar (Alt+→)")
        self.reload_button = self._make_button("↻", "Atualizar (F5)")

        self.address = AddressBar()
        self.address.setPlaceholderText("Pesquisar ou digitar um endereço")
        self.address.setClearButtonEnabled(True)

        bar = QHBoxLayout()
        bar.setContentsMargins(8, 8, 8, 8)
        bar.setSpacing(6)
        bar.addWidget(self.back_button)
        bar.addWidget(self.forward_button)
        bar.addWidget(self.reload_button)
        bar.addWidget(self.address, 1)

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(bar)
        layout.addWidget(self.view, 1)

        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

    @staticmethod
    def _make_button(text: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setText(text)
        button.setToolTip(tooltip)
        button.setAutoRaise(True)
        button.setMinimumWidth(32)
        return button

    def _connect_signals(self) -> None:
        self.address.returnPressed.connect(lambda: self.navigate(self.address.text()))
        self.address.restore_requested.connect(self._restore_address_text)

        self.back_button.clicked.connect(self.view.back)
        self.forward_button.clicked.connect(self.view.forward)
        self.reload_button.clicked.connect(self._reload_or_stop)

        self.view.urlChanged.connect(self._on_url_changed)
        self.view.titleChanged.connect(self._on_title_changed)
        self.view.loadStarted.connect(self._on_load_started)
        self.view.loadFinished.connect(self._on_load_finished)

    def _install_shortcuts(self) -> None:
        bindings = {
            "Ctrl+L": self.focus_address_bar,
            "F5": self.view.reload,
            "Ctrl+R": self.view.reload,
            "Alt+Left": self.view.back,
            "Alt+Right": self.view.forward,
            "F11": self.toggle_fullscreen,
            "Ctrl+Q": QApplication.quit,
        }
        for sequence, slot in bindings.items():
            QShortcut(QKeySequence(sequence), self, activated=slot)

    def navigate(self, text: str) -> None:
        url = resolve_input(text, self._search_template)
        if url is None:
            return
        self.view.load(QUrl(url))
        self.view.setFocus()

    def focus_address_bar(self) -> None:
        self.address.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.address.selectAll()

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _reload_or_stop(self) -> None:
        if self._loading:
            self.view.stop()
        else:
            self.view.reload()

    def _current_address_text(self) -> str:
        url = self.view.url()
        if url.isEmpty() or url.toString() == BLANK_URL:
            return ""
        return url.toDisplayString()

    def _restore_address_text(self) -> None:
        self.address.setText(self._current_address_text())
        self.address.selectAll()

    def _on_url_changed(self, _url: QUrl) -> None:
        if not self.address.hasFocus():
            self.address.setText(self._current_address_text())
            self.address.setCursorPosition(0)
        self._update_nav_buttons()

    def _on_title_changed(self, title: str) -> None:
        self.setWindowTitle(f"{title} — {APP_NAME}" if title else APP_NAME)

    def _on_load_started(self) -> None:
        self._loading = True
        self.reload_button.setText("✕")
        self.reload_button.setToolTip("Interromper")
        self._update_nav_buttons()

    def _on_load_finished(self, _ok: bool) -> None:
        self._loading = False
        self.reload_button.setText("↻")
        self.reload_button.setToolTip("Atualizar (F5)")
        self._update_nav_buttons()

    def _update_nav_buttons(self) -> None:
        history = self.view.history()
        self.back_button.setEnabled(history.canGoBack())
        self.forward_button.setEnabled(history.canGoForward())
