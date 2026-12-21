from __future__ import annotations
from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtWidgets import QApplication
from guild import i18n

_translators: list[QTranslator] = []
_MODULES = ("qtbase", "qtwebengine")

def apply(app: QApplication, code: str) -> None:
    i18n.set_language(code)
    locale = QLocale(i18n.QT_LOCALES[code])
    QLocale.setDefault(locale)
    for translator in _translators:
        app.removeTranslator(translator)
    _translators.clear()
    folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    for module in _MODULES:
        translator = QTranslator(app)
        if translator.load(locale, module, "_", folder):
            app.installTranslator(translator)
            _translators.append(translator)
