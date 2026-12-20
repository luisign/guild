import logging
from pathlib import Path
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QSettings
from guild.core import paths
from guild.core.downloads import default_download_folder
from guild.core.settings import (
    FILE_NAME,
    KEY_ENGINE,
    KEY_FOLDER,
    KEY_STARTUP,
    STARTUP_BLANK,
    STARTUP_RESTORE,
    Settings,
    settings_path,
)
from guild.utils.constants import DEFAULT_SEARCH_ENGINE, SEARCH_ENGINES

def record(signal):
    calls = []
    signal.connect(lambda *args: calls.append(args))
    return calls

@pytest.fixture
def file(tmp_path):
    return tmp_path / "config" / FILE_NAME

@pytest.fixture(params=["memory", "file"])
def settings(request, app, file):
    store = Settings() if request.param == "memory" else Settings(file)
    yield store
    store.deleteLater()

def test_the_defaults_are_the_documented_ones(settings):
    assert settings.startup == STARTUP_RESTORE
    assert settings.restores_session
    assert settings.search_engine == DEFAULT_SEARCH_ENGINE == "DuckDuckGo"
    assert settings.search_template() == SEARCH_ENGINES["DuckDuckGo"]
    assert settings.custom_download_folder() is None
    assert settings.download_folder() == default_download_folder()

def test_only_a_file_backed_store_is_persistent(app, file):
    assert not Settings().persistent
    assert Settings(file).persistent

def test_each_startup_mode_can_be_chosen(settings):
    settings.set_startup(STARTUP_BLANK)
    assert settings.startup == STARTUP_BLANK
    assert not settings.restores_session
    settings.set_startup(STARTUP_RESTORE)
    assert settings.startup == STARTUP_RESTORE
    assert settings.restores_session

@pytest.mark.parametrize("name", list(SEARCH_ENGINES))
def test_each_search_engine_can_be_chosen(settings, name):
    settings.set_search_engine(name)
    assert settings.search_engine == name
    assert settings.search_template() == SEARCH_ENGINES[name]

def test_a_custom_folder_replaces_the_default_and_can_be_dropped(settings, tmp_path):
    settings.set_download_folder(tmp_path / "Meus arquivos")
    assert settings.custom_download_folder() == tmp_path / "Meus arquivos"
    assert settings.download_folder() == tmp_path / "Meus arquivos"
    settings.set_download_folder(None)
    assert settings.custom_download_folder() is None
    assert settings.download_folder() == default_download_folder()

def test_a_folder_given_as_text_is_accepted(settings, tmp_path):
    settings.set_download_folder(str(tmp_path / "texto"))
    assert settings.custom_download_folder() == tmp_path / "texto"

def test_a_trailing_slash_is_not_a_different_folder(settings, tmp_path):
    changes = record(settings.changed)
    settings.set_download_folder(tmp_path / "pasta")
    settings.set_download_folder(str(tmp_path / "pasta") + "/")
    assert len(changes) == 1

def test_changes_are_announced_once_with_the_key(settings, tmp_path):
    changes = record(settings.changed)
    settings.set_startup(STARTUP_BLANK)
    settings.set_search_engine("Google")
    settings.set_download_folder(tmp_path / "x")
    settings.set_download_folder(None)
    assert changes == [(KEY_STARTUP,), (KEY_ENGINE,), (KEY_FOLDER,), (KEY_FOLDER,)]

def test_choosing_what_is_already_chosen_announces_nothing(settings):
    changes = record(settings.changed)
    settings.set_startup(STARTUP_RESTORE)
    settings.set_search_engine("DuckDuckGo")
    settings.set_download_folder(None)
    assert changes == []
    settings.set_startup(STARTUP_BLANK)
    settings.set_startup(STARTUP_BLANK)
    settings.set_search_engine("Bing")
    settings.set_search_engine("Bing")
    assert len(changes) == 2

def test_unknown_values_are_refused_and_change_nothing(settings):
    changes = record(settings.changed)
    with pytest.raises(ValueError):
        settings.set_startup("depois")
    with pytest.raises(ValueError):
        settings.set_search_engine("Yahoo")
    with pytest.raises(ValueError):
        settings.set_download_folder("Downloads")
    with pytest.raises(ValueError):
        settings.set_download_folder("")
    assert changes == []
    assert settings.startup == STARTUP_RESTORE
    assert settings.search_engine == "DuckDuckGo"
    assert settings.custom_download_folder() is None

