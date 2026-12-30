import re
from datetime import datetime, timedelta
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QLocale
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication
from guild import i18n
from guild.core.downloads import format_size
from guild.core.settings import KEY_LANGUAGE, Settings
from guild.i18n import CATALOGS, DEFAULT_LANGUAGE, EN, ES, LANGUAGE_NAMES, LANGUAGES, PT_BR, tr
from guild.ui import language
from guild.utils.time_format import format_visit_time

PLACEHOLDER = re.compile(r"\{(\w+)\}")
IDENTICAL_TO_PORTUGUESE = {
    EN: {
        "menu.zoom",
        "toolbar.menu",
        "settings.downloads.heading",
        "clear.item.cookies",
        "clear.item.cache",
        "clear.kind.cookies",
        "clear.kind.cache",
        "time.other",
    },
    ES: {
        "menu.zoom",
        "menu.print",
        "window.minimize",
        "window.maximize",
        "window.restore",
        "menu.bookmarks",
        "map.open",
        "collections.cancel",
        "collections.page_one",
        "collections.page_other",
        "bookmarks.heading",
        "settings.theme.system",
        "settings.theme.light",
        "settings.language.heading",
        "clear.cancel",
        "clear.item.cookies",
        "clear.kind.cookies",
        "clear.period.day",
        "clear.period.heading",
        "clear.period.hour",
        "clear.period.month",
        "print.cancel",
        "print.confirm_printer",
        "print.default_name",
        "print.destination.heading",
        "print.pages.heading",
        "print.paper.heading",
        "print.paper.letter",
        "print.scale.heading",
        "print.title",
        "download.starting",
        "download.progress",
        "permission.local_origin",
        "permission.block",
        "permission.allow",
        "web.copy",
        "error.code",
        "time.other",
        "time.date_format",
        "format.decimal",
    },
}

def placeholders(text: str) -> set[str]:
    return set(PLACEHOLDER.findall(text))

def test_there_are_exactly_three_languages_and_portuguese_is_the_default():
    assert LANGUAGES == (PT_BR, EN, ES) == ("pt-BR", "en", "es")
    assert DEFAULT_LANGUAGE == PT_BR
    assert set(CATALOGS) == set(LANGUAGES)
    assert LANGUAGE_NAMES == {"pt-BR": "Português (Brasil)", "en": "English", "es": "Español"}
    assert list(LANGUAGE_NAMES) == list(LANGUAGES)

@pytest.mark.parametrize("code", [EN, ES])
def test_every_catalog_has_exactly_the_keys_of_the_portuguese_one(code):
    reference = set(CATALOGS[PT_BR])
    assert set(CATALOGS[code]) == reference

@pytest.mark.parametrize("code", [EN, ES])
def test_every_text_keeps_the_same_placeholders_as_the_portuguese_one(code):
    for key, text in CATALOGS[PT_BR].items():
        assert placeholders(CATALOGS[code][key]) == placeholders(text), key

@pytest.mark.parametrize("code", LANGUAGES)
def test_no_text_is_empty_or_padded(code):
    for key, text in CATALOGS[code].items():
        assert isinstance(text, str), key
        assert text.strip() == text and text, key

@pytest.mark.parametrize("code", [EN, ES])
def test_only_the_expected_texts_are_identical_to_portuguese(code):
    same = {key for key, text in CATALOGS[code].items() if text == CATALOGS[PT_BR][key]}
    assert same == IDENTICAL_TO_PORTUGUESE[code]

@pytest.mark.parametrize("code", LANGUAGES)
def test_the_catalog_has_no_html_outside_the_popover_messages(code):
    bold = ("login.save", "login.update", "login.failed")
    for key, text in CATALOGS[code].items():
        if key == "permission.message":
            assert text.startswith("<b>{origin}</b> ")
        elif key in bold:
            assert "<b>{username}</b>" in text and "<b>{site}</b>" in text, key
            plain = text.replace("<b>{username}</b>", "").replace("<b>{site}</b>", "")
            assert "<" not in plain and ">" not in plain, key
        else:
            assert "<" not in text and ">" not in text, key

@pytest.mark.parametrize("code", LANGUAGES)
def test_the_date_format_is_a_valid_strftime_pattern(code):
    pattern = CATALOGS[code]["time.date_format"]
    assert datetime(2026, 12, 21).strftime(pattern) in {"21/12/2026", "12/21/2026"}

def test_the_default_language_is_portuguese_before_anything_is_set():
    assert i18n.current() == PT_BR
    assert tr("menu.settings") == "Configurações"

@pytest.mark.parametrize(
    ("code", "expected"),
    [(PT_BR, "Configurações"), (EN, "Settings"), (ES, "Configuración")],
)
def test_set_language_changes_what_tr_returns(code, expected):
    i18n.set_language(code)
    assert i18n.current() == code
    assert tr("menu.settings") == expected

