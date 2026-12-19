import sys

from guild.utils.constants import APP_NAME, BLANK_URL
from guild.utils.url_utils import resolve_input

def main() -> int:
    from PySide6.QtWidgets import QApplication

    from guild.ui.app_identity import apply_identity
    from guild.ui.window_manager import WindowManager

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    apply_identity(app)

    start_url = BLANK_URL
    if len(sys.argv) > 1:
        start_url = resolve_input(sys.argv[1]) or BLANK_URL

    windows = WindowManager()
    windows.open_window(start_url)
    return app.exec()

if __name__ == "__main__":
    sys.exit(main())