def test_the_choices_survive_a_restart(app, file, tmp_path):
    first = Settings(file)
    first.set_startup(STARTUP_BLANK)
    first.set_search_engine("Google")
    first.set_download_folder(tmp_path / "Baixados")
    second = Settings(file)
    assert second.startup == STARTUP_BLANK
    assert second.search_engine == "Google"
    assert second.custom_download_folder() == tmp_path / "Baixados"

def test_the_file_is_written_at_once_and_only_holds_what_was_changed(app, file):
    assert not file.exists()
    store = Settings(file)
    assert not file.exists()
    store.set_search_engine("Bing")
    text = file.read_text(encoding="utf-8")
    assert "Bing" in text
    assert "startup" not in text
    assert "folder" not in text

def test_going_back_to_the_default_folder_removes_it_from_the_file(app, file, tmp_path):
    store = Settings(file)
    store.set_download_folder(tmp_path / "Baixados")
    assert "Baixados" in file.read_text(encoding="utf-8")
    store.set_download_folder(None)
    text = file.read_text(encoding="utf-8")
    assert "Baixados" not in text
    assert "folder" not in text
    assert "None" not in text
    assert Settings(file).custom_download_folder() is None

@pytest.mark.parametrize(
    "name",
    ["a,b", "com espaço", "  espaços nas pontas  ", 'aspas "duplas" e \'simples\'', "acentuação ção", "a;b=c#d", "barra\\invertida", "[colchetes]"],
)
def test_awkward_folder_names_come_back_exactly(app, file, tmp_path, name):
    folder = tmp_path / name
    Settings(file).set_download_folder(folder)
    assert Settings(file).custom_download_folder() == folder

def test_a_folder_whose_path_has_commas_in_the_middle_comes_back_whole(app, file, tmp_path):
    folder = tmp_path / "um,dois,três" / "quatro"
    Settings(file).set_download_folder(folder)
    assert Settings(file).download_folder() == folder

def test_a_folder_with_commas_written_by_hand_is_read_whole(app, file):
    file.parent.mkdir(parents=True)
    file.write_text("[downloads]\nfolder=/tmp/um,dois,tres\n", encoding="utf-8")
    assert Settings(file).custom_download_folder() == Path("/tmp/um,dois,tres")

def test_garbage_in_the_file_falls_back_to_the_defaults(app, file):
    file.parent.mkdir(parents=True)
    raw = QSettings(str(file), QSettings.Format.IniFormat)
    raw.setValue(KEY_STARTUP, "talvez")
    raw.setValue(KEY_ENGINE, "Yahoo")
    raw.setValue(KEY_FOLDER, "pasta/relativa")
    raw.sync()
    del raw
    store = Settings(file)
    assert store.startup == STARTUP_RESTORE
    assert store.search_engine == "DuckDuckGo"
    assert store.custom_download_folder() is None
    assert store.download_folder() == default_download_folder()

def test_an_empty_folder_value_means_the_default(app, file):
    file.parent.mkdir(parents=True)
    raw = QSettings(str(file), QSettings.Format.IniFormat)
    raw.setValue(KEY_FOLDER, "")
    raw.sync()
    del raw
    assert Settings(file).custom_download_folder() is None

def test_a_file_that_is_not_an_ini_file_is_ignored(app, file):
    file.parent.mkdir(parents=True)
    file.write_bytes(b"\x00\xff\xfe nada de ini \x01\x02 = = =\n[[[")
    store = Settings(file)
    assert store.startup == STARTUP_RESTORE
    assert store.search_engine == "DuckDuckGo"
    store.set_search_engine("Google")
    assert Settings(file).search_engine == "Google"

def test_a_file_that_cannot_be_written_logs_and_keeps_working(app, tmp_path, caplog):
    blocker = tmp_path / "arquivo"
    blocker.write_text("não é uma pasta")
    store = Settings(blocker / FILE_NAME)
    with caplog.at_level(logging.WARNING, logger="guild.settings"):
        store.set_search_engine("Bing")
    assert "Não foi possível gravar" in caplog.text
    assert store.search_engine == "Bing"

def test_the_file_lives_in_the_config_folder(app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    assert settings_path() == tmp_path / "config" / "guild" / "guild.conf"
    assert settings_path() == paths.config_dir() / "guild.conf"

def test_the_missing_config_folder_is_created_on_the_first_write(app, tmp_path):
    target = tmp_path / "ainda" / "nao" / "existe" / FILE_NAME
    Settings(target).set_startup(STARTUP_BLANK)
    assert target.exists()
    assert Settings(target).startup == STARTUP_BLANK
