from __future__ import annotations

import json

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtWebEngineCore import (
    QWebEngineLoadingInfo,
    QWebEngineNewWindowRequest,
    QWebEnginePage,
    QWebEngineProfile,
)

from guild.ui.error_pages import render_certificate_error, render_network_error

_HANDLED_DOMAINS = {
    QWebEngineLoadingInfo.ErrorDomain.ConnectionErrorDomain,
    QWebEngineLoadingInfo.ErrorDomain.DnsErrorDomain,
    QWebEngineLoadingInfo.ErrorDomain.InternalErrorDomain,
}
_CERTIFICATE_DOMAIN = QWebEngineLoadingInfo.ErrorDomain.CertificateErrorDomain
_ERR_ABORTED = -3

ERROR_NONE = None
ERROR_CERTIFICATE = "certificate"
ERROR_NETWORK = "network"

class BrowserPage(QWebEnginePage):
    error_changed = Signal()
    new_window_blocked = Signal(QUrl)
    child_requested = Signal(object, bool)

    def __init__(self, profile: QWebEngineProfile | None = None, parent=None):
        if profile is None:
            super().__init__(parent)
        else:
            super().__init__(profile, parent)
        self.error_kind: str | None = ERROR_NONE

        self.certificateError.connect(self._on_certificate_error)
        self.loadingChanged.connect(self._on_loading_changed)
        self.newWindowRequested.connect(self._on_new_window_requested)

    def _on_certificate_error(self, error) -> None:
        error.rejectCertificate()

    def _set_error_kind(self, kind: str | None) -> None:
        if kind != self.error_kind:
            self.error_kind = kind
            self.error_changed.emit()

    def _on_loading_changed(self, info: QWebEngineLoadingInfo) -> None:
        status = info.status()
        if status == QWebEngineLoadingInfo.LoadStatus.LoadStartedStatus:
            self._set_error_kind(ERROR_NONE)
            return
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
        self._show_error_page(kind, info.errorString(), info.url().toString())

    def _show_error_page(self, kind: str, error_string: str, url: str) -> None:
        self._set_error_kind(kind)
        if kind == ERROR_CERTIFICATE:
            html = render_certificate_error(url, error_string)
        else:
            html = render_network_error(url, error_string)
        script = f"document.open();document.write({json.dumps(html)});document.close();0"
        QTimer.singleShot(0, self, lambda: self.runJavaScript(script))

    def _on_new_window_requested(self, request: QWebEngineNewWindowRequest) -> None:

        if not request.isUserInitiated():
            self.new_window_blocked.emit(request.requestedUrl())
            return
        background = request.destination() == QWebEngineNewWindowRequest.DestinationType.InNewBackgroundTab
        self.child_requested.emit(request, background)
