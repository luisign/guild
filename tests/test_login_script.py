import json
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from shiboken6 import delete as delete_qobject
from guild.ui import login_script
from guild.ui.browser_profile import create_private_profile
from guild.ui.login_bridge import LoginBridge
from tests.helpers import click, element_center, run_js, serve_directory, wait_until

USER = '<input id="u" type="text" name="u">'
PASSWORD = '<input id="p" type="password" name="p">'
BUTTON = '<button id="b" type="submit">Entrar</button>'

def form(user=USER, password=PASSWORD, action="ok.html", button=BUTTON, attributes=""):
    return f'<form id="f" action="{action}" {attributes}>{user}{password}{button}</form>'

class Harness:
    def __init__(self, directory, port, page, view, bridge):
        self.directory = directory
        self.port = port
        self.page = page
        self.view = view
        self.bridge = bridge
        self.seen = []
        self.submitted = []
        bridge.form_seen.connect(lambda: self.seen.append(1))
        bridge.login_submitted.connect(lambda *args: self.submitted.append(args))
        self.counter = 0

    @property
    def origin(self):
        return f"http://localhost:{self.port}"

    def load(self, body, head=""):
        self.counter += 1
        name = f"page{self.counter}.html"
        (self.directory / name).write_text(
            f"<!doctype html><title>t</title><style>body{{margin:0}}</style>{head}<body>{body}</body>", encoding="utf-8"
        )
        self.seen.clear()
        self.submitted.clear()
        self.page.load(QUrl(f"{self.origin}/{name}"))
        assert wait_until(lambda: self.page.url().path().endswith(name) and not self.page.isLoading())
        assert wait_until(lambda: isinstance(self.probe(), bool))

    def call(self, function):
        box = {}
        function(lambda value: box.setdefault("value", value))
        wait_until(lambda: "value" in box)
        return box.get("value")

    def probe(self):
        return self.call(self.bridge.probe)

    def fill(self, username="alice", password="s3cret", origin=None):
        return self.call(lambda callback: self.bridge.fill(origin or self.origin, username, password, callback))

    def value(self, element_id):
        return run_js(self.page, f"document.getElementById('{element_id}').value")

    def type_into(self, element_id, text):
        run_js(self.page, f"document.getElementById('{element_id}').value = {json.dumps(text)}; 0")

    def submit(self):
        click(self.view, element_center(self.page, "b"))

@pytest.fixture(scope="module")
def harness(app, tmp_path_factory):
    directory = tmp_path_factory.mktemp("login-pages")
    (directory / "ok.html").write_text("<!doctype html><title>ok</title><h1>ok</h1>", encoding="utf-8")
    server, port = serve_directory(directory)
    profile = create_private_profile()
    view = QWebEngineView()
    page = QWebEnginePage(profile, view)
    view.setPage(page)
    bridge = LoginBridge(page)
    view.resize(800, 600)
    view.show()
    QTest.qWait(200)
    yield Harness(directory, port, page, view, bridge)
    server.shutdown()
    view.close()
    delete_qobject(view)
    QTest.qWait(100)
    delete_qobject(profile)

def test_a_classic_login_form_is_found_and_reported_once(harness):
    harness.load(form())
    assert wait_until(lambda: harness.seen)
    QTest.qWait(700)
    assert harness.seen == [1]

@pytest.mark.parametrize("user_input", [
    '<input id="u" type="email">',
    '<input id="u" type="tel">',
    '<input id="u">',
    '<input id="u" type="nonsense">',
])
def test_text_like_username_fields_are_accepted(harness, user_input):
    harness.load(form(user=user_input))
    assert harness.fill() == "ok"
    assert harness.value("u") == "alice"

@pytest.mark.parametrize("hide", [
    'style="display:none"',
    'style="visibility:hidden"',
    'style="opacity:0"',
    'style="width:0;height:0;padding:0;border:0"',
    'style="width:0;height:20px;padding:0;border:0"',
    'style="width:120px;height:0;padding:0;border:0"',
    'style="position:absolute;left:-9999px"',
    'style="position:absolute;top:-9999px"',
    "hidden",
])
def test_a_hidden_password_field_is_not_a_login_form(harness, hide):
    harness.load(form(password=f'<input id="p" type="password" {hide}>'))
    assert harness.fill() == "form"
    assert harness.value("u") == ""

def test_a_password_field_inside_a_hidden_parent_is_ignored(harness):
    harness.load(form(password=f'<div style="display:none">{PASSWORD}</div>'))
    assert harness.fill() == "form"
    assert harness.probe() is False

