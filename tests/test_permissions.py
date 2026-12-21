import pytest
pytest.importorskip("PySide6.QtWebEngineWidgets")
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEnginePermission
from guild.core.permissions import (
    ALLOW,
    BLOCK,
    DISMISS,
    PermissionQueue,
    origin_label,
    phrase_for,
)
from guild.ui.permission_popover import MAX_WIDTH, MIN_WIDTH, PermissionPopover
from guild.i18n import tr

PermissionType = QWebEnginePermission.PermissionType

class FakePermission:
    def __init__(self, kind=PermissionType.Notifications, origin="https://example.com", valid=True, log=None):
        self._kind = kind
        self._origin = QUrl(origin)
        self.valid = valid
        self.log = [] if log is None else log

    def isValid(self):
        return self.valid

    def permissionType(self):
        return self._kind

    def origin(self):
        return self._origin

    def grant(self):
        self.log.append((id(self), "grant"))

    def deny(self):
        self.log.append((id(self), "deny"))

    def reset(self):
        self.log.append((id(self), "reset"))

    def actions(self):
        return [name for key, name in self.log if key == id(self)]

def record(signal):
    calls = []
    signal.connect(lambda *args: calls.append(args[0] if len(args) == 1 else args))
    return calls

@pytest.fixture
def queue(app):
    return PermissionQueue()

def test_every_supported_type_has_a_sentence_and_unsupported_has_none():
    for kind in PermissionType:
        if kind == PermissionType.Unsupported:
            assert phrase_for(kind) is None
        else:
            assert phrase_for(kind), kind

def test_the_sentences_name_what_the_site_wants_to_use():
    assert phrase_for(PermissionType.MediaVideoCapture) == "usar sua câmera"
    assert phrase_for(PermissionType.MediaAudioCapture) == "usar seu microfone"
    assert phrase_for(PermissionType.MediaAudioVideoCapture) == "usar sua câmera e seu microfone"
    assert phrase_for(PermissionType.Geolocation) == "saber sua localização"
    assert phrase_for(PermissionType.Notifications) == "mostrar notificações"

def test_the_sentences_are_all_different():
    phrases = [phrase_for(kind) for kind in PermissionType if kind != PermissionType.Unsupported]
    assert len(set(phrases)) == len(phrases)

def test_origin_label_shows_the_host_only():
    assert origin_label(QUrl("https://mail.example.com:8443/inbox")) == "mail.example.com"
    assert origin_label(QUrl("http://localhost:5000")) == "localhost"
    assert origin_label(QUrl("https://127.0.0.1")) == "127.0.0.1"

def test_origin_label_shows_the_ascii_form_of_lookalike_hosts():
    label = origin_label(QUrl("https://аpple.com"))
    assert label.isascii()
    assert label.startswith("xn--")
    assert label.endswith(".com")

def test_origin_label_for_local_files():
    assert origin_label(QUrl("file:///home/user/page.html")) == tr("permission.local_origin")
    assert origin_label(QUrl()) == tr("permission.local_origin")

def test_a_valid_request_is_queued_and_announced(queue):
    spy = record(queue.changed)
    request = FakePermission()
    assert queue.add(3, request)
    assert queue.current(3) is request
    assert queue.count(3) == 1
    assert spy == [3]
    assert request.log == []

def test_an_invalid_request_is_ignored(queue):
    spy = record(queue.changed)
    request = FakePermission(valid=False)
    assert not queue.add(1, request)
    assert queue.current(1) is None
    assert queue.count(1) == 0
    assert len(spy) == 0
    assert request.log == []

def test_an_unsupported_request_is_denied_at_once_and_never_shown(queue):
    spy = record(queue.changed)
    request = FakePermission(kind=PermissionType.Unsupported)
    assert not queue.add(1, request)
    assert request.actions() == ["deny"]
    assert queue.current(1) is None
    assert len(spy) == 0

def test_requests_are_answered_in_arrival_order(queue):
    first = FakePermission(PermissionType.Geolocation)
    second = FakePermission(PermissionType.MediaAudioCapture)
    queue.add(1, first)
    queue.add(1, second)
    assert queue.current(1) is first
    assert queue.count(1) == 2
    queue.answer(1, ALLOW)
    assert queue.current(1) is second
    assert queue.count(1) == 1

def test_nodes_do_not_share_requests(queue):
    a, b = FakePermission(), FakePermission()
    queue.add(1, a)
    queue.add(2, b)
    queue.answer(1, BLOCK)
    assert a.actions() == ["deny"]
    assert b.actions() == []
    assert queue.current(2) is b
    assert queue.current(1) is None

def test_allow_only_grants(queue):
    request = FakePermission()
    queue.add(1, request)
    assert queue.answer(1, ALLOW)
    assert request.actions() == ["grant"]

def test_block_only_denies(queue):
    request = FakePermission()
    queue.add(1, request)
    assert queue.answer(1, BLOCK)
    assert request.actions() == ["deny"]

def test_dismissing_denies_and_then_forgets_the_decision(queue):
    request = FakePermission()
    queue.add(1, request)
    assert queue.answer(1, DISMISS)
    assert request.actions() == ["deny", "reset"]

def test_answering_announces_the_change(queue):
    queue.add(4, FakePermission())
    spy = record(queue.changed)
    queue.answer(4, ALLOW)
    assert spy == [4]

def test_answering_an_empty_node_does_nothing(queue):
    spy = record(queue.changed)
    assert not queue.answer(9, ALLOW)
    assert len(spy) == 0

def test_an_unknown_decision_is_rejected_and_keeps_the_request(queue):
    request = FakePermission()
    queue.add(1, request)
    with pytest.raises(ValueError):
        queue.answer(1, "maybe")
    assert request.log == []
    assert queue.current(1) is request