def test_an_unknown_language_is_rejected_and_nothing_changes():
    i18n.set_language(EN)
    for bad in ("fr", "", "pt", "EN", "pt_BR", None):
        with pytest.raises(ValueError):
            i18n.set_language(bad)
    assert i18n.current() == EN

def test_tr_fills_placeholders_and_leaves_plain_texts_alone():
    assert tr("download.more", count=3) == "e mais 3"
    i18n.set_language(EN)
    assert tr("download.more", count=3) == "and 3 more"
    i18n.set_language(ES)
    assert tr("download.more", count=3) == "y 3 más"
    assert tr("time.date_format") == "%d/%m/%Y"

def test_tr_does_not_reinterpret_braces_inside_the_values():
    assert tr("download.failed", reason="{x} {0}") == "Falhou: {x} {0}"

def test_an_unknown_key_comes_back_as_the_key_itself():
    for code in LANGUAGES:
        i18n.set_language(code)
        assert tr("nao.existe") == "nao.existe"

def test_a_key_missing_from_the_current_catalog_falls_back_to_portuguese(monkeypatch):
    monkeypatch.setitem(CATALOGS, EN, {key: value for key, value in CATALOGS[EN].items() if key != "menu.settings"})
    i18n.set_language(EN)
    assert tr("menu.settings") == "Configurações"
    assert tr("menu.history") == "History"

@pytest.mark.parametrize(
    ("code", "header", "locale"),
    [
        (PT_BR, "pt-BR,pt;q=0.9,en;q=0.8", "pt_BR"),
        (EN, "en-US,en;q=0.9", "en_US"),
        (ES, "es-ES,es;q=0.9,en;q=0.8", "es_ES"),
    ],
)
def test_each_language_has_its_http_header_and_qt_locale(code, header, locale):
    i18n.set_language(code)
    assert i18n.accept_language() == header
    assert i18n.QT_LOCALES[code] == locale

@pytest.mark.parametrize(
    ("code", "today", "yesterday", "other"),
    [
        (PT_BR, "Hoje, 09:05", "Ontem, 09:05", "03/11/2026, 09:05"),
        (EN, "Today, 09:05", "Yesterday, 09:05", "11/03/2026, 09:05"),
        (ES, "Hoy, 09:05", "Ayer, 09:05", "03/11/2026, 09:05"),
    ],
)
def test_visit_times_follow_the_language(code, today, yesterday, other):
    i18n.set_language(code)
    now = datetime(2026, 12, 21, 18, 0)
    moment = datetime(2026, 12, 21, 9, 5)
    assert format_visit_time(int(moment.timestamp()), now) == today
    assert format_visit_time(int((moment - timedelta(days=1)).timestamp()), now) == yesterday
    assert format_visit_time(int(datetime(2026, 11, 3, 9, 5).timestamp()), now) == other

@pytest.mark.parametrize(
    ("code", "small", "medium", "large"),
    [(PT_BR, "512 B", "1,5 kB", "12,3 MB"), (EN, "512 B", "1.5 kB", "12.3 MB"), (ES, "512 B", "1,5 kB", "12,3 MB")],
)
def test_sizes_use_the_decimal_mark_of_the_language(code, small, medium, large):
    i18n.set_language(code)
    assert format_size(512) == small
    assert format_size(1500) == medium
    assert format_size(12_345_678) == large

def test_the_language_starts_as_portuguese_in_a_new_settings_object():
    settings = Settings()
    assert settings.language == PT_BR

@pytest.mark.parametrize("code", LANGUAGES)
def test_the_language_is_saved_and_read_back(tmp_path, code):
    path = tmp_path / "guild.conf"
    first = Settings(path)
    first.set_language(code)
    assert Settings(path).language == code

def test_the_language_is_stored_under_its_own_key(tmp_path):
    path = tmp_path / "guild.conf"
    Settings(path).set_language(EN)
    text = path.read_text(encoding="utf-8")
    assert KEY_LANGUAGE == "appearance/language"
    assert "language=en" in text

@pytest.mark.parametrize("stored", ["fr", "", "EN", "pt", "lixo"])
def test_an_invalid_stored_language_falls_back_to_portuguese(tmp_path, stored):
    path = tmp_path / "guild.conf"
    path.write_text(f"[appearance]\nlanguage={stored}\n", encoding="utf-8")
    assert Settings(path).language == PT_BR

def test_setting_an_unknown_language_raises_and_changes_nothing():
    settings = Settings()
    settings.set_language(ES)
    spy = QSignalSpy(settings.changed)
    with pytest.raises(ValueError):
        settings.set_language("fr")
    assert settings.language == ES
    assert spy.count() == 0