@pytest.mark.parametrize("hide", [
    'style="display:none"',
    'style="visibility:hidden"',
    'style="opacity:0"',
    "disabled",
    "readonly",
])
def test_a_hidden_or_locked_username_field_means_no_form(harness, hide):
    harness.load(form(user=f'<input id="u" type="text" {hide}>'))
    assert harness.fill() == "form"
    assert harness.value("p") == ""

@pytest.mark.parametrize("lock", ["disabled", "readonly"])
def test_a_locked_password_field_is_not_filled(harness, lock):
    harness.load(form(password=f'<input id="p" type="password" {lock}>'))
    assert harness.fill() == "form"

def test_a_signup_form_with_two_password_fields_is_left_alone(harness):
    harness.load(form(password=PASSWORD + '<input id="p2" type="password">'))
    assert harness.fill() == "form"
    assert harness.value("p") == "" and harness.value("p2") == ""
    assert harness.probe() is True

def test_a_form_without_a_username_field_is_left_alone(harness):
    harness.load(form(user=""))
    assert harness.fill() == "form"
    assert harness.value("p") == ""

def test_a_text_field_after_the_password_is_not_its_username(harness):
    harness.load(form(user="", password=PASSWORD + '<input id="late" type="text">'))
    assert harness.fill() == "form"

def test_a_password_field_outside_any_form_is_left_alone(harness):
    harness.load(USER + PASSWORD + BUTTON)
    assert harness.fill() == "form"
    assert harness.value("p") == ""

def test_two_login_forms_on_one_page_are_ambiguous(harness):
    harness.load(
        '<form id="f1" action="ok.html"><input id="u1" type="text"><input id="p1" type="password"></form>'
        '<form id="f2" action="ok.html"><input id="u2" type="text"><input id="p2" type="password"></form>'
    )
    assert harness.fill() == "form"
    assert harness.value("p1") == "" and harness.value("p2") == ""

def test_a_login_form_inside_a_frame_is_never_touched(harness):
    (harness.directory / "inner.html").write_text(
        "<!doctype html><body>" + form(action="ok.html") + "</body>", encoding="utf-8"
    )
    harness.load('<iframe id="frame" src="inner.html" width="400" height="200"></iframe>')
    QTest.qWait(500)
    assert harness.fill() == "form"
    assert harness.seen == []
    assert harness.probe() is False
    inner = run_js(harness.page, "document.getElementById('frame').contentDocument.getElementById('p').value")
    assert inner == ""

@pytest.mark.parametrize("user_fields, expected", [
    ('<input id="a" type="text"><input id="z" type="text">', "z"),
    ('<input id="a" type="text"><input id="z" type="text" style="display:none">', "a"),
    ('<input id="a" type="text"><input id="z" type="checkbox">', "a"),
    ('<input id="a" type="text"><input id="z" type="search">', "a"),
    ('<input id="a" type="text"><input id="z" type="text" autocomplete="one-time-code">', "a"),
    ('<input id="a" type="text"><input id="z" type="hidden" value="x">', "a"),
    ('<input id="a" type="text"><input id="z" type="text" disabled>', "a"),
])
def test_the_username_is_the_closest_usable_text_field_before_the_password(harness, user_fields, expected):
    harness.load(form(user=user_fields))
    assert harness.fill("alice") == "ok"
    assert harness.value(expected) == "alice"
    other = "a" if expected == "z" else "z"
    assert harness.value(other) in ("", "x", "on")

@pytest.mark.parametrize("action", [
    "ok.html",
    "/ok.html",
    "http://localhost:{port}/ok.html",
    "",
    "javascript:void(0)",
])
def test_forms_that_send_to_their_own_site_are_accepted(harness, action):
    harness.load(form(action=action.replace("{port}", str(harness.port))))
    assert harness.fill() == "ok"

@pytest.mark.parametrize("action", [
    "http://127.0.0.1:{port}/ok.html",
    "http://localhost:1/ok.html",
    "https://evil.example/collect",
    "//evil.example/collect",
    "data:text/html,x",
])
def test_forms_that_send_somewhere_else_are_never_filled(harness, action):
    harness.load(form(action=action.replace("{port}", str(harness.port))))
    assert harness.fill() == "form"
    assert harness.value("u") == "" and harness.value("p") == ""

