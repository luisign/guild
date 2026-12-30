from __future__ import annotations
import logging
import sqlite3
from pathlib import Path
from typing import Callable
from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, QUrl, Signal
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
    QWidgetAction,
)

from guild.core.history_recorder import HistoryRecorder
from guild.core.login_controller import LoginController
from guild.core.data_cleaner import DataCleaner
from guild.core.downloads import DownloadController
from guild.core.logins import UnavailableVault
from guild.core.map_collections import (
    MAX_COLLECTIONS,
    CollectionError,
    CollectionNameTaken,
    CollectionNotFound,
    CollectionsFull,
    name_key,
)
from guild.core.map_tracker import MapTracker, Origin
from guild.core.page_manager import PageManager
from guild.core.permissions import origin_label, phrase_for
from guild.core.printing import PrintController
from guild.core.recent_searches import is_recordable, suggest
from guild.core.session import SessionSnapshot, snapshot_of
from guild.core.settings import Settings
from guild.core.storage import NullStorage
from guild.core.vault_worker import VaultWorker
from guild.i18n import tr
from guild.ui.browser_page import ERROR_CERTIFICATE, ERROR_NETWORK
from guild.ui import icons, scaling, theme
from guild.ui.address_suggestions import AddressSuggestions
from guild.ui.bookmarks_panel import BookmarksPanel
from guild.ui.clear_data_dialog import ClearDataDialog
from guild.ui.collection_name_dialog import CollectionNameDialog
from guild.ui.collections_menu import CollectionsMenu
from guild.ui.collections_panel import CollectionsPanel
from guild.ui.devtools_panel import DEFAULT_WIDTH as DEVTOOLS_DEFAULT_WIDTH
from guild.ui.devtools_panel import MIN_WIDTH as DEVTOOLS_MIN_WIDTH
from guild.ui.devtools_panel import DevToolsPanel
from guild.ui.download_toast import DownloadToast
from guild.ui.find_bar import FindBar
from guild.ui.history_panel import HistoryPanel
from guild.ui.list_panel import PanelScrim
from guild.ui.login_card import LoginCard
from guild.ui.logins_panel import LoginsPanel
from guild.ui.map_button import MapButton
from guild.ui.map_choice_dialog import MapChoiceDialog
from guild.ui.map_view import MapView
from guild.ui.permission_popover import PermissionPopover
from guild.ui.print_dialog import PrintDialog
from guild.ui.settings_dialog import SettingsDialog
from guild.ui.window_chrome import DragArea, RoundedBody, TopBar, WindowChrome
from guild.ui.zoom_row import ZoomRow
from guild.utils import zoom
from guild.utils.constants import APP_NAME, BLANK_URL
from guild.utils.security import ERROR, INSECURE, NEUTRAL, SECURE, security_state
from guild.utils.url_utils import is_saveable_url, resolve_input

logger = logging.getLogger("guild.window")

BAR_SIDE_MARGIN = 2
DEVTOOLS_MIN_PAGE_WIDTH = 240
DEFAULT_WIDTH = 1200
DEFAULT_HEIGHT = 800

_SECURITY_KEYS = {
    SECURE: (None, "security.secure.tip"),
    INSECURE: ("security.insecure.text", "security.insecure.tip"),
    ERROR: ("security.error.text", "security.error.tip"),
}

def security_badge(state: str) -> tuple[str, str]:
    text_key, tip_key = _SECURITY_KEYS[state]
    return ("" if text_key is None else tr(text_key)), tr(tip_key)

class AddressBar(QLineEdit):
    restore_requested = Signal()
    focus_changed = Signal(bool)
    focus_acquired = Signal()
    step_requested = Signal(int)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.focus_changed.emit(True)
        if event.reason() not in (Qt.FocusReason.ActiveWindowFocusReason, Qt.FocusReason.PopupFocusReason):
            self.focus_acquired.emit()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.focus_changed.emit(False)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.restore_requested.emit()
            event.accept()
            return
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.step_requested.emit(-1 if key == Qt.Key.Key_Up else 1)
            event.accept()
            return
        super().keyPressEvent(event)