def test_changing_the_language_emits_once_and_repeating_it_does_not():
    settings = Settings()
    spy = QSignalSpy(settings.changed)
    settings.set_language(EN)
    settings.set_language(EN)
    assert spy.count() == 1
    assert spy.at(0) == [KEY_LANGUAGE]
    settings.set_language(PT_BR)
    assert spy.count() == 2

def test_saving_the_language_does_not_touch_the_other_preferences(tmp_path):
    path = tmp_path / "guild.conf"
    settings = Settings(path)
    settings.set_theme("dark")
    settings.set_startup("blank")
    settings.set_language(ES)
    again = Settings(path)
    assert (again.theme, again.startup, again.language) == ("dark", "blank", ES)

def test_changing_the_language_does_not_change_the_running_one():
    settings = Settings()
    settings.set_language(EN)
    assert i18n.current() == PT_BR

@pytest.fixture
def restore_qt_language(app):
    yield
    language.apply(app, PT_BR)

@pytest.mark.parametrize(
    ("code", "locale"),
    [(PT_BR, "pt_BR"), (EN, "en_US"), (ES, "es_ES")],
)
def test_applying_a_language_sets_the_engine_the_qt_locale_and_the_translators(app, restore_qt_language, code, locale):
    language.apply(app, code)
    assert i18n.current() == code
    assert QLocale().name() == locale
    assert len(language._translators) == 2

def test_the_qt_standard_texts_follow_the_language(app, restore_qt_language):
    language.apply(app, PT_BR)
    assert QApplication.translate("QPlatformTheme", "Cancel") == "Cancelar"
    language.apply(app, EN)
    assert QApplication.translate("QPlatformTheme", "Cancel") == "Cancel"
    language.apply(app, ES)
    assert QApplication.translate("QPlatformTheme", "Cancel") == "Cancelar"
    assert QApplication.translate("QPlatformTheme", "Save") == "Guardar"
    language.apply(app, PT_BR)
    assert QApplication.translate("QPlatformTheme", "Save") == "Salvar"

def test_applying_twice_does_not_pile_up_translators(app, restore_qt_language):
    for code in (EN, ES, PT_BR, EN, EN):
        language.apply(app, code)
        assert len(language._translators) == 2

def test_applying_an_unknown_language_changes_nothing(app, restore_qt_language):
    language.apply(app, EN)
    with pytest.raises(ValueError):
        language.apply(app, "fr")
    assert i18n.current() == EN
    assert QLocale().name() == "en_US"

@pytest.mark.parametrize("code", LANGUAGES)
def test_every_data_cleaner_item_has_a_name_in_every_language(code):
    from guild.core import data_cleaner

    items = {
        data_cleaner.HISTORY,
        data_cleaner.SEARCHES,
        data_cleaner.COOKIES,
        data_cleaner.CACHE,
        data_cleaner.PERMISSIONS,
    }
    for item in items:
        assert f"clear.item.{item}" in CATALOGS[code]
    assert items == {
        key.split(".")[-1] for key in CATALOGS[code] if key.startswith("clear.item.")
    }

@pytest.mark.parametrize("code", [PT_BR, EN, ES])
def test_every_clearing_kind_and_period_has_a_name_in_every_language(code):
    from guild.core import data_cleaner

    for kind in data_cleaner.ALL_KINDS:
        assert CATALOGS[code][f"clear.kind.{kind}"].strip()
    for period in data_cleaner.PERIODS:
        assert CATALOGS[code][f"clear.period.{period}"].strip()
    assert {key.split(".")[-1] for key in CATALOGS[code] if key.startswith("clear.kind.")} == set(data_cleaner.ALL_KINDS)
    assert {key.split(".")[-1] for key in CATALOGS[code] if key.startswith("clear.period.") and key != "clear.period.heading" and key != "clear.period_note"} == set(data_cleaner.PERIODS)

def test_each_download_failure_reason_reads_right_in_each_language():
    from PySide6.QtWebEngineCore import QWebEngineDownloadRequest

    from guild.core.downloads import describe_failure

    reason = QWebEngineDownloadRequest.DownloadInterruptReason
    expected = {
        PT_BR: {reason.FileNoSpace: "sem espaço em disco", reason.NetworkTimeout: "tempo esgotado", reason.ServerForbidden: "acesso proibido pelo servidor"},
        EN: {reason.FileNoSpace: "no space left on disk", reason.NetworkTimeout: "timed out", reason.ServerForbidden: "access forbidden by the server"},
        ES: {reason.FileNoSpace: "sin espacio en el disco", reason.NetworkTimeout: "tiempo de espera agotado", reason.ServerForbidden: "acceso prohibido por el servidor"},
    }
    for code, cases in expected.items():
        i18n.set_language(code)
        for item, text in cases.items():
            assert describe_failure(item) == text