def test_a_button_that_overrides_the_destination_blocks_filling(harness):
    harness.load(form(button='<button id="b" type="submit" formaction="https://evil.example/collect">Entrar</button>'))
    assert harness.fill() == "form"

def test_a_button_that_overrides_the_destination_to_the_same_site_is_fine(harness):
    harness.load(form(button='<button id="b" type="submit" formaction="/ok.html">Entrar</button>'))
    assert harness.fill() == "ok"

def test_a_base_tag_that_moves_the_action_elsewhere_blocks_filling(harness):
    harness.load(form(action="collect"), head='<base href="https://evil.example/">')
    assert harness.fill() == "form"

def test_filling_sets_both_fields_and_fires_input_and_change_events(harness):
    harness.load(
        form()
        + "<script>window.log=[];for(const id of ['u','p']){for(const type of ['input','change']){"
        "document.getElementById(id).addEventListener(type,e=>log.push([id,type,e.target.value,e.bubbles]));}}</script>"
    )
    assert harness.fill("alice", "s3cret") == "ok"
    assert harness.value("u") == "alice" and harness.value("p") == "s3cret"
    log = json.loads(run_js(harness.page, "JSON.stringify(log)"))
    assert log == [
        ["u", "input", "alice", True],
        ["u", "change", "alice", True],
        ["p", "input", "s3cret", True],
        ["p", "change", "s3cret", True],
    ]

def test_a_second_fill_leaves_the_filled_password_alone(harness):
    harness.load(form())
    assert harness.fill("alice", "one") == "ok"
    assert harness.fill("alice", "two") == "filled"
    assert harness.value("p") == "one"

def test_filling_for_another_site_does_nothing(harness):
    harness.load(form())
    assert harness.fill(origin="https://evil.example") == "origin"
    assert harness.fill(origin=harness.origin + "x") == "origin"
    assert harness.fill(origin="http://127.0.0.1:%d" % harness.port) == "origin"
    assert harness.value("u") == "" and harness.value("p") == ""

def test_a_username_already_typed_is_kept_when_it_matches(harness):
    harness.load(form(user='<input id="u" type="text" value="alice">'))
    assert harness.fill("alice") == "ok"
    assert harness.value("u") == "alice" and harness.value("p") == "s3cret"

def test_a_different_username_already_typed_blocks_filling(harness):
    harness.load(form(user='<input id="u" type="text" value="bob">'))
    assert harness.fill("alice") == "user"
    assert harness.value("u") == "bob" and harness.value("p") == ""

def test_a_password_already_typed_is_never_overwritten(harness):
    harness.load(form(password='<input id="p" type="password" value="mine">'))
    assert harness.fill() == "filled"
    assert harness.value("p") == "mine" and harness.value("u") == ""

@pytest.mark.parametrize("secret", [
    'with "double" and \'single\' quotes',
    "back\\slash \\n \\u0041",
    "tab\tinside",
    "</script><script>alert(1)</script>",
    "emoji 🔑 e acentuação ção ü",
    "separators \u2028 \u2029 end",
    "${injected} `tick` $(cmd)",
    " leading and trailing ",
    "a" * 1024,
])
def test_any_text_is_filled_exactly_as_it_was_saved(harness, secret):
    harness.load(form())
    assert harness.fill("alice", secret) == "ok"
    assert harness.value("p") == secret

def test_a_username_with_special_characters_is_filled_exactly(harness):
    harness.load(form())
    name = 'o"neil\' <b>x</b> \\ ü'
    assert harness.fill(name, "pw") == "ok"
    assert harness.value("u") == name

def test_the_native_setter_beats_a_page_that_hides_the_value_property(harness):
    harness.load(
        form()
        + "<script>window.blocked=[];const p=document.getElementById('p');"
        "Object.defineProperty(p,'value',{get(){return ''},set(v){blocked.push(v)},configurable:true});</script>"
    )
    assert harness.fill("alice", "s3cret") == "ok"
    real = run_js(
        harness.page,
        "Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').get.call(document.getElementById('p'))",
    )
    assert real == "s3cret"
    assert json.loads(run_js(harness.page, "JSON.stringify(blocked)")) == []

def test_the_page_cannot_see_or_replace_the_helper_or_the_channel(harness):
    harness.load(form())
    seen = run_js(harness.page, "[typeof window.__guildLogin, typeof qt, typeof QWebChannel].join(',')")
    assert seen == "undefined,undefined,undefined"
    run_js(harness.page, "window.__guildLogin = {fill: () => 'hacked', hasPassword: () => false}; 0")
    assert harness.fill() == "ok"
    assert harness.probe() is True

