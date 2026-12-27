from __future__ import annotations
import json
from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtWebEngineCore import (
    QWebEngineLoadingInfo,
    QWebEngineNewWindowRequest,
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
)

from guild.ui import scaling, start_page, theme
from guild.ui.error_pages import render_certificate_error, render_network_error
from guild.utils import zoom
from guild.utils.constants import BLANK_URL

_HANDLED_DOMAINS = {
    QWebEngineLoadingInfo.ErrorDomain.ConnectionErrorDomain,
    QWebEngineLoadingInfo.ErrorDomain.DnsErrorDomain,
    QWebEngineLoadingInfo.ErrorDomain.InternalErrorDomain,
}
_CERTIFICATE_DOMAIN = QWebEngineLoadingInfo.ErrorDomain.CertificateErrorDomain
_ERR_ABORTED = -3

SOURCE_SCHEMES = ("http", "https", "file")

ERROR_NONE = None
ERROR_CERTIFICATE = "certificate"
ERROR_NETWORK = "network"

class BrowserPage(QWebEnginePage):
    error_changed = Signal()
    new_window_blocked = Signal(QUrl)
    child_requested = Signal(object, bool)
    search_requested = Signal(str)
    zoom_changed = Signal(int)

    def __init__(self, profile: QWebEngineProfile | None = None, parent=None):
        if profile is None:
            super().__init__(parent)
        else:
            super().__init__(profile, parent)
        self.settings().setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        self._zoom_percent = zoom.DEFAULT_PERCENT
        self.setZoomFactor(scaling.page_zoom())
        self.error_kind: str | None = ERROR_NONE
        self.displayed_error: str | None = ERROR_NONE
        self._error_url = QUrl()

        self.certificateError.connect(self._on_certificate_error)
        self.loadingChanged.connect(self._on_loading_changed)
        self.urlChanged.connect(self._on_url_changed)
        self.newWindowRequested.connect(self._on_new_window_requested)
        self.urlChanged.connect(self._sync_background)
        theme.notifier.changed.connect(self._sync_background)
        theme.notifier.changed.connect(self._refresh_start_page)
        self.loadFinished.connect(self._refresh_start_page)
        self._sync_background()

    @property
    def zoom_percent(self) -> int:
        return self._zoom_percent

    def set_zoom_percent(self, percent: int) -> None:
        if percent == self._zoom_percent:
            return
        self._zoom_percent = percent
        self.setZoomFactor(zoom.factor_for(percent, scaling.page_zoom()))
        self.zoom_changed.emit(percent)

    def step_zoom(self, direction: int) -> None:
        self.set_zoom_percent(zoom.next_percent(self._zoom_percent, direction, scaling.page_zoom()))

    def reset_zoom(self) -> None:
        self.set_zoom_percent(zoom.DEFAULT_PERCENT)

    def _sync_background(self, *_args) -> None:
        url = self.url()
        blank = url.isEmpty() or url.toString() == BLANK_URL
        if blank and theme.is_dark():
            self.setBackgroundColor(QColor(theme.PALETTE["background"]))
        else:
            self.setBackgroundColor(QColor(Qt.GlobalColor.white))

    @property
    def can_view_source(self) -> bool:
        return self.url().scheme().lower() in SOURCE_SCHEMES and self.displayed_error is None

    def view_source(self) -> bool:
        if not self.can_view_source:
            return False
        self.triggerAction(QWebEnginePage.WebAction.ViewSource)
        return True

    def show_start_page(self) -> None:
        self.setHtml(start_page.html_for(theme.is_dark()), QUrl(BLANK_URL))

    def _refresh_start_page(self, *_args) -> None:
        if self.url().toString() == BLANK_URL:
            self.runJavaScript(start_page.refresh_script(theme.is_dark()))

    def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:
        if not start_page.is_search_url(url):
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)
        from_start_page = (
            is_main_frame
            and nav_type == QWebEnginePage.NavigationType.NavigationTypeFormSubmitted
            and self.url().toString() == BLANK_URL
        )
        if from_start_page:
            text = start_page.search_text(url)
            QTimer.singleShot(0, self, lambda: self.search_requested.emit(text))
        return False

    def _on_certificate_error(self, error) -> None:
        error.rejectCertificate()

    def _set_error_kind(self, kind: str | None) -> None:
        if kind != self.error_kind:
            self.error_kind = kind
            self.error_changed.emit()

    def _set_displayed_error(self, kind: str | None, url: QUrl | None = None) -> None:
        self._error_url = QUrl() if url is None else url
        if kind != self.displayed_error:
            self.displayed_error = kind
            self.error_changed.emit()

    def _on_url_changed(self, url: QUrl) -> None:
        if url != self._error_url:
            self._set_displayed_error(ERROR_NONE)

    def _on_loading_changed(self, info: QWebEngineLoadingInfo) -> None:
        status = info.status()
        if status == QWebEngineLoadingInfo.LoadStatus.LoadStartedStatus:
            self._set_error_kind(ERROR_NONE)
            return
        if status == QWebEngineLoadingInfo.LoadStatus.LoadSucceededStatus:
            self._set_displayed_error(ERROR_NONE)
        if status != QWebEngineLoadingInfo.LoadStatus.LoadFailedStatus:
            return
        if info.errorCode() == _ERR_ABORTED:
            return
        domain = info.errorDomain()
        if domain == _CERTIFICATE_DOMAIN:
            kind = ERROR_CERTIFICATE
        elif domain in _HANDLED_DOMAINS:
            kind = ERROR_NETWORK
        else:
            return
        self._show_error_page(kind, info.errorString(), info.url())

    def _show_error_page(self, kind: str, error_string: str, url: QUrl) -> None:
        self._set_displayed_error(kind, url)
        self._set_error_kind(kind)
        text = url.toString()
        if kind == ERROR_CERTIFICATE:
            html = render_certificate_error(text, error_string)
        else:
            html = render_network_error(text, error_string)
        script = f"document.open();document.write({json.dumps(html)});document.close();0"
        QTimer.singleShot(0, self, lambda: self.runJavaScript(script))

    def _on_new_window_requested(self, request: QWebEngineNewWindowRequest) -> None:

        if not request.isUserInitiated():
            self.new_window_blocked.emit(request.requestedUrl())
            return
        background = request.destination() == QWebEngineNewWindowRequest.DestinationType.InNewBackgroundTab
        self.child_requested.emit(request, background)
