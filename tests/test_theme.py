import pytest

from guild.ui import theme
from guild.ui.theme import PALETTE, blend, contrast_ratio, effects_enabled, stylesheet

def test_contrast_ratio_reference_values():
    assert contrast_ratio("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert contrast_ratio("#FFFFFF", "#FFFFFF") == pytest.approx(1.0)

@pytest.mark.parametrize("background", ["surface", "background", "gradient_bottom"])
def test_main_text_and_icons_are_highly_legible(background):
    assert contrast_ratio(PALETTE["text"], PALETTE[background]) >= 7.0
    assert contrast_ratio(PALETTE["icon"], PALETTE[background]) >= 7.0

@pytest.mark.parametrize("background", ["surface", "background", "gradient_bottom"])
def test_secondary_text_passes_aa(background):
    assert contrast_ratio(PALETTE["text_secondary"], PALETTE[background]) >= 4.5

@pytest.mark.parametrize(
    "key, alpha",
    [("secure", 0.10), ("insecure", 0.11), ("error", 0.10)],
)
def test_security_badges_are_legible_on_their_tint(key, alpha):
    tinted = blend(PALETTE[key], alpha, PALETTE["surface"])
    assert contrast_ratio(PALETTE[key], tinted) >= 4.5

def test_accent_border_is_visible_against_surface():
    assert contrast_ratio(PALETTE["accent"], PALETTE["surface"]) >= 3.0

@pytest.mark.parametrize("value, expected", [("1", False), ("true", False), ("", True), ("0", True)])
def test_no_effects_environment_variable(monkeypatch, value, expected):
    monkeypatch.setenv("GUILD_NO_EFFECTS", value)
    assert effects_enabled() is expected

def test_flat_stylesheet_has_no_transparency_or_gradient():
    qss = stylesheet(effects=False)
    assert "rgba(" not in qss
    assert "qlineargradient" not in qss
    assert PALETTE["background"] in qss

def test_effects_stylesheet_uses_the_background_gradient():
    qss = stylesheet(effects=True)
    assert "qlineargradient" in qss
    assert PALETTE["gradient_top"] in qss and PALETTE["gradient_bottom"] in qss

def test_palette_keeps_the_documented_values():
    assert PALETTE["background"] == "#FAFAF8"
    assert PALETTE["text"] == "#171717"
    assert PALETTE["border"] == "#E5E5E2"
    assert PALETTE["accent"] == "#222222"
    assert theme.GLASS_ALPHA == 184