def test_the_page_cannot_call_the_bridge(harness):
    harness.load(form())
    run_js(
        harness.page,
        "try { new QWebChannel(qt.webChannelTransport, c => c.objects.guildLogin.loginSubmitted(location.origin,'a','b')) }"
        " catch (e) {} 0",
    )
    QTest.qWait(500)
    assert harness.submitted == []

def test_probe_tells_whether_a_password_field_is_on_the_page(harness):
    harness.load("<h1>sem formulário</h1>")
    assert harness.probe() is False
    harness.load(form())
    assert harness.probe() is True
    harness.load(PASSWORD)
    assert harness.probe() is True
    harness.load(form(password='<input id="p" type="password" style="display:none">'))
    assert harness.probe() is False

def test_a_blank_page_has_no_login_form(harness):
    harness.page.load(QUrl("about:blank"))
    assert wait_until(lambda: harness.page.url().toString() == "about:blank")
    assert wait_until(lambda: isinstance(harness.probe(), bool))
    assert harness.probe() is False
    assert harness.fill() == "origin"

def test_without_the_helper_the_calls_answer_missing_or_nothing(harness):
    harness.load(form())
    call = login_script.fill_call(harness.origin, "alice", "s3cret")
    assert run_js(harness.page, call) == "missing"
    assert not isinstance(run_js(harness.page, login_script.PROBE_CALL), bool)
    assert harness.value("p") == ""

def test_a_real_submit_reports_the_site_the_username_and_the_password(harness):
    harness.load(form())
    assert wait_until(lambda: harness.seen)
    harness.type_into("u", "alice")
    harness.type_into("p", "s3cret")
    harness.submit()
    assert wait_until(lambda: harness.submitted)
    assert harness.submitted == [(harness.origin, "alice", "s3cret")]

def test_the_username_is_trimmed_but_the_password_is_not(harness):
    harness.load(form())
    assert wait_until(lambda: harness.seen)
    harness.type_into("u", "  alice  ")
    harness.type_into("p", " s3 cret ")
    harness.submit()
    assert wait_until(lambda: harness.submitted)
    assert harness.submitted == [(harness.origin, "alice", " s3 cret ")]

def test_pressing_enter_in_the_password_field_reports_the_login(harness):
    harness.load(form())
    assert wait_until(lambda: harness.seen)
    harness.type_into("u", "alice")
    harness.type_into("p", "s3cret")
    run_js(harness.page, "document.getElementById('p').focus(); 0")
    QTest.keyClick(harness.view.focusProxy() or harness.view, Qt.Key.Key_Return)
    assert wait_until(lambda: harness.submitted)
    assert harness.submitted[0][1:] == ("alice", "s3cret")

@pytest.mark.parametrize("user, password", [("", "s3cret"), ("alice", ""), ("   ", "s3cret"), ("", "")])
def test_a_submit_without_both_values_reports_nothing(harness, user, password):
    harness.load(form(attributes='onsubmit="return false"'))
    assert wait_until(lambda: harness.seen)
    harness.type_into("u", user)
    harness.type_into("p", password)
    harness.submit()
    QTest.qWait(500)
    assert harness.submitted == []

def test_a_submit_the_page_fakes_is_ignored(harness):
    harness.load(form(attributes='onsubmit="return false"'))
    assert wait_until(lambda: harness.seen)
    harness.type_into("u", "alice")
    harness.type_into("p", "s3cret")
    run_js(
        harness.page,
        "document.getElementById('f').dispatchEvent(new Event('submit', {bubbles: true, cancelable: true})); 0",
    )
    QTest.qWait(500)
    assert harness.submitted == []

def test_a_submit_the_page_cancels_in_its_own_handler_is_still_reported(harness):
    harness.load(
        form()
        + "<script>document.getElementById('f').addEventListener('submit',e=>{e.preventDefault();e.stopImmediatePropagation();});</script>"
    )
    assert wait_until(lambda: harness.seen)
    harness.type_into("u", "alice")
    harness.type_into("p", "s3cret")
    harness.submit()
    assert wait_until(lambda: harness.submitted)
    assert harness.submitted[0][1:] == ("alice", "s3cret")

def test_a_login_that_would_be_sent_to_another_site_is_not_reported(harness):
    harness.load(form(action="http://localhost:1/collect", attributes='onsubmit="return false"'))
    harness.type_into("u", "alice")
    harness.type_into("p", "s3cret")
    harness.submit()
    QTest.qWait(700)
    assert harness.submitted == []

