from __future__ import annotations
import enum
import logging
import os
from pathlib import Path
from typing import Callable
from PySide6.QtCore import QObject, QStandardPaths, QTimer, Signal
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEngineProfile

logger = logging.getLogger("guild.downloads")

FALLBACK_NAME = "download"
MAX_NAME_BYTES = 200
MAX_SUFFIX_LENGTH = 16
PARTIAL_SUFFIX = ".download"
SERVER_CLOSED_EARLY = 38

_Reason = QWebEngineDownloadRequest.DownloadInterruptReason
_State = QWebEngineDownloadRequest.DownloadState

FAILURE_TEXT = {
    _Reason.FileFailed.value: "erro ao gravar o arquivo",
    _Reason.FileAccessDenied.value: "sem permissão para gravar na pasta",
    _Reason.FileNoSpace.value: "sem espaço em disco",
    _Reason.FileNameTooLong.value: "nome de arquivo longo demais",
    _Reason.FileTooLarge.value: "arquivo grande demais",
    _Reason.FileVirusInfected.value: "arquivo marcado como perigoso",
    _Reason.FileTransientError.value: "erro temporário ao gravar",
    _Reason.FileBlocked.value: "arquivo bloqueado",
    _Reason.FileSecurityCheckFailed.value: "verificação de segurança falhou",
    _Reason.FileTooShort.value: "arquivo incompleto",
    _Reason.FileHashMismatch.value: "arquivo corrompido",
    _Reason.NetworkFailed.value: "falha de rede",
    _Reason.NetworkTimeout.value: "tempo esgotado",
    _Reason.NetworkDisconnected.value: "conexão perdida",
    _Reason.NetworkServerDown.value: "servidor fora do ar",
    _Reason.NetworkInvalidRequest.value: "pedido inválido",
    _Reason.ServerFailed.value: "falha no servidor",
    _Reason.ServerBadContent.value: "conteúdo inválido",
    _Reason.ServerUnauthorized.value: "acesso não autorizado",
    _Reason.ServerCertProblem.value: "problema no certificado do site",
    _Reason.ServerForbidden.value: "acesso proibido pelo servidor",
    _Reason.ServerUnreachable.value: "servidor inacessível",
    SERVER_CLOSED_EARLY: "o servidor encerrou antes do fim",
}
DEFAULT_FAILURE = "o download foi interrompido"

class DownloadState(enum.Enum):
    ACTIVE = "active"
    DONE = "done"
    CANCELLED = "cancelled"
    FAILED = "failed"

def reason_code(reason) -> int:
    value = getattr(reason, "value", reason)
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1

def describe_failure(reason) -> str:
    return FAILURE_TEXT.get(reason_code(reason), DEFAULT_FAILURE)

def split_name(name: str) -> tuple[str, str]:
    suffix = Path(name).suffix
    stem = name[: len(name) - len(suffix)] if suffix else name
    if suffix and stem.lower().endswith(".tar"):
        stem, suffix = stem[:-4], stem[-4:] + suffix
    if len(suffix) > MAX_SUFFIX_LENGTH or stem == "":
        return name, ""
    return stem, suffix

def clean_file_name(name: str) -> str:
    cleaned = "".join("_" if char in "/\\" or ord(char) < 32 else char for char in name).strip()
    if cleaned in ("", ".", ".."):
        return FALLBACK_NAME
    if len(cleaned.encode()) <= MAX_NAME_BYTES:
        return cleaned
    stem, suffix = split_name(cleaned)
    room = MAX_NAME_BYTES - len(suffix.encode())
    shortened = stem.encode()[:room].decode(errors="ignore").rstrip()
    return shortened + suffix

def unique_name(name: str, taken: Callable[[str], bool]) -> str:
    stem, suffix = split_name(name)
    candidate = name
    number = 0
    while taken(candidate):
        number += 1
        candidate = f"{stem} ({number}){suffix}"
    return candidate

def format_size(value: int) -> str:
    if value < 1000:
        return f"{max(value, 0)} B"
    units = ("kB", "MB", "GB", "TB")
    size = value / 1000
    index = 0
    while True:
        digits = 0 if round(size, 1) >= 100 else 1
        if round(size, digits) < 1000 or index == len(units) - 1:
            break
        size /= 1000
        index += 1
    return f"{size:.{digits}f}".replace(".", ",") + f" {units[index]}"

def default_download_folder() -> Path:
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    return Path(location) if location else Path.home()

