from __future__ import annotations
from dataclasses import dataclass, field
from functools import partial
from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWebEngineCore import QWebEngineNewWindowRequest, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QStackedWidget
from guild.core.navigation_graph import NavigationGraph
from guild.core.permissions import PermissionQueue
from guild.core.session import SessionPage, SessionSnapshot
from guild.ui.browser_page import BrowserPage
from guild.ui.login_bridge import LoginBridge
from guild.ui.web_view import GuildWebView
from guild.utils.constants import BLANK_URL

@dataclass
class _Entry:
    page: BrowserPage
    view: QWebEngineView
    loading: bool = False
    icon: QIcon = field(default_factory=QIcon)
    pending_url: str | None = None
    restored_url: str | None = None
    logins: LoginBridge | None = None

class PageManager(QObject):
    active_changed = Signal(int, object)
    page_opened = Signal(int)
    page_closed = Signal(int)
    node_changed = Signal(int)
    node_moved = Signal(int)
    unseen_changed = Signal()
    icon_changed = Signal(int)

    url_changed = Signal(int, QUrl)
    title_changed = Signal(int, str)
    load_started = Signal(int)
    load_finished = Signal(int, bool)
    error_changed = Signal(int)
    find_finished = Signal(int, object)
    popup_blocked = Signal(QUrl)
    window_requested = Signal(object)
    search_requested = Signal(int, str)
    zoom_changed = Signal(int, int)
    fullscreen_requested = Signal(int, object)
    print_requested = Signal(int)
    inspect_requested = Signal(int)
    login_form_seen = Signal(int)
    login_submitted = Signal(int, str, str, str)

    def __init__(self, profile: QWebEngineProfile | None = None, parent: QObject | None = None, logins: bool = False):
        super().__init__(parent)
        self._profile = profile
        self._logins = logins
        self.graph = NavigationGraph()
        self.permissions = PermissionQueue(self)
        self.stack = QStackedWidget()
        self._entries: dict[int, _Entry] = {}

    @property
    def current_id(self) -> int | None:
        return self.graph.active_id

    @property
    def current_view(self) -> QWebEngineView | None:
        return None if self.current_id is None else self._entries[self.current_id].view

    @property
    def current_page(self) -> BrowserPage | None:
        return None if self.current_id is None else self._entries[self.current_id].page

    def node_of(self, page) -> int | None:
        for node_id, entry in self._entries.items():
            if entry.page is page:
                return node_id
        return None

    def is_blank_child(self, node_id: int) -> bool:
        entry = self._entries.get(node_id)
        if entry is None or self.graph.parent(node_id) is None:
            return False
        url = entry.page.url()
        return url.isEmpty() or url.toString() == BLANK_URL

    def view_of(self, node_id: int) -> QWebEngineView:
        return self._entries[node_id].view

    def login_bridge_of(self, node_id: int) -> LoginBridge | None:
        entry = self._entries.get(node_id)
        return None if entry is None else entry.logins

    def page_of(self, node_id: int) -> BrowserPage:
        return self._entries[node_id].page

    def is_loading(self, node_id: int) -> bool:
        return self._entries[node_id].loading

    def icon_of(self, node_id: int) -> QIcon:
        return self._entries[node_id].icon

    def mark_all_seen(self) -> None:
        if not self.graph.has_unseen:
            return
        self.graph.mark_all_seen()
        self.unseen_changed.emit()

    def open_page(
        self,
        url: str = BLANK_URL,
        parent_id: int | None = None,
        activate: bool = True,
        load: bool = True,
        position: tuple[float, float] | None = None,
    ) -> int:
        previous = self.graph.active_id
        node = self.graph.create(parent_id=parent_id, url=url, activate=activate, position=position)
        entry = self._make_entry(node.id)
        if load:
            self._load(entry, url)
        self.page_opened.emit(node.id)
        if self.graph.active_id == node.id:
            self._show_active(previous)
        else:
            self.unseen_changed.emit()
        return node.id

    def move_node(self, node_id: int, x: float, y: float) -> None:
        self.graph.move(node_id, x, y)
        self.node_moved.emit(node_id)

    def is_pending(self, node_id: int) -> bool:
        return self._entries[node_id].pending_url is not None

    def take_restored_url(self, node_id: int) -> str | None:
        entry = self._entries.get(node_id)
        if entry is None:
            return None
        url, entry.restored_url = entry.restored_url, None
        return url

    def restore(self, snapshot: SessionSnapshot, load_active: bool = True) -> bool:
        if self._entries or not snapshot.pages or snapshot.active_id is None:
            return False
        nodes = self.graph.restore(snapshot.pages, snapshot.active_id)
        for node in nodes:
            entry = self._make_entry(node.id)
            entry.pending_url = node.url
        for node in nodes:
            self.page_opened.emit(node.id)
        self._show_active(None, load=load_active)
        return True

    def replace(self, snapshot: SessionSnapshot) -> bool:
        if not snapshot.pages or snapshot.active_id is None:
            return False
        offset = self.graph.next_id - min(page.page_id for page in snapshot.pages)
        pages = tuple(
            SessionPage(
                page.page_id + offset,
                None if page.parent_id is None else page.parent_id + offset,
                page.url,
                page.title,
                page.x,
                page.y,
                page.order + offset,
            )
            for page in snapshot.pages
        )
        self._discard_all()
        return self.restore(SessionSnapshot(pages, snapshot.active_id + offset), load_active=False)

    def _discard_all(self) -> None:
        entries, self._entries = self._entries, {}
        self.graph.reset()
        for node_id, entry in entries.items():
            self.permissions.drop(node_id)
            self.stack.removeWidget(entry.view)
            entry.view.deleteLater()
        for node_id in entries:
            self.page_closed.emit(node_id)
        self.unseen_changed.emit()

    def load_pending(self, node_id: int | None) -> None:
        entry = self._entries.get(node_id)
        if entry is None or entry.pending_url is None:
            return
        url, entry.pending_url = entry.pending_url, None
        entry.restored_url = url
        self._load(entry, url)

    def activate(self, node_id: int) -> None:
        had_unseen = self.graph.has_unseen
        previous = self.graph.active_id
        self.graph.activate(node_id)
        self._show_active(previous)
        if had_unseen != self.graph.has_unseen:
            self.unseen_changed.emit()

    def activate_neighbor(self, step: int) -> None:
        target = self.graph.neighbor_by_creation(step)
        if target is not None and target != self.graph.active_id:
            self.activate(target)

    def close_page(self, node_id: int) -> None:
        if node_id not in self._entries:
            return
        previous = self.graph.active_id
        entry = self._entries.pop(node_id)
        self.permissions.drop(node_id)
        result = self.graph.close(node_id)

        if result.new_page is not None:
            new_entry = self._make_entry(result.new_page.id)
            self._load(new_entry, BLANK_URL)

        self.stack.removeWidget(entry.view)
        entry.view.deleteLater()
        self.page_closed.emit(node_id)
        if result.new_page is not None:
            self.page_opened.emit(result.new_page.id)

        if previous == node_id:
            self._show_active(None)
        self.unseen_changed.emit()

    def _show_active(self, previous: int | None, load: bool = True) -> None:
        active = self.graph.active_id
        if active is None or active == previous:
            return
        entry = self._entries[active]
        if load:
            self.load_pending(active)
        self.stack.setCurrentWidget(entry.view)
        self.active_changed.emit(active, previous)

    @staticmethod
    def _load(entry: _Entry, url: str) -> None:
        if url == BLANK_URL:
            entry.page.show_start_page()
        else:
            entry.view.load(QUrl(url))

    def _make_entry(self, node_id: int) -> _Entry:
        view = GuildWebView()
        page = BrowserPage(self._profile, view)
        view.setPage(page)
        entry = _Entry(page, view)
        self._entries[node_id] = entry
        self.stack.addWidget(view)

        view.urlChanged.connect(partial(self._on_url_changed, node_id))
        view.titleChanged.connect(partial(self._on_title_changed, node_id))
        view.iconChanged.connect(partial(self._on_icon_changed, node_id))
        view.loadStarted.connect(partial(self._on_load_started, node_id))
        view.loadFinished.connect(partial(self._on_load_finished, node_id))
        page.error_changed.connect(partial(self._on_error_changed, node_id))
        page.findTextFinished.connect(partial(self._on_find_finished, node_id))
        page.new_window_blocked.connect(self.popup_blocked)
        page.permissionRequested.connect(partial(self._on_permission_requested, node_id))
        page.child_requested.connect(partial(self._on_child_requested, node_id))
        view.open_image_requested.connect(partial(self._on_open_image_requested, node_id))
        view.inspect_requested.connect(partial(self._on_inspect_requested, node_id))
        page.search_requested.connect(partial(self._on_search_requested, node_id))
        page.zoom_changed.connect(partial(self._on_zoom_changed, node_id))
        page.fullScreenRequested.connect(partial(self._on_fullscreen_requested, node_id))
        page.printRequested.connect(partial(self._on_print_requested, node_id))
        page.windowCloseRequested.connect(
            lambda i=node_id: QTimer.singleShot(0, self, partial(self.close_page, i))
        )
        if self._logins:
            entry.logins = LoginBridge(page)
            entry.logins.form_seen.connect(partial(self._on_login_form_seen, node_id))
            entry.logins.login_submitted.connect(partial(self._on_login_submitted, node_id))
        return entry

    def _on_login_form_seen(self, node_id: int) -> None:
        if node_id in self._entries:
            self.login_form_seen.emit(node_id)

    def _on_login_submitted(self, node_id: int, origin: str, username: str, password: str) -> None:
        if node_id in self._entries:
            self.login_submitted.emit(node_id, origin, username, password)

    def _on_search_requested(self, node_id: int, text: str) -> None:
        if node_id in self._entries:
            self.search_requested.emit(node_id, text)

    def _on_zoom_changed(self, node_id: int, percent: int) -> None:
        if node_id in self._entries:
            self.zoom_changed.emit(node_id, percent)

    def _on_print_requested(self, node_id: int) -> None:
        if node_id in self._entries:
            self.print_requested.emit(node_id)

    def _on_fullscreen_requested(self, node_id: int, request) -> None:
        if node_id in self._entries:
            self.fullscreen_requested.emit(node_id, request)
        else:
            request.reject()

    def _on_child_requested(self, parent_id: int, request, background: bool) -> None:
        if parent_id not in self._entries:
            return
        if request.destination() == QWebEngineNewWindowRequest.DestinationType.InNewWindow:
            self.window_requested.emit(request)
            return
        child_id = self.open_page(
            url=request.requestedUrl().toString(),
            parent_id=parent_id,
            activate=not background,
            load=False,
        )
        request.openIn(self._entries[child_id].page)

    def _on_open_image_requested(self, parent_id: int, url: QUrl) -> None:
        if parent_id in self._entries:
            self.open_page(url.toString(), parent_id=parent_id, activate=False)

    def _on_inspect_requested(self, node_id: int) -> None:
        if node_id in self._entries:
            self.inspect_requested.emit(node_id)

    def _on_url_changed(self, node_id: int, url: QUrl) -> None:
        if node_id not in self._entries:
            return
        self.graph.update(node_id, url=url.toString())
        self.url_changed.emit(node_id, url)
        self.node_changed.emit(node_id)

    def _on_title_changed(self, node_id: int, title: str) -> None:
        if node_id not in self._entries:
            return
        node = self.graph.get(node_id)
        self.graph.update(node_id, title="" if title in (node.url, BLANK_URL) else title)
        self.title_changed.emit(node_id, title)
        self.node_changed.emit(node_id)

    def _on_icon_changed(self, node_id: int, icon: QIcon) -> None:
        if node_id in self._entries:
            self._entries[node_id].icon = icon
            self.icon_changed.emit(node_id)

    def _on_permission_requested(self, node_id: int, permission) -> None:
        if node_id in self._entries:
            self.permissions.add(node_id, permission)
        else:
            permission.deny()

    def _on_load_started(self, node_id: int) -> None:
        if node_id in self._entries:
            self._entries[node_id].loading = True
            self.permissions.drop(node_id)
            self.load_started.emit(node_id)

    def _on_load_finished(self, node_id: int, ok: bool) -> None:
        if node_id in self._entries:
            self._entries[node_id].loading = False
            self.load_finished.emit(node_id, ok)

    def _on_error_changed(self, node_id: int) -> None:
        if node_id in self._entries:
            self.error_changed.emit(node_id)

    def _on_find_finished(self, node_id: int, result) -> None:
        if node_id in self._entries:
            self.find_finished.emit(node_id, result)
