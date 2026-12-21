from __future__ import annotations
import os
import shutil
import subprocess
import sys
from pathlib import Path
from guild.utils.constants import APP_NAME, DESKTOP_ID

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ICON_SIZES = (16, 32, 48, 64, 128, 256, 512)
_SPECIAL = set(' \t\n"\'\\><~|&;$*?#()`')

def data_home() -> Path:
    configured = os.environ.get("XDG_DATA_HOME")
    return Path(configured) if configured else Path.home() / ".local" / "share"

def desktop_file_path(base: Path | None = None) -> Path:
    return (base or data_home()) / "applications" / f"{DESKTOP_ID}.desktop"

def icon_file_path(size: int, base: Path | None = None) -> Path:
    return (base or data_home()) / "icons" / "hicolor" / f"{size}x{size}" / "apps" / f"{DESKTOP_ID}.png"

def quote_exec_argument(value: str) -> str:
    if not any(char in _SPECIAL for char in value):
        return value
    escaped = "".join("\\" + char if char in '"`$\\' else char for char in value)
    return '"' + escaped.replace("\\", "\\\\") + '"'

def desktop_entry_text(python: str, main_script: str, with_icon: bool) -> str:
    command = " ".join([quote_exec_argument(python), quote_exec_argument(main_script), "%u"])
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        f"Name={APP_NAME}",
        "GenericName=Navegador web",
        "GenericName[en]=Web browser",
        "GenericName[es]=Navegador web",
        "Comment=Navegador web minimalista com mapa de navegação",
        "Comment[en]=Minimalist web browser with a navigation map",
        "Comment[es]=Navegador web minimalista con mapa de navegación",
        f"Exec={command}",
    ]
    if with_icon:
        lines.append(f"Icon={DESKTOP_ID}")
    lines += [
        "Terminal=false",
        "Categories=Network;WebBrowser;",
        f"StartupWMClass={APP_NAME}",
        "StartupNotify=true",
        "",
    ]
    return "\n".join(lines)

def install(
    base: Path | None = None,
    python: str | None = None,
    main_script: Path | None = None,
    icon_path: Path | None = None,
    refresh_caches: bool = True,
) -> dict:
    from PySide6.QtGui import QGuiApplication

    from guild.ui.app_icon import ICON_PATH, load_source, rounded_pixmap

    app = QGuiApplication.instance() or QGuiApplication([])
    used_path = Path(icon_path or ICON_PATH)
    source = load_source(used_path)
    written = {"desktop": None, "icons": [], "icon_missing": source is None, "icon_path": used_path}
    if source is not None:
        for size in ICON_SIZES:
            target = icon_file_path(size, base)
            target.parent.mkdir(parents=True, exist_ok=True)
            rounded_pixmap(source, size).save(str(target), "PNG")
            written["icons"].append(target)
    entry = desktop_file_path(base)
    entry.parent.mkdir(parents=True, exist_ok=True)
    text = desktop_entry_text(
        python or sys.executable,
        str(main_script or PROJECT_ROOT / "main.py"),
        with_icon=source is not None,
    )
    entry.write_text(text, encoding="utf-8")
    entry.chmod(0o755)
    written["desktop"] = entry
    del app
    if refresh_caches:
        _refresh(base)
    return written

def uninstall(base: Path | None = None, refresh_caches: bool = True) -> list[Path]:
    removed = []
    targets = [desktop_file_path(base)] + [icon_file_path(size, base) for size in ICON_SIZES]
    for target in targets:
        if target.exists():
            target.unlink()
            removed.append(target)
    if refresh_caches:
        _refresh(base)
    return removed

def _refresh(base: Path | None) -> None:
    root = base or data_home()
    commands = [
        ["update-desktop-database", str(root / "applications")],
        ["gtk-update-icon-cache", "-f", "-t", str(root / "icons" / "hicolor")],
    ]
    for command in commands:
        if shutil.which(command[0]) is None:
            continue
        try:
            subprocess.run(command, check=False, capture_output=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            pass

def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    action = arguments[0] if arguments else ""
    if action == "install":
        written = install()
        print(f"Entrada criada: {written['desktop']}")
        if written["icon_missing"]:
            path = written["icon_path"]
            reason = "o Qt não conseguiu ler a imagem" if path.exists() else "arquivo não encontrado"
            print(f"Ícone não instalado ({reason}): {path}")
            print("Coloque guild_icon.png em guild/assets/ e rode o comando de novo.")
        else:
            print(f"Ícones criados: {len(written['icons'])} tamanhos")
        return 0
    if action == "uninstall":
        removed = uninstall()
        print(f"Arquivos removidos: {len(removed)}")
        return 0
    print("Uso: python -m guild.desktop_entry install | uninstall")
    return 2

if __name__ == "__main__":
    sys.exit(main())
