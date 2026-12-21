import configparser
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtGui import QColor, QImage, QPixmap
from guild import desktop_entry
from guild.desktop_entry import (
    ICON_SIZES,
    desktop_entry_text,
    desktop_file_path,
    icon_file_path,
    install,
    quote_exec_argument,
    uninstall,
)

def make_icon(tmp_path):
    pixmap = QPixmap(300, 300)
    pixmap.fill(QColor(30, 120, 60))
    path = tmp_path / "guild_icon.png"
    assert pixmap.save(str(path), "PNG")
    return path

def parse(path):
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    parser.read(path, encoding="utf-8")
    return parser["Desktop Entry"]

@pytest.fixture
def home(tmp_path):
    return tmp_path / "share"

def test_entry_names_the_app_guild_and_matches_the_window_class():
    text = desktop_entry_text("/venv/bin/python", "/app/main.py", with_icon=True)
    lines = text.splitlines()
    assert lines[0] == "[Desktop Entry]"
    assert "Name=Guild" in lines
    assert "Icon=guild" in lines
    assert "StartupWMClass=Guild" in lines
    assert "Terminal=false" in lines
    assert "Type=Application" in lines
    assert "Exec=/venv/bin/python /app/main.py %u" in lines
    assert "Categories=Network;WebBrowser;" in lines

def test_entry_without_icon_has_no_icon_line():
    assert "Icon=" not in desktop_entry_text("/p", "/m", with_icon=False)

def test_exec_quoting_for_special_characters():
    assert quote_exec_argument("/home/a/b") == "/home/a/b"
    assert quote_exec_argument("/home/meu usuario/app") == '"/home/meu usuario/app"'
    assert quote_exec_argument("/x/$y") == '"/x/\\\\$y"'
    assert quote_exec_argument('/x/"z"') == '"/x/\\\\"z\\\\""'

def test_install_writes_entry_and_all_icon_sizes(app, tmp_path, home):
    written = install(
        base=home,
        python="/venv/bin/python",
        main_script=tmp_path / "main.py",
        icon_path=make_icon(tmp_path),
        refresh_caches=False,
    )
    entry = desktop_file_path(home)
    assert written["desktop"] == entry and entry.exists()
    assert not written["icon_missing"]
    values = parse(entry)
    assert values["Name"] == "Guild"
    assert values["Icon"] == "guild"
    assert values["Exec"] == f"/venv/bin/python {tmp_path / 'main.py'} %u"
    assert entry.stat().st_mode & 0o111
    for size in ICON_SIZES:
        image = QImage(str(icon_file_path(size, home)))
        assert (image.width(), image.height()) == (size, size)
        assert image.pixelColor(0, 0).alpha() == 0
        assert image.pixelColor(size // 2, size // 2).alpha() == 255

def test_install_with_spaces_in_paths_keeps_a_single_command(app, tmp_path, home):
    spaced = tmp_path / "meu projeto"
    spaced.mkdir()
    install(
        base=home,
        python=str(spaced / "venv" / "bin" / "python"),
        main_script=spaced / "main.py",
        icon_path=make_icon(tmp_path),
        refresh_caches=False,
    )
    command = parse(desktop_file_path(home))["Exec"]
    assert command == f'"{spaced}/venv/bin/python" "{spaced}/main.py" %u'

def test_install_without_icon_file_still_writes_the_entry(app, tmp_path, home):
    written = install(
        base=home,
        python="/p",
        main_script=tmp_path / "main.py",
        icon_path=tmp_path / "nao_existe.png",
        refresh_caches=False,
    )
    assert written["icon_missing"] and written["icons"] == []
    values = parse(desktop_file_path(home))
    assert values["Name"] == "Guild"
    assert "Icon" not in values
    assert not (home / "icons").exists()

def test_install_twice_overwrites_cleanly(app, tmp_path, home):
    for python in ("/um/python", "/dois/python"):
        install(base=home, python=python, main_script=tmp_path / "main.py", icon_path=make_icon(tmp_path), refresh_caches=False)
    assert parse(desktop_file_path(home))["Exec"].startswith("/dois/python ")

def test_uninstall_removes_everything_it_installed_and_nothing_else(app, tmp_path, home):
    install(base=home, python="/p", main_script=tmp_path / "main.py", icon_path=make_icon(tmp_path), refresh_caches=False)
    other = home / "applications" / "outro.desktop"
    other.write_text("[Desktop Entry]\nName=Outro\n", encoding="utf-8")
    removed = uninstall(base=home, refresh_caches=False)
    assert len(removed) == 1 + len(ICON_SIZES)
    assert not desktop_file_path(home).exists()
    assert not any(icon_file_path(size, home).exists() for size in ICON_SIZES)
    assert other.exists()
    assert uninstall(base=home, refresh_caches=False) == []

def test_data_home_follows_xdg_data_home(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "dados"))
    assert desktop_entry.data_home() == tmp_path / "dados"
    assert desktop_file_path() == tmp_path / "dados" / "applications" / "guild.desktop"
    monkeypatch.delenv("XDG_DATA_HOME")
    assert desktop_entry.data_home().parts[-2:] == (".local", "share")

def test_command_line_without_a_valid_action_prints_usage(capsys):
    assert desktop_entry.main([]) == 2
    assert "install" in capsys.readouterr().out
    assert desktop_entry.main(["qualquer"]) == 2

def test_command_line_install_and_uninstall(app, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(desktop_entry, "_refresh", lambda base: None)
    from guild.ui import app_icon

    monkeypatch.setattr(app_icon, "ICON_PATH", tmp_path / "ausente.png")
    assert desktop_entry.main(["install"]) == 0
    out = capsys.readouterr().out
    assert "Entrada criada" in out and "guild/assets" in out
    assert "arquivo não encontrado" in out and str(tmp_path / "ausente.png") in out
    assert desktop_file_path().exists()
    assert desktop_entry.main(["uninstall"]) == 0
    assert not desktop_file_path().exists()

def test_command_line_reports_an_unreadable_icon(app, tmp_path, monkeypatch, capsys):
    broken = tmp_path / "quebrado.png"
    broken.write_bytes(b"isto nao e uma imagem")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(desktop_entry, "_refresh", lambda base: None)
    from guild.ui import app_icon

    monkeypatch.setattr(app_icon, "ICON_PATH", broken)
    assert desktop_entry.main(["install"]) == 0
    out = capsys.readouterr().out
    assert "o Qt não conseguiu ler a imagem" in out and str(broken) in out
    assert "arquivo não encontrado" not in out

def test_the_entry_names_the_app_in_each_language():
    lines = desktop_entry_text("/p", "/m", with_icon=False).splitlines()
    assert "GenericName=Navegador web" in lines
    assert "GenericName[en]=Web browser" in lines
    assert "GenericName[es]=Navegador web" in lines
    assert "Comment=Navegador web minimalista com mapa de navegação" in lines
    assert "Comment[en]=Minimalist web browser with a navigation map" in lines
    assert "Comment[es]=Navegador web minimalista con mapa de navegación" in lines

def test_the_localized_keys_still_parse_as_a_desktop_file(tmp_path):
    path = tmp_path / "guild.desktop"
    path.write_text(desktop_entry_text("/p", "/m", with_icon=True), encoding="utf-8")
    entry = parse(path)
    assert entry["GenericName[en]"] == "Web browser"
    assert entry["Comment[es]"].endswith("navegación")
    assert entry["Name"] == "Guild"
