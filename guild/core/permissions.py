from __future__ import annotations
from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtWebEngineCore import QWebEnginePermission
from guild.i18n import tr

PermissionType = QWebEnginePermission.PermissionType

ALLOW = "allow"
BLOCK = "block"
DISMISS = "dismiss"
DECISIONS = (ALLOW, BLOCK, DISMISS)

_PHRASE_KEYS = {
    PermissionType.MediaVideoCapture: "permission.phrase.camera",
    PermissionType.MediaAudioCapture: "permission.phrase.microphone",
    PermissionType.MediaAudioVideoCapture: "permission.phrase.camera_microphone",
    PermissionType.DesktopVideoCapture: "permission.phrase.screen",
    PermissionType.DesktopAudioVideoCapture: "permission.phrase.screen_audio",
    PermissionType.Geolocation: "permission.phrase.location",
    PermissionType.Notifications: "permission.phrase.notifications",
    PermissionType.ClipboardReadWrite: "permission.phrase.clipboard",
    PermissionType.LocalFontsAccess: "permission.phrase.fonts",
    PermissionType.MouseLock: "permission.phrase.mouse_lock",
}

def phrase_for(permission_type) -> str | None:
    key = _PHRASE_KEYS.get(permission_type)
    return None if key is None else tr(key)

def origin_label(origin: QUrl) -> str:
    host = origin.host()
    if not host:
        return tr("permission.local_origin")
    if host.isascii():
        return host
    return bytes(QUrl.toAce(host)).decode("ascii")

class PermissionQueue(QObject):
    changed = Signal(int)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._pending: dict[int, list] = {}

    def add(self, node_id: int, permission) -> bool:
        if not permission.isValid():
            return False
        if phrase_for(permission.permissionType()) is None:
            permission.deny()
            return False
        self._pending.setdefault(node_id, []).append(permission)
        self.changed.emit(node_id)
        return True

    def count(self, node_id: int) -> int:
        return len(self._pending.get(node_id, ()))

    def current(self, node_id: int):
        queue = self._pending.get(node_id)
        return queue[0] if queue else None

    def answer(self, node_id: int, decision: str) -> bool:
        if decision not in DECISIONS:
            raise ValueError(decision)
        head = self.current(node_id)
        if head is None:
            return False
        kind, origin = head.permissionType(), head.origin()
        queue = self._pending[node_id]
        same = [p for p in queue if p.permissionType() == kind and p.origin() == origin]
        rest = [p for p in queue if not any(p is q for q in same)]
        if rest:
            self._pending[node_id] = rest
        else:
            del self._pending[node_id]
        for permission in same:
            self._apply(permission, decision)
        self.changed.emit(node_id)
        return True

    @staticmethod
    def _apply(permission, decision: str) -> None:
        if not permission.isValid():
            return
        if decision == ALLOW:
            permission.grant()
            return
        permission.deny()
        if decision == DISMISS:
            permission.reset()

    def drop(self, node_id: int) -> None:
        if self._pending.pop(node_id, None) is not None:
            self.changed.emit(node_id)