class MainWindow(QMainWindow):
    new_window_requested = Signal(object)
    private_window_requested = Signal()
    closed = Signal(object)

    def __init__(
        self,
        start_url: str = BLANK_URL,
        search_template: str | None = None,
        profile: QWebEngineProfile | None = None,
        start_request: QWebEngineNewWindowRequest | None = None,
        session: SessionSnapshot | None = None,
        storage=None,
        private: bool = False,
        download_folder: Callable[[], Path] | None = None,
        settings: Settings | None = None,
        vault: VaultWorker | None = None,
    ):
        super().__init__()
        self.settings = settings if settings is not None else Settings()
        self._download_folder = download_folder or self.settings.download_folder
        self._search_template = search_template
        self._loading = False
        self._private = private
        self._profile = profile
        self._storage = NullStorage() if private or storage is None else storage
        self._logins_enabled = not private and self._storage.persistent
        self.logins: LoginController | None = None
        self._bookmarked = False
        self._address_edited = False
        self._site_fullscreen_node: int | None = None
        self._fullscreen_before_site = False
        self._maximized_before_fullscreen = False
        self._collections: list = []
        self._pending_open = None
        self._name_mode = "save"
        self._name_target: int | None = None
        self._devtools_node: int | None = None
        self._devtools_width = DEVTOOLS_DEFAULT_WIDTH

        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setWindowTitle(self._base_title())
        self.resize(round(DEFAULT_WIDTH / scaling.active()), round(DEFAULT_HEIGHT / scaling.active()))

        self._vault = vault if vault is not None else VaultWorker(UnavailableVault(), self, threaded=False)
        self.manager = PageManager(profile, self, logins=self._logins_enabled)
        self.map_tracker = MapTracker(self.manager, self)
        self._build_ui()
        self._connect_signals()
        if self._logins_enabled:
            self.logins = LoginController(self.manager, self._storage, self._vault, self)
            self.logins.offer_changed.connect(lambda i: self._if_active(i, self._sync_permission_popover))
        self._install_shortcuts()
        self.history_recorder = HistoryRecorder(self.manager, self._storage, self) if self._storage.persistent else None

        if start_request is not None:
            self.manager.open_page(start_request.requestedUrl().toString(), load=False)
            start_request.openIn(self.manager.current_page)
        elif session is not None and not private and self.manager.restore(session):
            if start_url != BLANK_URL:
                self.manager.open_page(start_url)
        else:
            self.manager.open_page(start_url)
            if start_url == BLANK_URL:
                QTimer.singleShot(0, self, self.focus_address_bar)

    @property
    def private(self) -> bool:
        return self._private

    @property
    def profile(self) -> QWebEngineProfile | None:
        return self._profile

    def _base_title(self) -> str:
        return f"{APP_NAME} (privada)" if self._private else APP_NAME

    @property
    def view(self):
        return self.manager.current_view

    @property
    def page(self):
        return self.manager.current_page

    def _build_ui(self) -> None:
        self.setStyleSheet(theme.stylesheet())
        theme.notifier.changed.connect(self._on_theme_changed)

        self.back_button = self._make_button("back", tr("toolbar.back"))
        self.forward_button = self._make_button("forward", tr("toolbar.forward"))
        self.reload_button = self._make_button("reload", tr("toolbar.reload"))
        self.reload_button.setProperty("mode", "reload")

        self.map_button = MapButton()
        self.map_button.setObjectName("MapButton")
        icons.bind(self.map_button, "map", 20)
        self.map_button.setIconSize(QSize(20, 20))
        self.map_button.setAccessibleName(tr("toolbar.map"))
        self.map_button.setCheckable(True)

        self.security_label = QLabel()
        self.security_label.setObjectName("SecurityBadge")
        self.security_label.hide()

        self.address = AddressBar()
        self.address.setPlaceholderText(tr("address.placeholder"))
        palette = self.address.palette()
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme.PALETTE["text_secondary"]))
        self.address.setPalette(palette)

        self.star_button = self._make_button("star", tr("star.add"), size=18)

        self.zoom_button = QToolButton()
        self.zoom_button.setObjectName("ZoomBadge")
        self.zoom_button.setToolTip(tr("zoom.reset"))
        self.zoom_button.setAccessibleName(tr("zoom.reset"))
        self.zoom_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.zoom_button.hide()

        self.address_field = QFrame()
        self.address_field.setObjectName("AddressField")
        self.address_field.setProperty("focused", False)
        field_layout = QHBoxLayout(self.address_field)
        field_layout.setContentsMargins(6, 4, 4, 4)
        field_layout.setSpacing(4)
        field_layout.addWidget(self.security_label)
        field_layout.addWidget(self.address, 1)
        field_layout.addWidget(self.zoom_button)
        field_layout.addWidget(self.star_button)

        self.zoom_row = ZoomRow()
        self.menu_button = self._make_button("more", tr("toolbar.menu"))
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
        self.private_badge = QLabel()
        self.private_badge.setObjectName("PrivateBadge")
        icons.bind_label(self.private_badge, "private", "text", 20)
        self.private_badge.setToolTip(tr("window.private_badge"))
        self.private_badge.setAccessibleName(tr("window.private_badge"))
        self.private_badge.setVisible(self._private)
        bar.addWidget(self.private_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        bar.addWidget(self.menu_button)
        bar.addSpacing(6)
        self.chrome = WindowChrome(self, self.top_bar)
        bar.addWidget(self.chrome.controls)

        layout = QVBoxLayout()
        self._body_layout = layout
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(0)
        bar_row = QHBoxLayout()
        bar_row.setContentsMargins(BAR_SIDE_MARGIN, 0, BAR_SIDE_MARGIN, 0)
        bar_row.setSpacing(0)
        bar_row.addWidget(self.top_bar)
        layout.addLayout(bar_row)
        self.map_view = MapView(self.manager)
        self.content = QStackedWidget()
        self.content.addWidget(self.manager.stack)
        self.content.addWidget(self.map_view)
        self.devtools_panel = DevToolsPanel()
        content_row = QHBoxLayout()
        content_row.setContentsMargins(0, 0, 0, 0)
        content_row.setSpacing(0)
        content_row.addWidget(self.content, 1)
        content_row.addWidget(self.devtools_panel)
        layout.addLayout(content_row, 1)

        central = RoundedBody()
        central.setLayout(layout)
        self.setCentralWidget(self.chrome.wrap(central))

        self._body = central
        self.panel_scrim = PanelScrim(central)
        self.panel_scrim.hide()
        self.history_panel = HistoryPanel(
            self._storage, central, tr("window.private_history") if self._private else None
        )
        self.bookmarks_panel = BookmarksPanel(
            self._storage, central, tr("window.private_bookmarks") if self._private else None
        )
        self.collections_panel = CollectionsPanel(self._storage, central)
        self.logins_panel = LoginsPanel(self._storage, self._vault, central)
        self._panels = (self.history_panel, self.bookmarks_panel, self.collections_panel, self.logins_panel)
        self.collections_menu = CollectionsMenu(central)
        self.name_dialog = CollectionNameDialog(central)
        self.choice_dialog = MapChoiceDialog(central)
        self.find_bar = FindBar(central)
        self.suggestions = AddressSuggestions(central)
        self.clear_dialog = ClearDataDialog(central)
        self.settings_dialog = SettingsDialog(self.settings, self._private, central, logins=self._logins_enabled)
        self.print_dialog = PrintDialog(central)
        self.permission_popover = PermissionPopover(central)
        self.login_card = LoginCard(central)
        self.download_toast = DownloadToast(central)
        self.content.installEventFilter(self)
        self.address_field.installEventFilter(self)

    def _build_menu(self) -> QMenu:
        menu = QMenu(self)
        entries = [
            ("menu.history", "Ctrl+H", self._deferred(self.open_history), False),
            ("menu.bookmarks", "Ctrl+Shift+O", self._deferred(self.open_bookmarks), False),
            None,
            ("menu.find", "Ctrl+F", self.open_find_bar, False),
            ("menu.print", "Ctrl+P", self._deferred(self.open_print_dialog), False),
            ("menu.devtools", "F12", self._deferred(self.toggle_devtools), False),
            ("menu.view_source", "Ctrl+U", self._deferred(self.view_source), False),
            None,
            "zoom",
            ("menu.fullscreen", "F11", self._deferred(self.toggle_fullscreen), False),
            None,
            ("menu.new_window", "Ctrl+N", self.open_new_window, False),
            ("menu.new_private_window", "Ctrl+Shift+N", self.open_private_window, False),
            None,
            ("menu.clear_data", "Ctrl+Shift+Delete", self._deferred(self.open_clear_data_dialog), True),
            ("menu.settings", "Ctrl+,", self._deferred(self.open_settings_dialog), False),
        ]
        for entry in entries:
            if entry is None:
                menu.addSeparator()
                continue
            if entry == "zoom":
                row = QWidgetAction(menu)
                row.setText(tr("menu.zoom"))
                row.setDefaultWidget(self.zoom_row)
                menu.addAction(row)
                continue
            key, shortcut, slot, disabled_in_private = entry
            action = menu.addAction(f"{tr(key)}\t{shortcut}")
            if key == "menu.print":
                self.print_action = action
            if key == "menu.devtools":
                self.devtools_action = action
            if key == "menu.view_source":
                self.view_source_action = action
            if slot is None or (self._private and disabled_in_private):
                action.setEnabled(False)
            else:
                action.triggered.connect(slot)
        menu.aboutToShow.connect(self._sync_zoom_row)
        menu.aboutToShow.connect(self._sync_print_action)
        menu.aboutToShow.connect(self._sync_devtools_action)
        menu.aboutToShow.connect(self._sync_view_source_action)
        return menu

    def _deferred(self, slot):
        return lambda: QTimer.singleShot(0, self, slot)

    @staticmethod
    def _make_button(icon_name: str, tooltip: str, size: int = 20) -> QToolButton:
        button = QToolButton()
        icons.bind(button, icon_name, size)
        button.setIconSize(QSize(size, size))
        button.setToolTip(tooltip)
        return button

    def _connect_signals(self) -> None:
        self.address.returnPressed.connect(self._on_address_submitted)
        self.address.restore_requested.connect(self._on_address_escape)
        self.address.focus_changed.connect(self._on_address_focus_changed)
        self.address.focus_acquired.connect(self._on_address_acquired)
        self.address.step_requested.connect(self._on_address_step)
        self.address.textEdited.connect(self._on_address_edited)
        self.suggestions.chosen.connect(self._submit_address)

        self.back_button.clicked.connect(lambda: self.view.back())
        self.forward_button.clicked.connect(lambda: self.view.forward())
        self.reload_button.clicked.connect(self._reload_or_stop)
        self.map_button.clicked.connect(self.toggle_map)
        self.map_view.node_activated.connect(self._on_map_node_chosen)
        self.map_view.back_requested.connect(self.close_map)
        self.map_view.new_page_requested.connect(self._on_map_new_page)
        self.map_view.child_page_requested.connect(self._on_map_child_page)

        self.find_bar.find_requested.connect(self._find)
        self.find_bar.closed.connect(self._on_find_closed)

        self.star_button.clicked.connect(self.toggle_bookmark)
        self.zoom_button.clicked.connect(self.reset_zoom)
        self.zoom_row.zoom_out_requested.connect(self.zoom_out)
        self.zoom_row.zoom_in_requested.connect(self.zoom_in)
        self.zoom_row.reset_requested.connect(self.reset_zoom)
        self.panel_scrim.pressed.connect(self._on_scrim_pressed)
        self.clear_dialog.confirmed.connect(self._confirm_clear_data)
        self.clear_dialog.dismissed.connect(self.close_clear_dialog)
        self.settings_dialog.dismissed.connect(self.close_settings_dialog)
        self.settings_dialog.clear_data_requested.connect(self.open_clear_data_dialog)
        self.settings_dialog.logins_requested.connect(self.open_logins)
        self.print_dialog.confirmed.connect(self._confirm_print)
        self.print_dialog.dismissed.connect(self.close_print_dialog)
        for panel in (self.history_panel, self.bookmarks_panel, self.logins_panel):
            panel.open_requested.connect(self._open_from_panel)
            panel.close_requested.connect(self.dismiss_panels)
            panel.closed.connect(self._on_panel_closed)
        self.bookmarks_panel.removed.connect(self._update_star)
        self.collections_panel.collection_chosen.connect(self.open_collection)
        self.collections_panel.rename_requested.connect(self.rename_collection)
        self.collections_panel.close_requested.connect(self.dismiss_panels)
        self.collections_panel.closed.connect(self._on_panel_closed)
        self.collections_panel.removed.connect(self._on_collection_removed)
        self.collections_menu.save_requested.connect(self.save_map)
        self.collections_menu.save_as_requested.connect(self.save_map_as)
        self.collections_menu.collections_requested.connect(self.open_collections)
        self.name_dialog.confirmed.connect(self._on_name_confirmed)
        self.name_dialog.dismissed.connect(self.close_name_dialog)
        self.choice_dialog.save_requested.connect(self._on_choice_save)
        self.choice_dialog.discard_requested.connect(self._on_choice_discard)
        self.choice_dialog.dismissed.connect(self.close_choice_dialog)
        self.map_tracker.changed.connect(self._sync_collections_menu)
        self.permission_popover.decided.connect(self._answer_permission)
        self.login_card.accepted.connect(self._accept_login)
        self.login_card.declined.connect(self._decline_login)
        self.devtools_panel.close_requested.connect(self.close_devtools)
        self.devtools_panel.width_requested.connect(self._on_devtools_width)
        self.devtools_panel.link_requested.connect(self._on_devtools_link)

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
        manager.search_requested.connect(self._on_start_search)
        manager.zoom_changed.connect(lambda *_args: self._update_zoom())
        manager.fullscreen_requested.connect(self._on_fullscreen_requested)
        manager.print_requested.connect(lambda i: self._if_active(i, self._deferred(self.open_print_dialog)))
        manager.inspect_requested.connect(self._on_inspect_requested)
        manager.page_closed.connect(self._on_page_closed)
        manager.permissions.changed.connect(lambda i: self._if_active(i, self._sync_permission_popover))
        self.downloads = DownloadController(self._profile, manager, self._download_folder, self)
        self.downloads.item_added.connect(self.download_toast.add_item)
        self.download_toast.changed.connect(self._place_download_toast)
        self.printing = PrintController(self._download_folder, self)
        self.printing.job_added.connect(self.download_toast.add_item)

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
            "Ctrl+P": self.open_print_dialog,
            "F12": self.toggle_devtools,
            "Ctrl+Shift+I": self.toggle_devtools,
            "Ctrl+U": self.view_source,
            "Alt+Left": lambda: self._page_command("back"),
            "Alt+Right": lambda: self._page_command("forward"),
            "F11": self.toggle_fullscreen,
            "Ctrl+=": self.zoom_in,
            "Ctrl++": self.zoom_in,
            "Ctrl+-": self.zoom_out,
            "Ctrl+0": self.reset_zoom,
            "Ctrl+Q": QApplication.quit,
            "Ctrl+M": self.toggle_map,
            "Ctrl+T": self.new_page,
            "Ctrl+N": self.open_new_window,
            "Ctrl+Shift+N": self.open_private_window,
            "Ctrl+H": self.toggle_history,
            "Ctrl+Shift+O": self.toggle_bookmarks,
            "Ctrl+Shift+Delete": self.open_clear_data_dialog,
            "Ctrl+,": self.open_settings_dialog,
            "Ctrl+D": self.toggle_bookmark,
            "Ctrl+W": self.close_current_page,
            "Ctrl+Tab": lambda: self.manager.activate_neighbor(1),
            "Ctrl+Shift+Tab": lambda: self.manager.activate_neighbor(-1),
        }
        self.shortcuts = {}
        for sequence, slot in bindings.items():
            shortcut = QShortcut(QKeySequence(sequence), self, activated=slot)
            shortcut.setAutoRepeat(False)
            self.shortcuts[sequence] = shortcut
        for sequence in ("Ctrl+=", "Ctrl++", "Ctrl+-"):
            self.shortcuts[sequence].setAutoRepeat(True)
        self.fullscreen_escape = QShortcut(
            QKeySequence("Esc"),
            self.manager.stack,
            activated=self.step_out_of_fullscreen,
            context=Qt.ShortcutContext.WidgetWithChildrenShortcut,
        )
        self.fullscreen_escape.setEnabled(False)

    def _resolve(self, text: str) -> str | None:
        return resolve_input(text, self._search_template or self.settings.search_template())

    def navigate(self, text: str) -> None:
        url = self._resolve(text)
        if url is None:
            return
        if url == BLANK_URL:
            self.manager.current_page.show_start_page()
        else:
            self.view.load(QUrl(url))
        self.view.setFocus()

    def _on_address_submitted(self) -> None:
        chosen = self.suggestions.current_text() if self.suggestions.isVisible() else None
        self._submit_address(self.address.text() if chosen is None else chosen)

    def _submit_address(self, text: str) -> None:
        self.suggestions.hide()
        self._address_edited = False
        self._record_typed(text)
        if text != self.address.text():
            self.address.setText(text)
        self.navigate(text)

    def _record_typed(self, text: str) -> None:
        if not is_recordable(text):
            return
        url = self._resolve(text)
        if url is None or url == BLANK_URL:
            return
        try:
            self._storage.add_typed(text)
        except sqlite3.Error as error:
            logger.warning("Não foi possível guardar a pesquisa recente: %s", error)

    def _on_address_edited(self, _text: str) -> None:
        self._address_edited = True
        self._refresh_suggestions()

    def _on_address_acquired(self) -> None:
        self._address_edited = False
        if not self.address.text():
            self._refresh_suggestions()

    def _on_address_step(self, delta: int) -> None:
        if self.suggestions.isVisible():
            self.suggestions.step(delta)
        elif delta > 0 and (self._address_edited or not self.address.text()):
            self._refresh_suggestions()

    def _on_address_escape(self) -> None:
        if self.suggestions.isVisible():
            self.suggestions.hide()
            return
        self._restore_address_text()

    def _refresh_suggestions(self) -> None:
        try:
            entries = self._storage.typed()
        except sqlite3.Error as error:
            logger.warning("Não foi possível ler as pesquisas recentes: %s", error)
            entries = []
        rows = suggest(entries, self.address.text())
        if not rows:
            self.suggestions.hide()
            return
        self.suggestions.set_entries(rows)
        self._place_suggestions()
        self.suggestions.show()
        self.suggestions.raise_()

    def _place_suggestions(self) -> None:
        field = self.address_field
        origin = field.mapTo(self._body, QPoint(0, field.height()))
        self.suggestions.fit_to(field.width())
        self.suggestions.move(origin.x() - self.suggestions._pad, origin.y() + 2 - self.suggestions._pad)
        self.suggestions.raise_()

    def _on_start_search(self, node_id: int, text: str) -> None:
        url = self._resolve(text)
        if url is None or url == BLANK_URL:
            return
        view = self.manager.view_of(node_id)
        view.load(QUrl(url))
        if node_id == self.manager.current_id:
            view.setFocus()

    def open_new_window(self) -> None:
        self.new_window_requested.emit(None)

    def open_private_window(self) -> None:
        self.private_window_requested.emit()

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
        if event.isAccepted():
            if self.logins is not None:
                self.logins.close()
            self.close_devtools(focus_page=False)
            self.downloads.cancel_all()
            self.printing.cancel_all()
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
            if hasattr(self, "fullscreen_escape"):
                self._sync_fullscreen_ui()
        if event.type() == QEvent.Type.ActivationChange and hasattr(self, "star_button") and self.isActiveWindow():
            self._update_star()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self.isFullScreen():
            self.step_out_of_fullscreen()
            event.accept()
            return
        super().keyPressEvent(event)

    def new_page(self, position: tuple[float, float] | None = None) -> None:
        self.manager.open_page(BLANK_URL, position=position)
        self.focus_address_bar()

    def _on_map_new_page(self, scene_pos) -> None:
        self.new_page((scene_pos.x(), scene_pos.y()))

    def _on_map_child_page(self, parent_id: int) -> None:
        self.manager.open_page(BLANK_URL, parent_id=parent_id)
        self.focus_address_bar()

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
        self._end_site_fullscreen()
        self.find_bar.close_bar()
        self.close_panels()
        self.close_print_dialog()
        self.content.setCurrentWidget(self.map_view)
        self.map_view.open()
        self.map_button.setChecked(True)
        self._sync_devtools()
        self._update_nav_buttons()
        self._reload_collections()
        self._sync_collections_menu()
        self._sync_permission_popover()

    def close_map(self, focus_page: bool = True) -> None:
        if not self.in_map_mode:
            return
        self.manager.load_pending(self.manager.current_id)
        self.content.setCurrentWidget(self.manager.stack)
        self._sync_devtools()
        self._sync_collections_menu()
        self.map_button.setChecked(False)
        self._update_nav_buttons()
        self._sync_permission_popover()
        if focus_page:
            self.view.setFocus()

    def _on_map_node_chosen(self, node_id: int) -> None:
        self.manager.activate(node_id)
        self.close_map()

    def _page_command(self, name: str) -> None:
        if not self.in_map_mode:
            getattr(self.view, name)()

    def focus_address_bar(self) -> None:
        self.exit_fullscreen()
        self.close_panels()
        self.close_map(focus_page=False)
        self.address.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.address.selectAll()

    def _zoom_command(self, name: str, *args) -> None:
        if not self.in_map_mode and self.page is not None:
            getattr(self.page, name)(*args)

    def zoom_in(self) -> None:
        self._zoom_command("step_zoom", 1)

    def zoom_out(self) -> None:
        self._zoom_command("step_zoom", -1)

    def reset_zoom(self) -> None:
        self._zoom_command("reset_zoom")

    def _update_zoom(self) -> None:
        page = self.manager.current_page
        percent = zoom.DEFAULT_PERCENT if page is None else page.zoom_percent
        steps = zoom.allowed_steps(scaling.page_zoom())
        self.zoom_button.setText(f"{percent}%")
        self.zoom_button.setVisible(percent != zoom.DEFAULT_PERCENT)
        self.zoom_row.set_percent(percent)
        self.zoom_row.set_steps_enabled(percent > steps[0], percent < steps[-1])

    def _sync_zoom_row(self) -> None:
        self.zoom_row.setEnabled(not self.in_map_mode)

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.exit_fullscreen()
        else:
            self._set_window_fullscreen(True)

    def _set_window_fullscreen(self, on: bool) -> None:
        if on == self.isFullScreen():
            return
        if on:
            self._maximized_before_fullscreen = self.isMaximized()
            self.showFullScreen()
            if not self.in_map_mode:
                self.view.setFocus()
        elif self._maximized_before_fullscreen:
            self.showMaximized()
        else:
            self.showNormal()

    def _sync_fullscreen_ui(self) -> None:
        full = self.isFullScreen()
        self.top_bar.setVisible(not full)
        self._body_layout.setContentsMargins(0, 0 if full else 2, 0, 0)
        self.fullscreen_escape.setEnabled(full)

    def _ask_page_to_leave_fullscreen(self, node_id: int) -> None:
        if node_id in self.manager.graph:
            self.manager.page_of(node_id).triggerAction(QWebEnginePage.WebAction.ExitFullScreen)

    def _release_site_fullscreen(self) -> None:
        self._site_fullscreen_node = None
        if not self._fullscreen_before_site:
            self._set_window_fullscreen(False)
        self._sync_devtools()

    def _end_site_fullscreen(self) -> None:
        node_id = self._site_fullscreen_node
        if node_id is None:
            return
        self._release_site_fullscreen()
        self._ask_page_to_leave_fullscreen(node_id)

    def exit_fullscreen(self) -> None:
        node_id = self._site_fullscreen_node
        if node_id is not None:
            self._site_fullscreen_node = None
            self._ask_page_to_leave_fullscreen(node_id)
        self._set_window_fullscreen(False)
        self._sync_devtools()

    def step_out_of_fullscreen(self) -> None:
        if self._site_fullscreen_node is not None:
            self._end_site_fullscreen()
        else:
            self._set_window_fullscreen(False)

    def _on_fullscreen_requested(self, node_id: int, request) -> None:
        if not request.toggleOn():
            request.accept()
            if node_id == self._site_fullscreen_node:
                self._release_site_fullscreen()
            return
        if node_id != self.manager.current_id or self.in_map_mode:
            request.reject()
            return
        request.accept()
        if self._site_fullscreen_node is None:
            self._fullscreen_before_site = self.isFullScreen()
        self._site_fullscreen_node = node_id
        self._sync_devtools()
        self._set_window_fullscreen(True)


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

    def _sync_permission_popover(self) -> None:
        self._sync_permission_card()
        self._sync_login_card()

    def _sync_permission_card(self) -> None:
        node_id = self.manager.current_id
        permission = None if node_id is None else self.manager.permissions.current(node_id)
        if permission is None or self.in_map_mode or self.visible_panel is not None or self.visible_dialog is not None:
            self.permission_popover.hide()
            return
        self.permission_popover.show_request(
            origin_label(permission.origin()),
            phrase_for(permission.permissionType()),
            self.manager.permissions.count(node_id) - 1,
        )
        self._place_permission_popover()
        self.permission_popover.show()
        self.permission_popover.raise_()

    def _place_permission_popover(self) -> None:
        popover = self.permission_popover
        left = self.address_field.mapTo(self._body, QPoint(0, 0)).x() if self.top_bar.isVisible() else 12
        popover.fit_to(self._body.width() - left - 8)
        popover.move(max(0, left - popover._pad), self.content.geometry().top() - popover._pad + 4)

    def _sync_login_card(self) -> None:
        node_id = self.manager.current_id
        offer = None if node_id is None or self.logins is None else self.logins.offer(node_id)
        blocked = (
            self.in_map_mode
            or self.visible_panel is not None
            or self.visible_dialog is not None
            or self.permission_popover.isVisible()
        )
        if offer is None or blocked:
            self.login_card.hide()
            return
        self.login_card.show_offer(offer)
        self._place_login_card()
        self.login_card.show()
        self.login_card.raise_()

    def _place_login_card(self) -> None:
        card = self.login_card
        left = self.address_field.mapTo(self._body, QPoint(0, 0)).x() if self.top_bar.isVisible() else 12
        card.fit_to(self._body.width() - left - 8)
        card.move(max(0, left - card._pad), self.content.geometry().top() - card._pad + 4)

    def _accept_login(self) -> None:
        node_id = self.manager.current_id
        if node_id is not None and self.logins is not None:
            self.logins.accept(node_id)
        if not self.in_map_mode:
            self.view.setFocus()

    def _decline_login(self) -> None:
        node_id = self.manager.current_id
        if node_id is not None and self.logins is not None:
            self.logins.decline(node_id)
        if not self.in_map_mode:
            self.view.setFocus()

    def _answer_permission(self, decision: str) -> None:
        node_id = self.manager.current_id
        if node_id is not None:
            self.manager.permissions.answer(node_id, decision)
        if not self.in_map_mode:
            self.view.setFocus()

    @property
    def visible_dialog(self):
        for dialog in (
            self.clear_dialog,
            self.settings_dialog,
            self.print_dialog,
            self.name_dialog,
            self.choice_dialog,
        ):
            if dialog.isVisible():
                return dialog
        return None

    def open_settings_dialog(self) -> None:
        if self.settings_dialog.isVisible():
            return
        self.find_bar.close_bar()
        self.close_panels()
        self.clear_dialog.hide()
        self.print_dialog.hide()
        self._hide_collection_dialogs()
        self.panel_scrim.show()
        self._place_settings_dialog()
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.focus_default()
        self._sync_permission_popover()

    def _place_settings_dialog(self) -> None:
        dialog = self.settings_dialog
        area = self.content.geometry()
        self.panel_scrim.setGeometry(self._body.rect())
        self.panel_scrim.raise_()
        dialog.fit_to(area.width() - 24 + dialog._pad * 2, area.height() - 32 + dialog._pad * 2)
        dialog.move(area.center().x() - dialog.width() // 2, area.top() + 24 - dialog._pad)
        dialog.raise_()

    def close_settings_dialog(self) -> None:
        if not self.settings_dialog.isVisible():
            return
        self.settings_dialog.hide()
        self.panel_scrim.hide()
        if not self.in_map_mode:
            self.view.setFocus()
        self._sync_permission_popover()

    @property
    def can_print(self) -> bool:
        if self.in_map_mode or self.manager.current_id is None:
            return False
        url = self.view.url()
        if url.isEmpty() or url.toString() == BLANK_URL:
            return False
        return not self.printing.busy(self.view)

    @property
    def can_view_source(self) -> bool:
        return not self.in_map_mode and self.page is not None and self.page.can_view_source

    def _sync_view_source_action(self) -> None:
        self.view_source_action.setEnabled(self.can_view_source)

    def view_source(self) -> bool:
        if not self.can_view_source:
            return False
        return self.page.view_source()

    def _sync_print_action(self) -> None:
        self.print_action.setEnabled(self.can_print)

    def open_print_dialog(self) -> None:
        if self.print_dialog.isVisible() or not self.can_print:
            return
        self.find_bar.close_bar()
        self.close_panels()
        self.clear_dialog.hide()
        self.settings_dialog.hide()
        self._hide_collection_dialogs()
        self.print_dialog.prepare(self.view.title() or self.view.url().toString())
        self.panel_scrim.show()
        self._place_print_dialog()
        self.print_dialog.show()
        self.print_dialog.raise_()
        self.print_dialog.focus_default()
        self._sync_permission_popover()

    def _place_print_dialog(self) -> None:
        dialog = self.print_dialog
        area = self.content.geometry()
        self.panel_scrim.setGeometry(self._body.rect())
        self.panel_scrim.raise_()
        dialog.fit_to(area.width() - 24 + dialog._pad * 2, area.height() - 32 + dialog._pad * 2)
        dialog.move(area.center().x() - dialog.width() // 2, area.top() + 24 - dialog._pad)
        dialog.raise_()

    def _confirm_print(self, options) -> None:
        view = self.view
        self.close_print_dialog()
        self.printing.start(view, options)

    def close_print_dialog(self) -> None:
        if not self.print_dialog.isVisible():
            return
        self.print_dialog.hide()
        if self.visible_panel is None:
            self.panel_scrim.hide()
        if not self.in_map_mode:
            self.view.setFocus()
        self._sync_permission_popover()

    def open_clear_data_dialog(self) -> None:
        if self._private or self.clear_dialog.isVisible():
            return
        self.find_bar.close_bar()
        self.close_panels()
        self.settings_dialog.hide()
        self.print_dialog.hide()
        self._hide_collection_dialogs()
        self.clear_dialog.show_confirmation()
        self.panel_scrim.show()
        self._place_clear_dialog()
        self.clear_dialog.show()
        self.clear_dialog.raise_()
        self.clear_dialog.focus_default()
        self._sync_permission_popover()

    def _place_clear_dialog(self) -> None:
        dialog = self.clear_dialog
        area = self.content.geometry()
        self.panel_scrim.setGeometry(self._body.rect())
        self.panel_scrim.raise_()
        dialog.fit_to(area.width() - 24 + dialog._pad * 2, area.height() - 32 + dialog._pad * 2)
        dialog.move(area.center().x() - dialog.width() // 2, area.top() + 24 - dialog._pad)
        dialog.raise_()

    def _confirm_clear_data(self) -> None:
        dialog = self.clear_dialog
        failed = DataCleaner(self.page.profile(), self._storage).clear(dialog.kinds, dialog.period)
        self.clear_dialog.show_result(failed)
        self._place_clear_dialog()
        self.clear_dialog.focus_default()

    def close_clear_dialog(self) -> None:
        if not self.clear_dialog.isVisible():
            return
        self.clear_dialog.hide()
        if self.visible_panel is None:
            self.panel_scrim.hide()
        if not self.in_map_mode:
            self.view.setFocus()
        self._sync_permission_popover()

    def _on_scrim_pressed(self) -> None:
        dialog = self.visible_dialog
        if dialog is self.clear_dialog:
            self.close_clear_dialog()
        elif dialog is self.settings_dialog:
            self.close_settings_dialog()
        elif dialog is self.print_dialog:
            self.close_print_dialog()
        elif dialog is self.name_dialog:
            self.close_name_dialog()
        elif dialog is self.choice_dialog:
            self.close_choice_dialog()
        else:
            self.dismiss_panels()

    def _can_save(self) -> bool:
        return not self._private and self._storage.persistent

    def _find_collection(self, collection_id: int):
        return next((c for c in self._collections if c.id == collection_id), None)

    def _taken_keys(self, excluded_id: int | None) -> set[str]:
        return {name_key(c.name) for c in self._collections if c.id != excluded_id}

    def _reload_collections(self) -> None:
        if not self._can_save():
            self._collections = []
            return
        try:
            found = self._storage.collections()
        except sqlite3.Error as error:
            logger.warning("Não foi possível ler as coleções: %s", error)
            return
        self._collections = found
        origin = self.map_tracker.origin
        if origin is None:
            return
        match = self._find_collection(origin.id)
        if match is None:
            self.map_tracker.forget_origin()
        else:
            self.map_tracker.rename_origin(match.name)

    def _sync_collections_menu(self) -> None:
        if self._private or not self.in_map_mode:
            self.collections_menu.hide()
            return
        origin = self.map_tracker.origin
        self.collections_menu.show_state(
            None if origin is None else origin.name,
            self.map_tracker.unsaved,
            len(self._collections),
            self._storage.persistent,
        )
        self._place_collections_menu()
        self.collections_menu.show()
        self.collections_menu.stackUnder(self.panel_scrim)

    def _place_collections_menu(self) -> None:
        area = self.content.geometry()
        menu = self.collections_menu
        menu.move(area.left() + 10 - menu._pad, area.top() + 10 - menu._pad)

    def _hide_collection_dialogs(self) -> None:
        self._pending_open = None
        self.name_dialog.hide()
        self.choice_dialog.hide()

    def _place_card(self, dialog) -> None:
        area = self.content.geometry()
        self.panel_scrim.setGeometry(self._body.rect())
        self.panel_scrim.raise_()
        dialog.fit_to(area.width() - 24 + dialog._pad * 2)
        dialog.move(area.center().x() - dialog.width() // 2, area.top() + 24 - dialog._pad)
        dialog.raise_()

    def _show_card(self, dialog) -> None:
        self.find_bar.close_bar()
        self.close_panels()
        for other in (self.clear_dialog, self.settings_dialog, self.print_dialog, self.name_dialog, self.choice_dialog):
            if other is not dialog:
                other.hide()
        self.panel_scrim.show()
        self._place_card(dialog)
        dialog.show()
        dialog.raise_()
        dialog.focus_default()
        self._sync_permission_popover()

    def _hide_card(self, dialog) -> None:
        if not dialog.isVisible():
            return
        dialog.hide()
        if self.visible_panel is None and self.visible_dialog is None:
            self.panel_scrim.hide()
        if self.in_map_mode:
            self.map_view.setFocus()
        else:
            self.view.setFocus()
        self._sync_permission_popover()

    def _show_notice(self, prefix: str) -> None:
        self.choice_dialog.show_notice(tr(f"{prefix}.title"), tr(f"{prefix}.body", limit=MAX_COLLECTIONS))
        self._show_card(self.choice_dialog)

    def open_collections(self) -> None:
        if self._private:
            return
        self._reload_collections()
        self._open_panel(self.collections_panel)

    def _ask_name(self, mode: str, target: int | None, initial: str) -> None:
        self._name_mode = mode
        self._name_target = target
        if mode == "rename":
            title, confirm = tr("collections.rename.title"), tr("collections.rename.confirm")
        else:
            title, confirm = tr("collections.name.save_title"), tr("collections.name.save_confirm")
        self.name_dialog.prepare(title, confirm, initial, self._taken_keys(target))
        self._show_card(self.name_dialog)

    def save_map(self) -> None:
        if not self._can_save():
            return
        if self.map_tracker.origin is None:
            self.save_map_as()
            return
        outcome = self._update_origin()
        if outcome == "gone":
            self.save_map_as()
        elif outcome == "failed":
            self._show_notice("collections.failed")

    def save_map_as(self) -> None:
        if not self._can_save():
            return
        self._reload_collections()
        if len(self._collections) >= MAX_COLLECTIONS:
            self._pending_open = None
            self._show_notice("collections.full")
            return
        self._ask_name("save", None, "")

    def _update_origin(self) -> str:
        origin = self.map_tracker.origin
        try:
            saved = self._storage.update_collection(origin.id, snapshot_of(self.manager.graph))
        except CollectionNotFound:
            self.map_tracker.forget_origin()
            return "gone"
        except (CollectionError, sqlite3.Error, ValueError) as error:
            logger.warning("Não foi possível salvar o mapa: %s", error)
            return "failed"
        self._reload_collections()
        self.map_tracker.mark_saved(Origin(saved.id, saved.name))
        self._sync_collections_menu()
        return "saved"

    def _on_name_confirmed(self, name: str) -> None:
        if self._name_mode == "rename":
            self._finish_rename(name)
        else:
            self._finish_save(name)

    def _finish_save(self, name: str) -> None:
        try:
            saved = self._storage.save_collection(name, snapshot_of(self.manager.graph))
        except CollectionNameTaken:
            self._reload_collections()
            self.name_dialog.show_error(tr("collections.error.taken"))
            return
        except CollectionsFull:
            self._pending_open = None
            self._reload_collections()
            self._show_notice("collections.full")
            return
        except (CollectionError, sqlite3.Error, ValueError) as error:
            logger.warning("Não foi possível salvar o mapa: %s", error)
            self.name_dialog.show_error(tr("collections.error.failed"))
            return
        pending, self._pending_open = self._pending_open, None
        self._hide_card(self.name_dialog)
        self._reload_collections()
        self.map_tracker.mark_saved(Origin(saved.id, saved.name))
        self._sync_collections_menu()
        if pending is not None:
            self._replace_map(pending)

    def rename_collection(self, collection_id: int) -> None:
        if not self._can_save():
            return
        self._reload_collections()
        target = self._find_collection(collection_id)
        if target is None:
            self.open_collections()
            return
        self._ask_name("rename", collection_id, target.name)

    def _finish_rename(self, name: str) -> None:
        try:
            self._storage.rename_collection(self._name_target, name)
        except CollectionNameTaken:
            self._reload_collections()
            self.name_dialog.show_error(tr("collections.error.taken"))
            return
        except CollectionNotFound:
            pass
        except (CollectionError, sqlite3.Error) as error:
            logger.warning("Não foi possível renomear a coleção: %s", error)
            self.name_dialog.show_error(tr("collections.error.failed"))
            return
        self._hide_card(self.name_dialog)
        self._reload_collections()
        self.open_collections()

    def close_name_dialog(self) -> None:
        if not self.name_dialog.isVisible():
            return
        mode = self._name_mode
        self._pending_open = None
        self._hide_card(self.name_dialog)
        if mode == "rename":
            self.open_collections()

    def open_collection(self, collection_id: int) -> None:
        if not self._can_save():
            return
        self._reload_collections()
        target = self._find_collection(collection_id)
        if target is None:
            self.collections_panel.refresh()
            return
        origin = self.map_tracker.origin
        if not self.map_tracker.unsaved:
            if origin is not None and origin.id == target.id:
                self.dismiss_panels()
            else:
                self._replace_map(target)
            return
        self._pending_open = target
        if origin is None:
            body = tr("collections.ask.body_new", name=target.name)
            save_text = tr("collections.save_map")
        else:
            body = tr("collections.ask.body_changed", current=origin.name, name=target.name)
            save_text = tr("collections.save_changes")
        self.choice_dialog.show_ask(tr("collections.ask.title"), body, save_text)
        self._show_card(self.choice_dialog)

    def _on_choice_save(self) -> None:
        target = self._pending_open
        if target is None:
            return
        if self.map_tracker.origin is not None:
            outcome = self._update_origin()
            if outcome == "saved":
                self._pending_open = None
                self._hide_card(self.choice_dialog)
                self._replace_map(target)
                return
            if outcome == "failed":
                self._pending_open = None
                self._show_notice("collections.failed")
                return
        self._reload_collections()
        if len(self._collections) >= MAX_COLLECTIONS:
            self._pending_open = None
            self._show_notice("collections.full")
            return
        self._ask_name("save", None, "")

    def _on_choice_discard(self) -> None:
        target, self._pending_open = self._pending_open, None
        self._hide_card(self.choice_dialog)
        if target is not None:
            self._replace_map(target)

    def close_choice_dialog(self) -> None:
        if not self.choice_dialog.isVisible():
            return
        self._pending_open = None
        self._hide_card(self.choice_dialog)

    def _replace_map(self, target) -> None:
        try:
            snapshot = self._storage.load_collection(target.id)
        except sqlite3.Error as error:
            logger.warning("Não foi possível ler a coleção: %s", error)
            snapshot = None
        self.close_panels()
        if snapshot is None:
            self._reload_collections()
            self._show_notice("collections.open_failed")
            return
        self._end_site_fullscreen()
        self.manager.replace(snapshot)
        self.map_tracker.mark_opened(Origin(target.id, target.name))
        if self.in_map_mode:
            self.map_view.open()
        else:
            self.manager.load_pending(self.manager.current_id)
        self._reload_collections()
        self._sync_collections_menu()

    def _on_collection_removed(self) -> None:
        self._reload_collections()
        self._sync_collections_menu()

    @property
    def devtools_open(self) -> bool:
        return not self.devtools_panel.isHidden()

    def _devtools_wanted(self) -> bool:
        return (
            self._devtools_node is not None
            and self._devtools_node == self.manager.current_id
            and not self.in_map_mode
            and self._site_fullscreen_node is None
        )

    def _devtools_limit(self) -> int:
        return max(DEVTOOLS_MIN_WIDTH, self._body.width() - DEVTOOLS_MIN_PAGE_WIDTH)

    def _apply_devtools_width(self) -> None:
        width = max(DEVTOOLS_MIN_WIDTH, min(self._devtools_width, self._devtools_limit()))
        self.devtools_panel.setFixedWidth(width)

    def _on_devtools_width(self, width: int) -> None:
        self._devtools_width = max(DEVTOOLS_MIN_WIDTH, min(width, self._devtools_limit()))
        self._apply_devtools_width()

    def _sync_devtools(self) -> None:
        wanted = self._devtools_wanted()
        if wanted:
            self._apply_devtools_width()
        self.devtools_panel.setVisible(wanted)

    def _sync_devtools_action(self) -> None:
        self.devtools_action.setEnabled(not self.in_map_mode and self.page is not None)

    def open_devtools(self) -> bool:
        if self.in_map_mode or self.page is None or self._site_fullscreen_node is not None:
            return False
        node_id = self.manager.current_id
        if self._devtools_node != node_id:
            self.devtools_panel.attach(self.page)
            self._devtools_node = node_id
        self._sync_devtools()
        self.devtools_panel.focus_view()
        return True

    def close_devtools(self, focus_page: bool = True) -> None:
        if self._devtools_node is None:
            return
        self._devtools_node = None
        self.devtools_panel.hide()
        self.devtools_panel.detach()
        if focus_page and not self.in_map_mode and self.page is not None:
            self.view.setFocus()

    def toggle_devtools(self) -> None:
        if self.devtools_open:
            self.close_devtools()
        else:
            self.open_devtools()

    def _on_inspect_requested(self, node_id: int) -> None:
        if node_id == self.manager.current_id and self.open_devtools():
            self.devtools_panel.inspect_element()

    def _on_page_closed(self, node_id: int) -> None:
        if node_id == self._devtools_node:
            self.close_devtools(focus_page=False)

    def _on_devtools_link(self, url: QUrl) -> None:
        node_id = self._devtools_node
        if node_id is None or node_id not in self.manager.graph or url.scheme() not in ("http", "https"):
            return
        self.manager.open_page(url.toString(), parent_id=node_id, activate=False)

    def _place_find_bar(self) -> None:
        self.find_bar.adjustSize()
        geometry = self.content.geometry()
        x = max(geometry.left(), geometry.right() - self.find_bar.width() - 16)
        self.find_bar.move(x, geometry.top() + 12)
        self.find_bar.raise_()

    def _place_download_toast(self) -> None:
        toast = self.download_toast
        area = self.content.geometry()
        toast.fit_to(area.width() - 24 + toast._pad * 2)
        toast.move(area.left() + 12 - toast._pad, area.bottom() + 1 - 12 - toast.height() + toast._pad + toast._shadow_dy)
        toast.stackUnder(self.panel_scrim)

    def eventFilter(self, watched, event):
        if watched is self.address_field and event.type() == QEvent.Type.Resize:
            if self.suggestions.isVisible():
                self._place_suggestions()
        if watched is self.content and event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            if self.find_bar.isVisible():
                self._place_find_bar()
            self._place_panels()
            if self.clear_dialog.isVisible():
                self._place_clear_dialog()
            if self.settings_dialog.isVisible():
                self._place_settings_dialog()
            if self.print_dialog.isVisible():
                self._place_print_dialog()
            if self.collections_menu.isVisible():
                self._place_collections_menu()
            if self.name_dialog.isVisible():
                self._place_card(self.name_dialog)
            if self.choice_dialog.isVisible():
                self._place_card(self.choice_dialog)
            if self.permission_popover.isVisible():
                self._place_permission_popover()
            if self.login_card.isVisible():
                self._place_login_card()
            if self.download_toast.isVisible():
                self._place_download_toast()
            if not self.devtools_panel.isHidden():
                self._apply_devtools_width()
        return super().eventFilter(watched, event)

    @property
    def visible_panel(self):
        for panel in self._panels:
            if panel.isVisible():
                return panel
        return None

    def open_history(self) -> None:
        self._open_panel(self.history_panel)

    def open_bookmarks(self) -> None:
        self._open_panel(self.bookmarks_panel)

    def open_logins(self) -> None:
        if not self._logins_enabled:
            return
        self._open_panel(self.logins_panel)

    def toggle_history(self) -> None:
        if self.history_panel.isVisible():
            self.dismiss_panels()
        else:
            self.open_history()

    def toggle_bookmarks(self) -> None:
        if self.bookmarks_panel.isVisible():
            self.dismiss_panels()
        else:
            self.open_bookmarks()

    def _open_panel(self, panel) -> None:
        self.find_bar.close_bar()
        self.clear_dialog.hide()
        self.settings_dialog.hide()
        self.print_dialog.hide()
        self._hide_collection_dialogs()
        for other in self._panels:
            if other is not panel:
                other.close_panel()
        self.panel_scrim.setGeometry(self._body.rect())
        self.panel_scrim.show()
        self.panel_scrim.raise_()
        self._place_panel(panel)
        panel.open_panel()
        self._sync_permission_popover()

    def _place_panels(self) -> None:
        panel = self.visible_panel
        if panel is None:
            return
        self.panel_scrim.setGeometry(self._body.rect())
        self._place_panel(panel)

    def _place_panel(self, panel) -> None:
        area = self.content.geometry()
        panel.fit_to(area.width() - 12, area.height())
        panel.move(max(area.left(), area.right() - panel.width() - 2), area.top() - 2)
        panel.raise_()

    def close_panels(self) -> None:
        self.suggestions.hide()
        for panel in self._panels:
            panel.close_panel()

    def dismiss_panels(self) -> None:
        if self.visible_panel is None:
            return
        self.close_panels()
        if not self.in_map_mode:
            self.view.setFocus()

    def _on_panel_closed(self) -> None:
        if self.visible_panel is None and self.visible_dialog is None:
            self.panel_scrim.hide()
        self._sync_permission_popover()

    def _open_from_panel(self, url: str, new_page: bool) -> None:
        self.close_panels()
        self.close_map(focus_page=False)
        if new_page:
            self.manager.open_page(url)
        else:
            self.view.load(QUrl(url))
            self.view.setFocus()

    def _saveable_url(self) -> str | None:
        if self.manager.current_id is None:
            return None
        url = self.view.url().toString()
        return url if is_saveable_url(url) else None

    @property
    def current_page_bookmarked(self) -> bool:
        return self._bookmarked

    def toggle_bookmark(self) -> None:
        url = self._saveable_url()
        if url is None or not self._storage.persistent:
            return
        try:
            if self._storage.is_bookmarked(url):
                self._storage.remove_bookmark(url)
            else:
                title = self.view.title()
                self._storage.add_bookmark(url, "" if title == url else title)
        except sqlite3.Error as error:
            logger.warning("Não foi possível alterar o favorito: %s", error)
        self._update_star()
        if self.bookmarks_panel.isVisible():
            self.bookmarks_panel.refresh()

    def _update_star(self) -> None:
        url = self._saveable_url()
        usable = self._storage.persistent and url is not None
        bookmarked = False
        if usable:
            try:
                bookmarked = self._storage.is_bookmarked(url)
            except sqlite3.Error as error:
                logger.warning("Não foi possível ler os favoritos: %s", error)
                usable = False
        self._bookmarked = bookmarked
        self.star_button.setEnabled(usable)
        if bookmarked:
            icons.bind(self.star_button, "star_filled", 18, "accent")
            self.star_button.setToolTip(tr("star.remove"))
        else:
            icons.bind(self.star_button, "star", 18)
            if self._private:
                self.star_button.setToolTip(tr("window.private_star"))
            elif not self._storage.persistent:
                self.star_button.setToolTip(tr("star.unavailable"))
            else:
                self.star_button.setToolTip(tr("star.add"))

    def _on_active_changed(self, node_id: int, previous_id) -> None:
        if self._site_fullscreen_node not in (None, node_id):
            self._end_site_fullscreen()
        self.close_panels()
        self.close_print_dialog()
        if self.find_bar.isVisible():
            if previous_id is not None and previous_id in self.manager.graph:
                self.manager.page_of(previous_id).findText("")
            self.find_bar.close_bar()
        self._loading = self.manager.is_loading(node_id)
        if self._loading:
            self._set_reload_mode("stop", tr("toolbar.stop"))
        else:
            self._set_reload_mode("reload", tr("toolbar.reload"))
        self.find_bar.clear_result()
        self.address.setText(self._current_address_text())
        self.address.setCursorPosition(0)
        self._on_title_changed(self.view.title())
        self._update_nav_buttons()
        self._update_security()
        self._update_star()
        self._update_zoom()
        self._sync_permission_popover()
        self._sync_devtools()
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
        self._update_star()

    def _on_title_changed(self, title: str) -> None:
        base = self._base_title()
        self.setWindowTitle(f"{title} — {base}" if title else base)

    def _on_load_started(self) -> None:
        self._loading = True
        self._set_reload_mode("stop", tr("toolbar.stop"))
        self.find_bar.clear_result()
        self._update_nav_buttons()

    def _on_load_finished(self, _ok: bool) -> None:
        self._loading = False
        self._set_reload_mode("reload", tr("toolbar.reload"))
        self._update_nav_buttons()
        self._update_security()
        if self.find_bar.isVisible():
            self.find_bar.raise_()

    def _set_reload_mode(self, mode: str, tooltip: str) -> None:
        self.reload_button.setProperty("mode", mode)
        icons.bind(self.reload_button, mode)
        self.reload_button.setToolTip(tooltip)

    def _on_theme_changed(self) -> None:
        self.setStyleSheet(theme.stylesheet())
        palette = self.address.palette()
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme.PALETTE["text_secondary"]))
        self.address.setPalette(palette)

    def _on_address_focus_changed(self, focused: bool) -> None:
        self._address_edited = False
        if focused:
            self.close_map(focus_page=False)
        else:
            self.suggestions.hide()
        self.address_field.setProperty("focused", focused)
        style = self.address_field.style()
        style.unpolish(self.address_field)
        style.polish(self.address_field)

    def _update_security(self) -> None:
        state = security_state(
            self.view.url().scheme(),
            certificate_rejected=self.page.displayed_error == ERROR_CERTIFICATE,
            load_failed=self.page.displayed_error == ERROR_NETWORK,
        )
        if state == NEUTRAL:
            self.security_label.hide()
            return
        text, tooltip = security_badge(state)
        self.security_label.setProperty("state", state)
        if text:
            icons.unbind_label(self.security_label)
            self.security_label.setPixmap(QPixmap())
            self.security_label.setText(text)
        else:
            self.security_label.setText("")
            icons.bind_label(self.security_label, "lock", "secure", 16)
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