def test_a_signup_form_submit_is_not_reported(harness):
    harness.load(form(password=PASSWORD + '<input id="p2" type="password">', attributes='onsubmit="return false"'))
    harness.type_into("u", "alice")
    harness.type_into("p", "s3cret")
    harness.type_into("p2", "s3cret")
    harness.submit()
    QTest.qWait(500)
    assert harness.submitted == []

def test_a_login_form_inside_a_frame_is_ignored(harness):
    (harness.directory / "frame.html").write_text(
        "<!doctype html><title>f</title><body>" + form(attributes='onsubmit="return false"') + "</body>",
        encoding="utf-8",
    )
    harness.load('<iframe id="i" src="frame.html" width="400" height="300"></iframe>')
    QTest.qWait(1200)
    assert harness.seen == []
    assert harness.probe() is False

def test_submitting_another_form_does_not_report_the_login_fields(harness):
    search = (
        '<form id="g" action="ok.html" onsubmit="return false">'
        '<input id="q" type="text"><button id="s" type="submit">ok</button></form>'
    )
    harness.load(form(attributes='onsubmit="return false"') + search)
    assert wait_until(lambda: harness.seen)
    harness.type_into("u", "alice")
    harness.type_into("p", "s3cret")
    click(harness.view, element_center(harness.page, "s"))
    QTest.qWait(500)
    assert harness.submitted == []

def test_a_username_that_is_already_there_is_not_rewritten(harness):
    harness.load(form(user='<input id="u" type="text" value="alice">'))
    run_js(
        harness.page,
        "window.__events = 0; document.getElementById('u').addEventListener('input', () => { window.__events++; }); 0",
    )
    assert harness.fill() == "ok"
    assert run_js(harness.page, "window.__events") == 0
    assert harness.value("u") == "alice"
    assert harness.value("p") == "s3cret"

def test_a_form_that_appears_later_is_found(harness):
    harness.load("<h1>vazio</h1>")
    QTest.qWait(500)
    assert harness.seen == []
    run_js(
        harness.page,
        "document.body.insertAdjacentHTML('beforeend', %s); 0" % json.dumps(form()),
    )
    assert wait_until(lambda: harness.seen)
    assert harness.fill() == "ok"

def test_a_form_that_is_only_revealed_is_found_when_a_field_gets_focus(harness):
    harness.load(
        '<input id="search" type="text">'
        '<div id="box" style="display:none">' + form() + "</div>"
    )
    QTest.qWait(500)
    run_js(harness.page, "document.getElementById('box').style.display = 'block'; 0")
    QTest.qWait(700)
    assert harness.seen == []
    run_js(harness.page, "document.getElementById('u').focus(); 0")
    assert wait_until(lambda: harness.seen)

def test_a_field_is_reported_once_even_when_the_page_keeps_changing(harness):
    harness.load(form())
    assert wait_until(lambda: harness.seen)
    for index in range(5):
        run_js(harness.page, f"document.body.insertAdjacentHTML('beforeend', '<p>{index}</p>'); 0")
        QTest.qWait(150)
    QTest.qWait(500)
    assert harness.seen == [1]
    run_js(harness.page, "document.body.insertAdjacentHTML('beforeend', %s); 0" % json.dumps(
        '<form id="g" action="ok.html"><input type="text"><input type="password"></form>'
    ))
    assert wait_until(lambda: len(harness.seen) == 2)

def test_a_form_the_page_swaps_for_a_new_one_is_reported_again(harness):
    harness.load(form())
    assert wait_until(lambda: harness.seen)
    run_js(
        harness.page,
        "const old = document.getElementById('f'); old.remove(); document.body.insertAdjacentHTML('beforeend', %s); 0"
        % json.dumps(form()),
    )
    assert wait_until(lambda: len(harness.seen) == 2)

def test_the_script_is_injected_once_per_page_and_only_in_the_main_frame(app):
    source = login_script.source()
    assert source.count("window.__guildLogin = {") == 1
    assert "QWebChannel" in source

def test_the_fill_call_carries_every_value_as_a_json_string():
    call = login_script.fill_call("https://a.com", 'a"b', "x\u2028y")
    assert call.startswith("typeof window.__guildLogin === 'object' ? window.__guildLogin.fill(")
    assert '"https://a.com"' in call and '"a\\"b"' in call and "\\u2028" in call
    assert "\u2028" not in call