def test_the_answer_covers_repeated_requests_for_the_same_thing(queue):
    log = []
    first = FakePermission(log=log)
    again = FakePermission(log=log)
    other_kind = FakePermission(PermissionType.Geolocation, log=log)
    other_site = FakePermission(origin="https://other.example", log=log)
    for request in (first, other_kind, again, other_site):
        queue.add(1, request)
    queue.answer(1, ALLOW)
    assert first.actions() == ["grant"]
    assert again.actions() == ["grant"]
    assert other_kind.actions() == []
    assert other_site.actions() == []
    assert queue.count(1) == 2
    assert queue.current(1) is other_kind

def test_repeated_requests_are_all_dismissed_together(queue):
    first, again = FakePermission(), FakePermission()
    queue.add(1, first)
    queue.add(1, again)
    queue.answer(1, DISMISS)
    assert first.actions() == ["deny", "reset"]
    assert again.actions() == ["deny", "reset"]
    assert queue.count(1) == 0

def test_a_request_that_became_invalid_is_not_touched(queue):
    request = FakePermission()
    queue.add(1, request)
    request.valid = False
    assert queue.answer(1, ALLOW)
    assert request.log == []
    assert queue.count(1) == 0

def test_drop_forgets_the_requests_without_answering(queue):
    request = FakePermission()
    queue.add(1, request)
    spy = record(queue.changed)
    queue.drop(1)
    assert request.log == []
    assert queue.current(1) is None
    assert spy == [1]

def test_drop_of_an_empty_node_is_silent(queue):
    spy = record(queue.changed)
    queue.drop(7)
    assert len(spy) == 0

@pytest.fixture
def popover(app):
    widget = PermissionPopover()
    yield widget
    widget.deleteLater()

def test_the_popover_starts_hidden(popover):
    assert not popover.isVisible()
    assert popover.block_button.text() == "Bloquear"
    assert popover.allow_button.text() == "Permitir"

def test_the_popover_names_the_site_and_the_request(popover):
    popover.show_request("example.com", "usar sua câmera")
    assert popover.message.text() == "<b>example.com</b> quer usar sua câmera"

def test_the_popover_escapes_markup_in_the_site_name(popover):
    popover.show_request("<i>x</i>&y", "usar sua câmera")
    assert "<i>" not in popover.message.text()
    assert "&lt;i&gt;x&lt;/i&gt;&amp;y" in popover.message.text()

def test_the_popover_shows_how_many_requests_are_waiting(popover):
    popover.show()
    popover.show_request("a.com", "usar sua câmera", more=0)
    assert not popover.more.isVisible()
    popover.show_request("a.com", "usar sua câmera", more=1)
    assert popover.more.isVisible()
    assert popover.more.text() == "Mais 1 pedido"
    popover.show_request("a.com", "usar sua câmera", more=3)
    assert popover.more.text() == "Mais 3 pedidos"
    popover.show_request("a.com", "usar sua câmera", more=0)
    assert not popover.more.isVisible()

def test_the_buttons_report_the_choice(popover):
    popover.show()
    spy = record(popover.decided)
    QTest.mouseClick(popover.allow_button, Qt.MouseButton.LeftButton)
    QTest.mouseClick(popover.block_button, Qt.MouseButton.LeftButton)
    QTest.mouseClick(popover.close_button, Qt.MouseButton.LeftButton)
    assert spy == [ALLOW, BLOCK, DISMISS]

def test_escape_closes_without_choosing(popover):
    popover.show()
    spy = record(popover.decided)
    QTest.keyClick(popover, Qt.Key.Key_Escape)
    assert spy == [DISMISS]

def test_other_keys_do_not_decide(popover):
    popover.show()
    spy = record(popover.decided)
    event = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier, "a")
    popover.keyPressEvent(event)
    assert len(spy) == 0

def test_the_popover_width_follows_the_space_available(popover):
    popover.show_request("example.com", "usar sua câmera")
    popover.fit_to(10_000)
    assert popover.width() == MAX_WIDTH
    popover.fit_to(300)
    assert popover.width() == 300
    popover.fit_to(10)
    assert popover.width() == MIN_WIDTH

def test_a_long_message_makes_the_popover_taller_not_wider(popover):
    popover.show_request("example.com", "usar sua câmera")
    popover.fit_to(MAX_WIDTH)
    short = popover.height()
    popover.show_request("um-nome-de-site-bem-comprido-para-testar.example.com", "compartilhar sua tela e o áudio do computador")
    popover.fit_to(MAX_WIDTH)
    assert popover.width() == MAX_WIDTH
    assert popover.height() > short

def test_the_buttons_fit_inside_the_popover(popover):
    popover.show_request("um-nome-de-site-bem-comprido-para-testar.example.com", "compartilhar sua tela e o áudio do computador")
    popover.fit_to(MAX_WIDTH)
    popover.show()
    QTest.qWait(50)
    for button in (popover.allow_button, popover.block_button, popover.close_button):
        assert popover.rect().contains(button.mapTo(popover, button.rect().bottomRight()))
        assert popover.rect().contains(button.mapTo(popover, button.rect().topLeft()))

def test_a_long_message_is_never_clipped(popover):
    popover.show_request("um-nome-de-site-bem-comprido-para-testar.example.com", "compartilhar sua tela e o áudio do computador")
    popover.fit_to(MIN_WIDTH + 40)
    popover.show()
    QTest.qWait(50)
    assert popover.message.height() >= popover.message.heightForWidth(popover.message.width())
    assert popover.message.geometry().bottom() < popover.allow_button.geometry().top()
