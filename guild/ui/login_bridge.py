from __future__ import annotations
from typing import Callable
from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineScript
from guild.ui import login_script

WORLD_ID = QWebEngineScript.ScriptWorldId.ApplicationWorld.value

class LoginBridge(QObject):
    form_seen = Signal()
    login_submitted = Signal(str, str, str)

    def __init__(self, page: QWebEnginePage):
        super().__init__(page)
        self._page = page
        self._channel = QWebChannel(self)
        self._channel.registerObject(login_script.OBJECT_NAME, self)
        page.setWebChannel(self._channel, WORLD_ID)
        script = QWebEngineScript()
        script.setName(login_script.SCRIPT_NAME)
        script.setSourceCode(login_script.source())
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
        script.setWorldId(WORLD_ID)
        script.setRunsOnSubFrames(False)
        page.scripts().insert(script)

    @Slot()
    def formSeen(self) -> None:
        self.form_seen.emit()

    @Slot(str, str, str)
    def loginSubmitted(self, origin: str, username: str, password: str) -> None:
        self.login_submitted.emit(origin, username, password)

    def fill(self, origin: str, username: str, password: str, callback: Callable[[object], None] | None = None) -> None:
        code = login_script.fill_call(origin, username, password)
        self._run(code, callback)

    def probe(self, callback: Callable[[object], None]) -> None:
        self._run(login_script.PROBE_CALL, callback)

    def _run(self, code: str, callback) -> None:
        if callback is None:
            self._page.runJavaScript(code, WORLD_ID)
        else:
            self._page.runJavaScript(code, WORLD_ID, callback)
