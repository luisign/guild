from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QKeySequence, QPalette, QPixmap, QShortcut
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from guild.ui.browser_page import ERROR_CERTIFICATE, ERROR_NETWORK, BrowserPage
from guild.ui import icons, theme
from guild.ui.find_bar import FindBar
from guild.ui.glass import GlassFrame
from guild.utils.constants import APP_NAME, BLANK_URL
from guild.utils.security import ERROR, INSECURE, NEUTRAL, SECURE, security_state
from guild.utils.url_utils import DEFAULT_SEARCH_URL, resolve_input

_SECURITY_BADGES = {
    SECURE: ("", "Conexão segura (HTTPS)"),
    INSECURE: ("Não seguro", "Conexão não segura (HTTP): os dados não são criptografados"),
    ERROR: ("Certificado inválido", "O certificado do site foi rejeitado"),
}

class AddressBar(QLineEdit):

    restore_requested = Signal()
    focus_changed = Signal(bool)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.focus_changed.emit(True)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.focus_changed.emit(False)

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
        self.setStyleSheet(theme.stylesheet())

        self.back_button = self._make_button("back", "Voltar (Alt+←)")
        self.forward_button = self._make_button("forward", "Avançar (Alt+→)")
        self.reload_button = self._make_button("reload", "Atualizar (F5)")
        self.reload_button.setProperty("mode", "reload")

        self.map_button = QToolButton()
        self.map_button.setObjectName("MapButton")
        self.map_button.setText("Mapa")
        self.map_button.setToolTip("Mapa de navegação (em breve)")

        self.security_label = QLabel()
        self.security_label.setObjectName("SecurityBadge")
        self.security_label.hide()

        self.address = AddressBar()
        self.address.setPlaceholderText("Pesquisar ou digitar um endereço")
        palette = self.address.palette()
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme.PALETTE["text_secondary"]))
        self.address.setPalette(palette)

        self.star_button = self._make_button("star", "Adicionar aos favoritos (em breve)", size=18)

        self.address_field = QFrame()
        self.address_field.setObjectName("AddressField")
        self.address_field.setProperty("focused", False)
        field_layout = QHBoxLayout(self.address_field)
        field_layout.setContentsMargins(6, 4, 4, 4)
        field_layout.setSpacing(4)
        field_layout.addWidget(self.security_label)
        field_layout.addWidget(self.address, 1)
        field_layout.addWidget(self.star_button)

        self.menu_button = self._make_button("more", "Menu")
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_button.setMenu(self._build_menu())

        self.top_bar = GlassFrame(radius=14.0)
        self.top_bar.setObjectName("TopBar")
        bar = QHBoxLayout(self.top_bar)
        bar.setContentsMargins(8, 6, 8, 6)
        bar.setSpacing(4)
        bar.addWidget(self.back_button)
        bar.addWidget(self.forward_button)
        bar.addWidget(self.reload_button)
        bar.addWidget(self.map_button)
        bar.addSpacing(6)
        bar.addWidget(self.address_field, 1)
        bar.addSpacing(2)
        bar.addWidget(self.menu_button)

        layout = QVBoxLayout()
        layout.setContentsMargins(2, 2, 2, 0)
        layout.setSpacing(0)
        layout.addWidget(self.top_bar)
        layout.addWidget(self.view, 1)

        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

        self.find_bar = FindBar(central)
        self.find_bar.enable_backdrop(self.view)
        self.view.installEventFilter(self)

    def _build_menu(self) -> QMenu:
        menu = QMenu(self)
        entries = [
            ("Histórico\tCtrl+H", None),
            ("Favoritos\tCtrl+Shift+O", None),
            None,
            ("Localizar na página\tCtrl+F", self.open_find_bar),
            None,
            ("Nova janela privada\tCtrl+Shift+N", None),
            None,
            ("Configurações\tCtrl+,", None),
        ]
        for entry in entries:
            if entry is None:
                menu.addSeparator()
                continue
            text, slot = entry
            action = menu.addAction(text)
            if slot is None:
                action.setEnabled(False)
            else:
                action.triggered.connect(slot)
        return menu

    @staticmethod
    def _make_button(icon_name: str, tooltip: str, size: int = 20) -> QToolButton:
        button = QToolButton()
        button.setIcon(icons.icon(icon_name, size))
        button.setIconSize(QSize(size, size))
        button.setToolTip(tooltip)
        return button

    def _connect_signals(self) -> None:
        self.address.returnPressed.connect(lambda: self.navigate(self.address.text()))
        self.address.restore_requested.connect(self._restore_address_text)
        self.address.focus_changed.connect(self._on_address_focus_changed)

        self.back_button.clicked.connect(self.view.back)
        self.forward_button.clicked.connect(self.view.forward)
        self.reload_button.clicked.connect(self._reload_or_stop)

        self.find_bar.find_requested.connect(self._find)
        self.find_bar.closed.connect(self._on_find_closed)
        self.page.findTextFinished.connect(self._on_find_finished)
        self.page.error_changed.connect(self._update_security)
        self.page.scrollPositionChanged.connect(self._on_scrolled)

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

    def _on_scrolled(self, _position) -> None:
        if self.find_bar.backdrop is not None and self.find_bar.isVisible():
            self.find_bar.backdrop.kick()

    def _on_find_closed(self) -> None:
        self.page.findText("")
        self.view.setFocus()

    def _place_find_bar(self) -> None:
        self.find_bar.adjustSize()
        geometry = self.view.geometry()
        x = max(geometry.left(), geometry.right() - self.find_bar.width() - 16)
        self.find_bar.move(x, geometry.top() + 12)
        self.find_bar.raise_()
        if self.find_bar.backdrop is not None and self.find_bar.isVisible():
            self.find_bar.backdrop.kick()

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
        self._set_reload_mode("stop", "Interromper")
        self.find_bar.clear_result()
        self._update_nav_buttons()

    def _on_load_finished(self, _ok: bool) -> None:
        self._loading = False
        self._set_reload_mode("reload", "Atualizar (F5)")
        self._update_nav_buttons()
        self._update_security()
        if self.find_bar.isVisible():
            self.find_bar.raise_()

    def _set_reload_mode(self, mode: str, tooltip: str) -> None:
        self.reload_button.setProperty("mode", mode)
        self.reload_button.setIcon(icons.icon(mode))
        self.reload_button.setToolTip(tooltip)

    def _on_address_focus_changed(self, focused: bool) -> None:
        self.address_field.setProperty("focused", focused)
        style = self.address_field.style()
        style.unpolish(self.address_field)
        style.polish(self.address_field)

    def _update_security(self) -> None:
        state = security_state(
            self.view.url().scheme(),
            certificate_rejected=self.page.error_kind == ERROR_CERTIFICATE,
            load_failed=self.page.error_kind == ERROR_NETWORK,
        )
        if state == NEUTRAL:
            self.security_label.hide()
            return
        text, tooltip = _SECURITY_BADGES[state]
        self.security_label.setProperty("state", state)
        if text:
            self.security_label.setPixmap(QPixmap())
            self.security_label.setText(text)
        else:  # conexão segura: só o cadeado
            self.security_label.setText("")
            self.security_label.setPixmap(icons.pixmap("lock", theme.PALETTE["secure"], 16))
        self.security_label.setToolTip(tooltip)
        style = self.security_label.style()
        style.unpolish(self.security_label)
        style.polish(self.security_label)
        self.security_label.show()

    def _update_nav_buttons(self) -> None:
        history = self.view.history()
        self.back_button.setEnabled(history.canGoBack())
        self.forward_button.setEnabled(history.canGoForward())
