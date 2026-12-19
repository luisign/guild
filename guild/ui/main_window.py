from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QKeySequence, QPalette, QPixmap, QShortcut
from PySide6.QtWebEngineCore import QWebEngineNewWindowRequest, QWebEnginePage, QWebEngineProfile
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from guild.core.page_manager import PageManager
from guild.core.session import SessionSnapshot
from guild.ui.browser_page import ERROR_CERTIFICATE, ERROR_NETWORK
from guild.ui import icons, theme
from guild.ui.find_bar import FindBar
from guild.ui.map_button import MapButton
from guild.ui.map_view import MapView
from guild.ui.window_chrome import DragArea, TopBar, WindowChrome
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
    new_window_requested = Signal(object)
    closed = Signal(object)

    def __init__(
        self,
        start_url: str = BLANK_URL,
        search_template: str = DEFAULT_SEARCH_URL,
        profile: QWebEngineProfile | None = None,
        start_request: QWebEngineNewWindowRequest | None = None,
        session: SessionSnapshot | None = None,
    ):
        super().__init__()
        self._search_template = search_template
        self._loading = False

        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setWindowTitle(APP_NAME)
        self.resize(1200, 800)

        self.manager = PageManager(profile, self)
        self._build_ui()
        self._connect_signals()
        self._install_shortcuts()

        if start_request is not None:
            self.manager.open_page(start_request.requestedUrl().toString(), load=False)
            start_request.openIn(self.manager.current_page)
        elif session is not None and self.manager.restore(session):
            if start_url != BLANK_URL:
                self.manager.open_page(start_url)
        else:
            self.manager.open_page(start_url)
            if start_url == BLANK_URL:
                QTimer.singleShot(0, self, self.focus_address_bar)

    @property
    def view(self):
        return self.manager.current_view

    @property
    def page(self):
        return self.manager.current_page

    def _build_ui(self) -> None:
        self.setStyleSheet(theme.stylesheet())

        self.back_button = self._make_button("back", "Voltar (Alt+←)")
        self.forward_button = self._make_button("forward", "Avançar (Alt+→)")
        self.reload_button = self._make_button("reload", "Atualizar (F5)")
        self.reload_button.setProperty("mode", "reload")

        self.map_button = MapButton()
        self.map_button.setObjectName("MapButton")
        self.map_button.setIcon(icons.icon("map", 20))
        self.map_button.setIconSize(QSize(20, 20))
        self.map_button.setAccessibleName("Mapa de navegação")
        self.map_button.setCheckable(True)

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

        self.top_bar = TopBar(radius=14.0)
        self.top_bar.setObjectName("TopBar")
        bar = QHBoxLayout(self.top_bar)
        bar.setContentsMargins(8, 6, 8, 6)
        bar.setSpacing(4)
        bar.addWidget(self.back_button)
        bar.addWidget(self.forward_button)
        bar.addWidget(self.reload_button)
        bar.addWidget(self.map_button)
        bar.addWidget(DragArea())
        bar.addWidget(self.address_field, 1)
        bar.addWidget(DragArea())
        bar.addWidget(self.menu_button)
        bar.addSpacing(6)
        self.chrome = WindowChrome(self, self.top_bar)
        bar.addWidget(self.chrome.controls)

        layout = QVBoxLayout()
        layout.setContentsMargins(2, 2, 2, 0)
        layout.setSpacing(0)
        layout.addWidget(self.top_bar)
        self.map_view = MapView(self.manager)
        self.content = QStackedWidget()
        self.content.addWidget(self.manager.stack)
        self.content.addWidget(self.map_view)
        layout.addWidget(self.content, 1)

        central = QWidget()
        central.setObjectName("WindowBody")
        central.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        central.setLayout(layout)
        self.setCentralWidget(self.chrome.wrap(central))

        self.find_bar = FindBar(central)
        self.manager.stack.installEventFilter(self)

    def _build_menu(self) -> QMenu:
        menu = QMenu(self)
        entries = [
            ("Histórico\tCtrl+H", None),
            ("Favoritos\tCtrl+Shift+O", None),
            None,
            ("Localizar na página\tCtrl+F", self.open_find_bar),
            None,
            ("Nova janela\tCtrl+N", self.open_new_window),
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

        self.back_button.clicked.connect(lambda: self.view.back())
        self.forward_button.clicked.connect(lambda: self.view.forward())
        self.reload_button.clicked.connect(self._reload_or_stop)
        self.map_button.clicked.connect(self.toggle_map)
        self.map_view.node_activated.connect(self._on_map_node_chosen)
        self.map_view.back_requested.connect(self.close_map)
        self.map_view.new_page_requested.connect(self._on_map_new_page)

        self.find_bar.find_requested.connect(self._find)
        self.find_bar.closed.connect(self._on_find_closed)

        manager = self.manager
        manager.active_changed.connect(self._on_active_changed)
        manager.unseen_changed.connect(self._update_map_dot)
        manager.url_changed.connect(lambda i, url: self._if_active(i, self._on_url_changed, url))
        manager.title_changed.connect(lambda i, title: self._if_active(i, self._on_title_changed, title))
        manager.load_started.connect(lambda i: self._if_active(i, self._on_load_started))
        manager.load_finished.connect(lambda i, ok: self._if_active(i, self._on_load_finished, ok))
        manager.error_changed.connect(lambda i: self._if_active(i, self._update_security))
        manager.find_finished.connect(lambda i, result: self._if_active(i, self._on_find_finished, result))
        manager.window_requested.connect(self.new_window_requested)

    def _update_map_dot(self) -> None:
        self.map_button.set_unseen(self.manager.graph.has_unseen)

    def _if_active(self, node_id: int, handler, *args) -> None:
        if node_id == self.manager.current_id:
            handler(*args)

    def _install_shortcuts(self) -> None:
        bindings = {
            "Ctrl+L": self.focus_address_bar,
            "F5": lambda: self._page_command("reload"),
            "Ctrl+R": lambda: self._page_command("reload"),
            "Ctrl+F": self.open_find_bar,
            "Alt+Left": lambda: self._page_command("back"),
            "Alt+Right": lambda: self._page_command("forward"),
            "F11": self.toggle_fullscreen,
            "Ctrl+Q": QApplication.quit,
            "Ctrl+M": self.toggle_map,
            "Ctrl+T": self.new_page,
            "Ctrl+N": self.open_new_window,
            "Ctrl+W": self.close_current_page,
            "Ctrl+Tab": lambda: self.manager.activate_neighbor(1),
            "Ctrl+Shift+Tab": lambda: self.manager.activate_neighbor(-1),
        }
        self.shortcuts = {}
        for sequence, slot in bindings.items():
            shortcut = QShortcut(QKeySequence(sequence), self, activated=slot)
            shortcut.setAutoRepeat(False)
            self.shortcuts[sequence] = shortcut

    def navigate(self, text: str) -> None:
        url = resolve_input(text, self._search_template)
        if url is None:
            return
        self.view.load(QUrl(url))
        self.view.setFocus()

    def open_new_window(self) -> None:
        self.new_window_requested.emit(None)

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
        if event.isAccepted():
            self.closed.emit(self)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.chrome.layout_grips()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.chrome.layout_grips()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "chrome"):
            self.chrome.sync()

    def new_page(self, position: tuple[float, float] | None = None) -> None:
        self.manager.open_page(BLANK_URL, position=position)
        self.focus_address_bar()

    def _on_map_new_page(self, scene_pos) -> None:
        self.new_page((scene_pos.x(), scene_pos.y()))

    def close_current_page(self) -> None:
        if self.manager.current_id is not None:
            self.manager.close_page(self.manager.current_id)

    @property
    def in_map_mode(self) -> bool:
        return self.content.currentWidget() is self.map_view

    def toggle_map(self) -> None:
        if self.in_map_mode:
            self.close_map()
        else:
            self.open_map()

    def open_map(self) -> None:
        if self.in_map_mode:
            return
        self.find_bar.close_bar()
        self.content.setCurrentWidget(self.map_view)
        self.map_view.open()
        self.map_button.setChecked(True)
        self._update_nav_buttons()

    def close_map(self, focus_page: bool = True) -> None:
        if not self.in_map_mode:
            return
        self.content.setCurrentWidget(self.manager.stack)
        self.map_button.setChecked(False)
        self._update_nav_buttons()
        if focus_page:
            self.view.setFocus()

    def _on_map_node_chosen(self, node_id: int) -> None:
        self.manager.activate(node_id)
        self.close_map()

    def _page_command(self, name: str) -> None:
        if not self.in_map_mode:
            getattr(self.view, name)()

    def focus_address_bar(self) -> None:
        self.close_map(focus_page=False)
        self.address.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.address.selectAll()

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def open_find_bar(self) -> None:
        if self.in_map_mode:
            return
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
        geometry = self.manager.stack.geometry()
        x = max(geometry.left(), geometry.right() - self.find_bar.width() - 16)
        self.find_bar.move(x, geometry.top() + 12)
        self.find_bar.raise_()

    def eventFilter(self, watched, event):
        if watched is self.manager.stack and event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            if self.find_bar.isVisible():
                self._place_find_bar()
        return super().eventFilter(watched, event)

    def _on_active_changed(self, node_id: int, previous_id) -> None:
        if self.find_bar.isVisible():
            if previous_id is not None and previous_id in self.manager.graph:
                self.manager.page_of(previous_id).findText("")
            self.find_bar.close_bar()
        self._loading = self.manager.is_loading(node_id)
        if self._loading:
            self._set_reload_mode("stop", "Interromper")
        else:
            self._set_reload_mode("reload", "Atualizar (F5)")
        self.find_bar.clear_result()
        self.address.setText(self._current_address_text())
        self.address.setCursorPosition(0)
        self._on_title_changed(self.view.title())
        self._update_nav_buttons()
        self._update_security()
        if not self.in_map_mode:
            self.view.setFocus()

    def _reload_or_stop(self) -> None:
        if self.in_map_mode:
            return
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
        if focused:
            self.close_map(focus_page=False)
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
        else:
            self.security_label.setText("")
            self.security_label.setPixmap(icons.pixmap("lock", theme.PALETTE["secure"], 16))
        self.security_label.setToolTip(tooltip)
        style = self.security_label.style()
        style.unpolish(self.security_label)
        style.polish(self.security_label)
        self.security_label.show()

    def _update_nav_buttons(self) -> None:
        browsing = not self.in_map_mode
        history = self.view.history()
        self.back_button.setEnabled(browsing and history.canGoBack())
        self.forward_button.setEnabled(browsing and history.canGoForward())
        self.reload_button.setEnabled(browsing)
