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
