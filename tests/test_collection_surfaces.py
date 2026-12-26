import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtGui import QColor, QImage
from guild.core.storage import Storage
from guild.ui import theme
from guild.ui.collection_name_dialog import CollectionNameDialog
from guild.ui.collections_menu import CollectionsMenu
from guild.ui.collections_panel import CollectionsPanel
from guild.ui.map_choice_dialog import MapChoiceDialog

BACKDROP = QColor("#FF00FF")
THEMES = pytest.mark.parametrize("mode", ["light", "dark"])
MODES = pytest.mark.parametrize("effects", [True, False], ids=["effects", "flat"])

def configure(monkeypatch, effects):
    if effects:
        monkeypatch.delenv("GUILD_NO_EFFECTS", raising=False)
    else:
        monkeypatch.setenv("GUILD_NO_EFFECTS", "1")

def make(kind):
    if kind == "menu":
        widget = CollectionsMenu()
        widget.show_state("Pesquisa", True, 2, True)
    elif kind == "name":
        widget = CollectionNameDialog()
        widget.prepare("Salvar mapa", "Salvar", "")
        widget.fit_to(400)
    elif kind == "choice":
        widget = MapChoiceDialog()
        widget.show_ask("Salvar?", "Corpo", "Salvar mapa")
        widget.fit_to(460)
    else:
        widget = CollectionsPanel(Storage(":memory:"))
        widget.resize(420, 300)
    return widget

def close(color: QColor, expected, tolerance: int = 2) -> bool:
    target = QColor(expected)
    return all(
        abs(a - b) <= tolerance
        for a, b in ((color.red(), target.red()), (color.green(), target.green()), (color.blue(), target.blue()))
    )

@THEMES
@MODES
@pytest.mark.parametrize("kind", ["menu", "name", "choice", "panel"])
def test_the_collection_cards_hide_everything_behind_them(app, monkeypatch, mode, effects, kind):
    configure(monkeypatch, effects)
    theme.apply(mode)
    widget = make(kind)
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(BACKDROP)
    widget.render(image)
    pad = widget._pad
    probe = image.pixelColor(image.width() // 2, pad + 3)
    assert probe.alpha() == 255
    assert close(probe, theme.PALETTE["surface"], 2)
    widget.deleteLater()
