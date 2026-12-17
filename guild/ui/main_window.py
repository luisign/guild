from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from guild.ui.browser_page import ERROR_CERTIFICATE, ERROR_NETWORK, BrowserPage
from guild.ui.find_bar import FindBar
from guild.utils.constants import APP_NAME, BLANK_URL
from guild.utils.security import ERROR, INSECURE, NEUTRAL, SECURE, security_state
from guild.utils.url_utils import DEFAULT_SEARCH_URL, resolve_input

_SECURITY_BADGES = {
    SECURE: ("HTTPS", "Conexão segura (HTTPS)", "#1b6e3c"),
    INSECURE: ("HTTP", "Conexão não segura (HTTP): os dados não são criptografados", "#a15c00"),
    ERROR: ("ERRO", "O certificado do site foi rejeitado", "#b3261e"),
}

class AddressBar(QLineEdit):

    restore_requested = Signal()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.restore_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

class MainWindow(QMainWindow):
    def __init__(
        self,
        start_url: str = BLANK_URL,
        search_template: str = DEFAULT_SEARCH_URL,
        profile: QWebEngineProfile | None = None,
    ):
        super().__init__()
        self._search_template = search_template
        self._loading = False

        self.setWindowTitle(APP_NAME)
        self.resize(1200, 800)

        self.view = QWebEngineView(self)
        self.page = BrowserPage(profile, self.view)
        self.view.setPage(self.page)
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

        self.security_label = QLabel()
        self.security_label.setContentsMargins(6, 0, 6, 0)
        self.security_label.hide()

        self.address = AddressBar()
        self.address.setPlaceholderText("Pesquisar ou digitar um endereço")
        self.address.setClearButtonEnabled(True)

        bar = QHBoxLayout()
        bar.setContentsMargins(8, 8, 8, 8)
        bar.setSpacing(6)
        bar.addWidget(self.back_button)
        bar.addWidget(self.forward_button)
        bar.addWidget(self.reload_button)
        bar.addWidget(self.security_label)
        bar.addWidget(self.address, 1)

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(bar)
        layout.addWidget(self.view, 1)

        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

        self.find_bar = FindBar(central)
        self.view.installEventFilter(self)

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

        self.find_bar.find_requested.connect(self._find)
        self.find_bar.closed.connect(self._on_find_closed)
        self.page.findTextFinished.connect(self._on_find_finished)
        self.page.error_changed.connect(self._update_security)

        self.view.urlChanged.connect(self._on_url_changed)
        self.view.titleChanged.connect(self._on_title_changed)
        self.view.loadStarted.connect(self._on_load_started)
        self.view.loadFinished.connect(self._on_load_finished)

    def _install_shortcuts(self) -> None:
        bindings = {
            "Ctrl+L": self.focus_address_bar,
            "F5": self.view.reload,
            "Ctrl+R": self.view.reload,
            "Ctrl+F": self.open_find_bar,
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

    def open_find_bar(self) -> None:
        self._place_find_bar()
        self.find_bar.open_bar()

    def _find(self, text: str, backwards: bool) -> None:
        flags = QWebEnginePage.FindFlag.FindBackward if backwards else QWebEnginePage.FindFlag(0)
        self.page.findText(text, flags)
        if not text:
            self.find_bar.set_result(0, 0)

    def _on_find_finished(self, result) -> None:
        self.find_bar.set_result(result.activeMatch(), result.numberOfMatches())

    def _on_find_closed(self) -> None:
        self.page.findText("")
        self.view.setFocus()

    def _place_find_bar(self) -> None:
        self.find_bar.adjustSize()
        geometry = self.view.geometry()
        x = max(geometry.left(), geometry.right() - self.find_bar.width() - 16)
        self.find_bar.move(x, geometry.top() + 12)
        self.find_bar.raise_()

    def eventFilter(self, watched, event):
        if watched is self.view and event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            if self.find_bar.isVisible():
                self._place_find_bar()
        return super().eventFilter(watched, event)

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
        self._update_security()

    def _on_title_changed(self, title: str) -> None:
        self.setWindowTitle(f"{title} — {APP_NAME}" if title else APP_NAME)

    def _on_load_started(self) -> None:
        self._loading = True
        self.reload_button.setText("✕")
        self.reload_button.setToolTip("Interromper")
        self.find_bar.clear_result()
        self._update_nav_buttons()

    def _on_load_finished(self, _ok: bool) -> None:
        self._loading = False
        self.reload_button.setText("↻")
        self.reload_button.setToolTip("Atualizar (F5)")
        self._update_nav_buttons()
        self._update_security()
        if self.find_bar.isVisible():
            self.find_bar.raise_()

    def _update_security(self) -> None:
        state = security_state(
            self.view.url().scheme(),
            certificate_rejected=self.page.error_kind == ERROR_CERTIFICATE,
            load_failed=self.page.error_kind == ERROR_NETWORK,
        )
        if state == NEUTRAL:
            self.security_label.hide()
            return
        text, tooltip, color = _SECURITY_BADGES[state]
        self.security_label.setText(text)
        self.security_label.setToolTip(tooltip)
        self.security_label.setStyleSheet(f"color: {color}; font-weight: 600;")
        self.security_label.setProperty("state", state)
        self.security_label.show()

    def _update_nav_buttons(self) -> None:
        history = self.view.history()
        self.back_button.setEnabled(history.canGoBack())
        self.forward_button.setEnabled(history.canGoForward())
