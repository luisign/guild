from __future__ import annotations
import logging
from dataclasses import dataclass
from functools import partial
from PySide6.QtCore import QObject, QTimer, Signal
from guild.core.logins import acceptable, origin_of
from guild.core.page_manager import PageManager
from guild.core.vault_worker import Outcome, VaultWorker

logger = logging.getLogger("guild.logins")

POLL_MS = 800
MAX_POLLS = 18
ARM_MS = 3000

SAVE = "save"
UPDATE = "update"
UNAVAILABLE = "unavailable"
FAILED = "failed"

@dataclass
class Offer:
    kind: str
    origin: str
    username: str = ""
    password: str = ""
    armed: bool = False

@dataclass
class _Candidate:
    origin: str
    username: str
    password: str
    polls: int = 0
    loading: bool = False
    navigated: bool = False

class LoginController(QObject):
    offer_changed = Signal(int)

    def __init__(self, manager: PageManager, storage, vault: VaultWorker, parent: QObject | None = None):
        super().__init__(parent)
        self._manager = manager
        self._storage = storage
        self._vault = vault
        self._candidates: dict[int, _Candidate] = {}
        self._offers: dict[int, Offer] = {}
        self._closed = False
        manager.login_form_seen.connect(self._on_form_seen)
        manager.login_submitted.connect(self._on_submitted)
        manager.load_started.connect(self._on_load_started)
        manager.load_finished.connect(self._on_load_finished)
        manager.page_closed.connect(self.forget)

    def offer(self, node_id: int) -> Offer | None:
        return self._offers.get(node_id)

    def accept(self, node_id: int) -> None:
        offer = self._offers.pop(node_id, None)
        if offer is None:
            return
        self.offer_changed.emit(node_id)
        if offer.kind in (SAVE, UPDATE):
            self._vault.store(offer.origin, offer.username, offer.password, partial(self._stored, node_id, offer))

    def decline(self, node_id: int) -> None:
        if self._offers.pop(node_id, None) is not None:
            self.offer_changed.emit(node_id)

    def forget(self, node_id: int) -> None:
        self._candidates.pop(node_id, None)
        self.decline(node_id)

    def close(self) -> None:
        self._closed = True
        self._candidates.clear()
        self._offers.clear()

    def _page(self, node_id: int):
        if self._closed or node_id not in self._manager.graph:
            return None
        return self._manager.page_of(node_id)

    def _origin_of_page(self, node_id: int) -> str | None:
        page = self._page(node_id)
        if page is None or page.displayed_error is not None:
            return None
        return origin_of(bytes(page.url().toEncoded()).decode("ascii"))

    def _on_form_seen(self, node_id: int) -> None:
        if not self._vault.available:
            return
        origin = self._origin_of_page(node_id)
        if origin is None:
            return
        saved = self._storage.logins(origin)
        if len(saved) != 1:
            return
        username = saved[0].username
        self._vault.read(origin, username, partial(self._fill, node_id, origin, username))

    def _fill(self, node_id: int, origin: str, username: str, outcome: Outcome) -> None:
        if self._closed or not outcome.ok:
            return
        if outcome.value is None:
            self._storage.delete_login(origin, username)
            return
        bridge = self._manager.login_bridge_of(node_id)
        if bridge is not None and self._origin_of_page(node_id) == origin:
            bridge.fill(origin, username, outcome.value)

    def _on_submitted(self, node_id: int, claimed: str, username: str, password: str) -> None:
        origin = self._origin_of_page(node_id)
        username = username.strip()
        if origin is None or origin != claimed or not acceptable(username, password):
            return
        if not self._vault.available and self._vault.unavailable_noticed:
            return
        self.decline(node_id)
        candidate = _Candidate(origin, username, password)
        self._candidates[node_id] = candidate
        self._wait(node_id, candidate)

    def _wait(self, node_id: int, candidate: _Candidate) -> None:
        QTimer.singleShot(POLL_MS, self, partial(self._poll, node_id, candidate))

    def _poll(self, node_id: int, candidate: _Candidate) -> None:
        if self._closed or self._candidates.get(node_id) is not candidate:
            return
        candidate.polls += 1
        bridge = self._manager.login_bridge_of(node_id)
        if bridge is None or candidate.polls > MAX_POLLS:
            del self._candidates[node_id]
        elif candidate.loading:
            self._wait(node_id, candidate)
        else:
            bridge.probe(partial(self._probed, node_id, candidate))

    def _probed(self, node_id: int, candidate: _Candidate, has_form) -> None:
        if self._closed or self._candidates.get(node_id) is not candidate:
            return
        if not isinstance(has_form, bool) or (has_form and not candidate.navigated):
            self._wait(node_id, candidate)
        elif has_form:
            del self._candidates[node_id]
        else:
            del self._candidates[node_id]
            self._decide(node_id, candidate)

    def _decide(self, node_id: int, candidate: _Candidate) -> None:
        if not self._vault.available:
            if not self._vault.unavailable_noticed:
                self._vault.unavailable_noticed = True
                self._offer(node_id, Offer(UNAVAILABLE, candidate.origin))
            return
        if self._storage.login(candidate.origin, candidate.username) is None:
            self._offer(node_id, Offer(SAVE, candidate.origin, candidate.username, candidate.password))
            return
        self._vault.read(candidate.origin, candidate.username, partial(self._compared, node_id, candidate))

    def _compared(self, node_id: int, candidate: _Candidate, outcome: Outcome) -> None:
        if self._closed or not outcome.ok or outcome.value == candidate.password:
            return
        kind = SAVE if outcome.value is None else UPDATE
        self._offer(node_id, Offer(kind, candidate.origin, candidate.username, candidate.password))

    def _offer(self, node_id: int, offer: Offer) -> None:
        if self._page(node_id) is None:
            return
        self._offers[node_id] = offer
        QTimer.singleShot(ARM_MS, self, partial(self._arm, node_id, offer))
        self.offer_changed.emit(node_id)

    def _arm(self, node_id: int, offer: Offer) -> None:
        if self._offers.get(node_id) is offer:
            offer.armed = True

    def _stored(self, node_id: int, offer: Offer, outcome: Outcome) -> None:
        if self._closed:
            return
        if outcome.ok:
            self._storage.add_login(offer.origin, offer.username)
            return
        self._offer(node_id, Offer(FAILED, offer.origin, offer.username))

    def _on_load_started(self, node_id: int) -> None:
        candidate = self._candidates.get(node_id)
        if candidate is not None:
            candidate.loading = True
            candidate.navigated = True
        offer = self._offers.get(node_id)
        if offer is not None and offer.armed:
            self.decline(node_id)

    def _on_load_finished(self, node_id: int, _ok: bool) -> None:
        candidate = self._candidates.get(node_id)
        if candidate is not None:
            candidate.loading = False