class DownloadItem(QObject):
    changed = Signal()

    def __init__(self, name: str, folder: Path, request=None, failure: str = "", parent: QObject | None = None):
        super().__init__(parent)
        self.name = name
        self.folder = folder
        self.state = DownloadState.ACTIVE
        self.received = 0
        self.total = 0
        self.failure = ""
        self._request = request
        if request is None:
            self.state = DownloadState.FAILED
            self.failure = failure or DEFAULT_FAILURE
            return
        request.receivedBytesChanged.connect(self._sync)
        request.totalBytesChanged.connect(self._sync)
        request.downloadFileNameChanged.connect(self._sync_name)
        request.stateChanged.connect(self._on_state)

    @property
    def path(self) -> Path:
        return self.folder / self.name

    @property
    def active(self) -> bool:
        return self.state is DownloadState.ACTIVE

    @property
    def progress(self) -> float | None:
        if self.total <= 0:
            return None
        return min(1.0, self.received / self.total)

    def cancel(self) -> None:
        request = self._request
        if request is None:
            return
        try:
            request.cancel()
        except RuntimeError:
            pass
        if self.active:
            self._finish(DownloadState.CANCELLED)

    def _read(self) -> bool:
        request = self._request
        if request is None:
            return False
        try:
            received, total = request.receivedBytes(), request.totalBytes()
        except RuntimeError:
            self._finish(DownloadState.FAILED, DEFAULT_FAILURE)
            return False
        changed = (received, total) != (self.received, self.total)
        self.received, self.total = received, total
        return changed

    def _sync(self, *_args) -> None:
        if self.active and self._read():
            self.changed.emit()

    def _sync_name(self, *_args) -> None:
        request = self._request
        if request is None or not self.active:
            return
        try:
            name = request.downloadFileName()
        except RuntimeError:
            return
        if name and name != self.name:
            self.name = name
            self.changed.emit()

    def _on_state(self, state) -> None:
        if not self.active:
            return
        if state == _State.DownloadCompleted:
            self._read()
            self.total = max(self.total, self.received)
            self._finish(DownloadState.DONE)
        elif state == _State.DownloadCancelled:
            self._finish(DownloadState.CANCELLED)
        elif state == _State.DownloadInterrupted:
            request = self._request
            self._read()
            self._finish(DownloadState.FAILED, describe_failure(request.interruptReason()))
            try:
                request.cancel()
            except RuntimeError:
                pass
        else:
            self._sync()

    def _finish(self, state: DownloadState, failure: str = "") -> None:
        self.state = state
        self.failure = failure
        self._request = None
        self.changed.emit()

class DownloadController(QObject):
    item_added = Signal(object)

    def __init__(
        self,
        profile: QWebEngineProfile | None,
        manager,
        folder: Callable[[], Path] = default_download_folder,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._manager = manager
        self._folder = folder
        self._active: list[DownloadItem] = []
        self._reserved: dict[DownloadItem, Path] = {}
        (profile or QWebEngineProfile.defaultProfile()).downloadRequested.connect(self._on_requested)

    @property
    def active_items(self) -> list[DownloadItem]:
        return list(self._active)

    def cancel_all(self) -> None:
        for item in list(self._active):
            item.cancel()

    def _taken(self, folder: Path, name: str) -> bool:
        path = folder / name
        return path in self._reserved.values() or path.exists() or (folder / (name + PARTIAL_SUFFIX)).exists()

    @staticmethod
    def _offered_name(request) -> str:
        offered = request.suggestedFileName() or request.downloadFileName()
        return offered.rsplit("/", 1)[-1]

    def _on_requested(self, request) -> None:
        if request.isSavePageDownload():
            return
        page = request.page()
        node_id = None if page is None else self._manager.node_of(page)
        if node_id is None:
            return
        name = clean_file_name(self._offered_name(request))
        folder = Path(self._folder())
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if not os.access(folder, os.W_OK):
                raise PermissionError(str(folder))
        except OSError as error:
            logger.warning("Pasta de downloads indisponível (%s): %s", folder, error)
            self.item_added.emit(DownloadItem(name, folder, None, f"não foi possível salvar em {folder.name or folder}", self))
            return
        name = unique_name(name, lambda candidate: self._taken(folder, candidate))
        request.setDownloadDirectory(str(folder))
        request.setDownloadFileName(name)
        item = DownloadItem(name, folder, request, parent=self)
        self._reserved[item] = item.path
        self._active.append(item)
        item.changed.connect(lambda item=item: self._on_item_changed(item))
        request.accept()
        self.item_added.emit(item)
        if self._manager.is_blank_child(node_id):
            QTimer.singleShot(0, self, lambda: self._close_if_blank(node_id))

    def _close_if_blank(self, node_id: int) -> None:
        if self._manager.is_blank_child(node_id):
            self._manager.close_page(node_id)

    def _on_item_changed(self, item: DownloadItem) -> None:
        if item.active or item not in self._active:
            return
        self._active.remove(item)
        self._reserved.pop(item, None)
