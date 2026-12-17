import sys

from guild.utils.constants import APP_NAME, BLANK_URL
from guild.utils.url_utils import resolve_input

def main() -> int:
    from PySide6.QtWidgets import QApplication

    from guild.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)

    start_url = BLANK_URL
    if len(sys.argv) > 1:
        start_url = resolve_input(sys.argv[1]) or BLANK_URL

    window = MainWindow(start_url=start_url)
    window.show()
    return app.exec()

if __name__ == "__main__":
    sys.exit(main())
