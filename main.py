import sys
from guild.utils.constants import APP_NAME, BLANK_URL
from guild.utils.url_utils import resolve_input

def main() -> int:
    from PySide6.QtWidgets import QApplication

    from guild.core import paths
    from guild.core.logins import system_vault
    from guild.core.settings import Settings, settings_path
    from guild.core.storage import open_storage
    from guild.core.vault_worker import VaultWorker
    from guild.ui.app_identity import apply_identity
    from guild.ui import language, scaling
    from guild.ui.browser_profile import create_normal_profile
    from guild.ui.window_manager import WindowManager

    scaling.prepare(settings_path())
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    apply_identity(app)

    paths.ensure_dirs()
    settings = Settings(settings_path(), app)
    language.apply(app, settings.language)

    start_url = BLANK_URL
    if len(sys.argv) > 1:
        start_url = resolve_input(sys.argv[1], settings.search_template()) or BLANK_URL

    storage = open_storage(paths.database_path())
    profile = create_normal_profile(app)

    vault = VaultWorker(system_vault(), app)
    windows = WindowManager(profile=profile, storage=storage, settings=settings, vault=vault)
    app.aboutToQuit.connect(windows.flush_session)
    windows.open_window(start_url)
    code = app.exec()

    windows.shutdown()
    vault.shutdown()
    storage.close()
    return code

if __name__ == "__main__":
    sys.exit(main())
