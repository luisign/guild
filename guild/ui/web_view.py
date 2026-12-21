from __future__ import annotations
from PySide6.QtGui import QAction
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QMenu
from guild.i18n import tr

WebAction = QWebEnginePage.WebAction

class GuildWebView(QWebEngineView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.last_menu: QMenu | None = None

    def _page_action(self, menu: QMenu, text: str, action: WebAction) -> QAction:
        entry = menu.addAction(text)
        entry.setEnabled(self.pageAction(action).isEnabled())
        entry.triggered.connect(lambda: self.triggerPageAction(action))
        return entry

    def build_context_menu(self) -> QMenu | None:
        request = self.lastContextMenuRequest()
        if request is None:
            return None
        menu = QMenu(self)
        link = request.linkUrl()
        if link.isValid() and not link.isEmpty():
            self._page_action(menu, tr("web.open_link_page"), WebAction.OpenLinkInNewBackgroundTab)
            self._page_action(menu, tr("web.open_link_window"), WebAction.OpenLinkInNewWindow)
            self._page_action(menu, tr("web.copy_link"), WebAction.CopyLinkToClipboard)
            menu.addSeparator()
        if request.isContentEditable():
            self._page_action(menu, tr("web.cut"), WebAction.Cut)
            self._page_action(menu, tr("web.copy"), WebAction.Copy)
            self._page_action(menu, tr("web.paste"), WebAction.Paste)
            menu.addSeparator()
        elif request.selectedText():
            self._page_action(menu, tr("web.copy"), WebAction.Copy)
            menu.addSeparator()
        self._page_action(menu, tr("web.back"), WebAction.Back)
        self._page_action(menu, tr("web.forward"), WebAction.Forward)
        self._page_action(menu, tr("web.reload"), WebAction.Reload)
        return menu

    def contextMenuEvent(self, event) -> None:
        menu = self.build_context_menu()
        if menu is None:
            super().contextMenuEvent(event)
            return
        self.last_menu = menu
        menu.popup(event.globalPos())
        event.accept()
