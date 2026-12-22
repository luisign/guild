import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_flags = ["--disable-gpu"]
if hasattr(os, "geteuid") and os.geteuid() == 0:
    _flags.append("--no-sandbox")
_existing = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split()
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(_existing + [f for f in _flags if f not in _existing])

import pytest

@pytest.fixture(scope="session")
def app():
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])

@pytest.fixture(autouse=True)
def _light_theme_after_each_test():
    yield
    from guild.ui import theme

    if theme.apply("light"):
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.setPalette(theme.application_palette())

@pytest.fixture(autouse=True)
def _portuguese_after_each_test():
    yield
    from guild import i18n

    i18n.set_language(i18n.DEFAULT_LANGUAGE)

@pytest.fixture(autouse=True)
def _normal_scale_after_each_test():
    yield
    from guild.ui import scaling

    scaling.set_active(1.0)
