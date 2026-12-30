from __future__ import annotations
import os
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QPalette

MODE_SYSTEM = "system"
MODE_LIGHT = "light"
MODE_DARK = "dark"
MODES = (MODE_SYSTEM, MODE_LIGHT, MODE_DARK)
THEMES = (MODE_LIGHT, MODE_DARK)

LIGHT = {
    "background": "#FAFAF8",
    "surface": "#FFFFFF",
    "text": "#171717",
    "icon": "#292929",
    "icon_disabled": "#B4B4AE",
    "text_secondary": "#6F6F6F",
    "border": "#E5E5E2",
    "border_strong": "#BDBDB8",
    "map_line": "#8A8A85",
    "map_grid": "#C6C6C2",
    "accent": "#222222",
    "gradient_top": "#FFFFFF",
    "gradient_bottom": "#F2F4F3",
    "secure": "#1B6E3C",
    "insecure": "#8A4B00",
    "error": "#B3261E",
    "danger": "#B3261E",
    "hover": "#EFEFEC",
    "pressed": "#E5E5E2",
}

DARK = {
    "background": "#171716",
    "surface": "#242423",
    "text": "#EDEDE9",
    "icon": "#E0E0DB",
    "icon_disabled": "#5F5F5A",
    "text_secondary": "#A6A6A0",
    "border": "#3A3A37",
    "border_strong": "#575752",
    "map_line": "#7A7A74",
    "map_grid": "#45453F",
    "accent": "#EDEDE9",
    "gradient_top": "#2A2A29",
    "gradient_bottom": "#1C1C1B",
    "secure": "#6CCB8F",
    "insecure": "#E2A04D",
    "error": "#FF8A80",
    "danger": "#C62F27",
    "hover": "#2F2F2D",
    "pressed": "#3A3A37",
}

_PALETTES = {MODE_LIGHT: LIGHT, MODE_DARK: DARK}

_LOOKS = {
    MODE_LIGHT: {
        "GLASS_RGB": (255, 255, 255),
        "GLASS_TOP_ALPHA": 235,
        "GLASS_ALPHA": 184,
        "GLASS_EDGE": (25, 35, 45, 26),
        "GLASS_HIGHLIGHT": (255, 255, 255, 230),
        "SHADOW_RGB": (25, 35, 45),
        "SHADOW_ALPHA": 20,
        "NODE_FILL_TOP": (255, 255, 255, 250),
        "NODE_FILL_BOTTOM": (249, 250, 249, 244),
        "NODE_HIGHLIGHT": (255, 255, 255, 235),
        "OVERLAY_RGB": (23, 23, 23),
        "HOVER_ALPHA": 0.07,
        "PRESSED_ALPHA": 0.13,
        "ROW_HOVER_ALPHA": 18,
        "ROW_SELECTED_ALPHA": 34,
    },
    MODE_DARK: {
        "GLASS_RGB": (44, 44, 42),
        "GLASS_TOP_ALPHA": 248,
        "GLASS_ALPHA": 240,
        "GLASS_EDGE": (255, 255, 255, 22),
        "GLASS_HIGHLIGHT": (255, 255, 255, 38),
        "SHADOW_RGB": (0, 0, 0),
        "SHADOW_ALPHA": 70,
        "NODE_FILL_TOP": (48, 48, 46, 250),
        "NODE_FILL_BOTTOM": (38, 38, 36, 244),
        "NODE_HIGHLIGHT": (255, 255, 255, 26),
        "OVERLAY_RGB": (255, 255, 255),
        "HOVER_ALPHA": 0.08,
        "PRESSED_ALPHA": 0.15,
        "ROW_HOVER_ALPHA": 20,
        "ROW_SELECTED_ALPHA": 36,
    },
}

PALETTE = dict(LIGHT)
GLASS_RGB = (255, 255, 255)
GLASS_TOP_ALPHA = 235
GLASS_ALPHA = 184
GLASS_EDGE = (25, 35, 45, 26)
GLASS_HIGHLIGHT = (255, 255, 255, 230)
SHADOW_RGB = (25, 35, 45)
SHADOW_ALPHA = 20
NODE_FILL_TOP = (255, 255, 255, 250)
NODE_FILL_BOTTOM = (249, 250, 249, 244)
NODE_HIGHLIGHT = (255, 255, 255, 235)
OVERLAY_RGB = (23, 23, 23)
HOVER_ALPHA = 0.07
PRESSED_ALPHA = 0.13
ROW_HOVER_ALPHA = 18
ROW_SELECTED_ALPHA = 34

_current = MODE_LIGHT

class _Notifier(QObject):
    changed = Signal()

notifier = _Notifier()

def current() -> str:
    return _current

def is_dark() -> bool:
    return _current == MODE_DARK

def apply(name: str) -> bool:
    global _current
    if name not in _PALETTES:
        raise ValueError(f"Tema desconhecido: {name}")
    if name == _current:
        return False
    _current = name
    PALETTE.clear()
    PALETTE.update(_PALETTES[name])
    globals().update(_LOOKS[name])
    notifier.changed.emit()
    return True

def application_palette() -> QPalette:
    p = PALETTE
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: p["background"],
        QPalette.ColorRole.WindowText: p["text"],
        QPalette.ColorRole.Base: p["surface"],
        QPalette.ColorRole.AlternateBase: p["background"],
        QPalette.ColorRole.Text: p["text"],
        QPalette.ColorRole.Button: p["surface"],
        QPalette.ColorRole.ButtonText: p["text"],
        QPalette.ColorRole.ToolTipBase: p["surface"],
        QPalette.ColorRole.ToolTipText: p["text"],
        QPalette.ColorRole.Highlight: p["accent"],
        QPalette.ColorRole.HighlightedText: p["surface"],
        QPalette.ColorRole.PlaceholderText: p["text_secondary"],
        QPalette.ColorRole.BrightText: p["text"],
        QPalette.ColorRole.Link: p["text"],
        QPalette.ColorRole.LinkVisited: p["text_secondary"],
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(p["icon_disabled"]))
    return palette

def effects_enabled() -> bool:
    return os.environ.get("GUILD_NO_EFFECTS", "").strip().lower() not in {"1", "true", "yes", "sim"}

def _channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

def relative_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)

def contrast_ratio(foreground: str, background: str) -> float:
    a, b = relative_luminance(foreground), relative_luminance(background)
    lighter, darker = max(a, b), min(a, b)
    return (lighter + 0.05) / (darker + 0.05)

def blend(foreground_hex: str, alpha: float, background_hex: str) -> str:
    fg = [int(foreground_hex[i : i + 2], 16) for i in (1, 3, 5)]
    bg = [int(background_hex[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(f * alpha + b * (1 - alpha)):02X}" for f, b in zip(fg, bg))

def stylesheet(effects: bool | None = None) -> str:
    if effects is None:
        effects = effects_enabled()
    p = PALETTE
    if effects:
        window_bg = (
            f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p['gradient_top']}, stop:1 {p['gradient_bottom']})"
        )
        red, green, blue = OVERLAY_RGB
        hover = f"rgba({red}, {green}, {blue}, {HOVER_ALPHA})"
        pressed = f"rgba({red}, {green}, {blue}, {PRESSED_ALPHA})"
    else:
        window_bg = p["background"]
        hover, pressed = p["hover"], p["pressed"]

    def tint(key: str, alpha: float) -> str:
        if not effects:
            return blend(p[key], alpha, p["surface"])
        h = p[key]
        return f"rgba({int(h[1:3], 16)}, {int(h[3:5], 16)}, {int(h[5:7], 16)}, {alpha})"

    return f"""
QMainWindow {{ background: {window_bg}; }}
QMainWindow[translucent="true"] {{ background: transparent; }}
QWidget {{ color: {p['text']}; font-size: 13px; }}
QToolTip {{ background: {p['surface']}; color: {p['text']}; border: 1px solid {p['border']}; padding: 4px 6px; }}

QToolButton {{
    background: transparent; border: none; border-radius: 8px; padding: 6px; color: {p['text']};
}}
QToolButton:hover {{ background: {hover}; }}
QToolButton:pressed {{ background: {pressed}; }}
QToolButton:disabled {{ color: {p['icon_disabled']}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}
QToolButton#MapButton {{ border: 1px solid transparent; }}
QToolButton#MapButton:hover {{ background: {hover}; }}
QToolButton#MapButton:checked {{ background: {pressed}; border: 1px solid {p['accent']}; }}

QToolButton#WindowButton {{ border-radius: 8px; }}
QToolButton#CloseButton {{ border-radius: 8px; }}
QToolButton#CloseButton:hover {{ background: {p['danger']}; }}
QToolButton#CloseButton:pressed {{ background: {blend(p['danger'], 0.85, '#000000')}; }}

QGraphicsView#MapView {{ border: none; background: {p['background']}; }}

QLabel#PrivateBadge {{
    background: {pressed}; color: {p['text']}; border-radius: 11px; padding: 4px 8px;
}}

QFrame#AddressField {{
    background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 10px;
}}
QFrame#AddressField[focused="true"] {{ border: 1px solid {p['accent']}; }}
QFrame#AddressField QLineEdit {{
    background: transparent; border: none; padding: 6px 4px; font-size: 14px;
    selection-background-color: {p['accent']}; selection-color: {p['surface']};
}}
QFrame#AddressField QToolButton {{ padding: 4px; border-radius: 6px; }}

QFrame#AddressField QToolButton#ZoomBadge {{
    padding: 2px 8px; border-radius: 8px; font-size: 12px; font-weight: 600; color: {p['text_secondary']};
}}
QFrame#AddressField QToolButton#ZoomBadge:hover {{ background: {hover}; color: {p['text']}; }}
QFrame#AddressField QToolButton#ZoomBadge:pressed {{ background: {pressed}; }}

QLabel#SecurityBadge {{ padding: 2px 8px; border-radius: 8px; font-size: 12px; font-weight: 600; }}
QLabel#SecurityBadge[state="secure"] {{ color: {p['secure']}; background: {tint('secure', 0.10)}; padding: 2px 6px; }}
QLabel#SecurityBadge[state="insecure"] {{ color: {p['insecure']}; background: {tint('insecure', 0.11)}; }}
QLabel#SecurityBadge[state="error"] {{ color: {p['error']}; background: {tint('error', 0.10)}; }}

QFrame#FindBar QLineEdit {{
    background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 8px; padding: 5px 8px;
    selection-background-color: {p['accent']}; selection-color: {p['surface']};
}}
QFrame#FindBar QLineEdit:focus {{ border: 1px solid {p['accent']}; }}
QFrame#FindBar QLabel {{ color: {p['text_secondary']}; font-size: 12px; }}

QFrame#ListPanel QLineEdit {{
    background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 8px; padding: 6px 9px;
    selection-background-color: {p['accent']}; selection-color: {p['surface']};
}}
QFrame#ListPanel QLineEdit:focus {{ border: 1px solid {p['accent']}; }}
QFrame#ListPanel QLabel#PanelHeading {{ font-size: 14px; font-weight: 600; padding-left: 2px; }}
QFrame#ListPanel QLabel#PanelEmpty {{ color: {p['text_secondary']}; padding: 28px 18px; }}
QFrame#ListPanel QLabel#PanelNote {{ color: {p['text_secondary']}; font-size: 12px; padding: 0 4px; }}
QFrame#ListPanel QLabel#PanelNote[failed="true"] {{ color: {p['error']}; }}
QFrame#ListPanel QToolButton#PanelTextButton {{ padding: 4px 9px; font-size: 12px; color: {p['text_secondary']}; }}
QFrame#ListPanel QToolButton#PanelTextButton[confirming="true"] {{ color: {p['error']}; font-weight: 600; }}
QFrame#ListPanel QToolButton#PanelTextButton:disabled {{ color: {p['icon_disabled']}; }}
QFrame#ListPanel QListWidget {{ background: transparent; border: none; outline: none; }}

QFrame#PermissionPopover QLabel#PermissionMessage, QFrame#LoginCard QLabel#PermissionMessage {{ font-size: 13px; }}
QFrame#PermissionPopover QLabel#PermissionMore {{ color: {p['text_secondary']}; font-size: 12px; }}
QFrame#ClearDataDialog QLabel#ClearDataTitle {{ font-size: 15px; font-weight: 700; }}
QFrame#ClearDataDialog QLabel#ClearDataBody {{ font-size: 13px; }}
QFrame#ClearDataDialog QLabel#ClearDataNote {{ color: {p['text_secondary']}; font-size: 12px; }}
QFrame#SettingsDialog QScrollArea#SettingsScroll, QFrame#PrintDialog QScrollArea#SettingsScroll, QFrame#ClearDataDialog QScrollArea#SettingsScroll {{ background: transparent; border: none; }}
QFrame#SettingsDialog QWidget#SettingsBody, QFrame#PrintDialog QWidget#SettingsBody, QFrame#ClearDataDialog QWidget#SettingsBody {{ background: transparent; }}
QFrame#SettingsDialog QScrollBar:vertical, QFrame#PrintDialog QScrollBar:vertical, QFrame#ClearDataDialog QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QFrame#SettingsDialog QScrollBar::handle:vertical, QFrame#PrintDialog QScrollBar::handle:vertical, QFrame#ClearDataDialog QScrollBar::handle:vertical {{ background: {p['border_strong']}; border-radius: 4px; min-height: 24px; }}
QFrame#SettingsDialog QScrollBar::add-line:vertical, QFrame#SettingsDialog QScrollBar::sub-line:vertical, QFrame#PrintDialog QScrollBar::add-line:vertical, QFrame#ClearDataDialog QScrollBar::add-line:vertical, QFrame#PrintDialog QScrollBar::sub-line:vertical, QFrame#ClearDataDialog QScrollBar::sub-line:vertical {{ height: 0; }}
QFrame#SettingsDialog QScrollBar::add-page:vertical, QFrame#SettingsDialog QScrollBar::sub-page:vertical, QFrame#PrintDialog QScrollBar::add-page:vertical, QFrame#ClearDataDialog QScrollBar::add-page:vertical, QFrame#PrintDialog QScrollBar::sub-page:vertical, QFrame#ClearDataDialog QScrollBar::sub-page:vertical {{ background: transparent; }}
QFrame#SettingsDialog QLabel#SettingsTitle, QFrame#PrintDialog QLabel#SettingsTitle {{ font-size: 15px; font-weight: 700; }}
QFrame#SettingsDialog QLabel#SettingsHeading, QFrame#PrintDialog QLabel#SettingsHeading, QFrame#ClearDataDialog QLabel#SettingsHeading {{ color: {p['text_secondary']}; font-size: 12px; font-weight: 700; }}
QFrame#SettingsDialog QLabel#SettingsNote, QFrame#PrintDialog QLabel#SettingsNote, QFrame#ClearDataDialog QLabel#SettingsNote {{ color: {p['text_secondary']}; font-size: 12px; }}
QFrame#SettingsDialog QLabel#SettingsFolder, QFrame#PrintDialog QLabel#SettingsFolder {{ font-size: 13px; }}
QFrame#PrintDialog QLabel#PrintPage {{ color: {p['text_secondary']}; font-size: 12px; }}
QFrame#PrintDialog QLabel#PrintError {{ color: {p['error']}; font-size: 12px; }}
QFrame#PrintDialog QLabel#PrintCopies {{ font-size: 13px; font-weight: 600; }}
QFrame#PrintDialog QLineEdit#PrintPages {{
    background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 8px; padding: 6px 9px;
    selection-background-color: {p['accent']}; selection-color: {p['surface']};
}}
QFrame#PrintDialog QLineEdit#PrintPages:focus {{ border: 1px solid {p['accent']}; }}
QFrame#PermissionPopover QPushButton, QFrame#LoginCard QPushButton, QFrame#ClearDataDialog QPushButton, QFrame#SettingsDialog QPushButton, QFrame#PrintDialog QPushButton {{
    background: {p['surface']}; color: {p['text']}; border: 1px solid {p['border_strong']}; border-radius: 8px;
    padding: 6px 14px; font-weight: 600;
}}
QFrame#PermissionPopover QPushButton:hover, QFrame#LoginCard QPushButton:hover, QFrame#ClearDataDialog QPushButton:hover, QFrame#SettingsDialog QPushButton:hover, QFrame#PrintDialog QPushButton:hover {{ background: {hover}; }}
QFrame#PermissionPopover QPushButton:pressed, QFrame#LoginCard QPushButton:pressed, QFrame#ClearDataDialog QPushButton:pressed, QFrame#SettingsDialog QPushButton:pressed, QFrame#PrintDialog QPushButton:pressed {{ background: {pressed}; }}
QFrame#ClearDataDialog QPushButton:focus, QFrame#SettingsDialog QPushButton:focus, QFrame#PrintDialog QPushButton:focus {{ border: 1px solid {p['accent']}; }}
QFrame#SettingsDialog QPushButton:disabled, QFrame#PrintDialog QPushButton:disabled, QFrame#ClearDataDialog QPushButton:disabled {{ color: {p['icon_disabled']}; border: 1px solid {p['border']}; }}
QFrame#SettingsDialog QPushButton#SettingsChoice[compact="true"], QFrame#PrintDialog QPushButton#SettingsChoice[compact="true"] {{ padding: 6px 6px; }}
QFrame#SettingsDialog QPushButton#SettingsChoice:checked, QFrame#PrintDialog QPushButton#SettingsChoice:checked, QFrame#ClearDataDialog QPushButton#SettingsChoice:checked {{ background: {p['accent']}; color: {p['surface']}; border: 1px solid {p['accent']}; }}
QFrame#SettingsDialog QPushButton#SettingsChoice:checked:hover, QFrame#PrintDialog QPushButton#SettingsChoice:checked:hover, QFrame#ClearDataDialog QPushButton#SettingsChoice:checked:hover {{ background: {blend(p['accent'], 0.85, p['surface'])}; }}
QFrame#SettingsDialog QPushButton#SettingsChoice:checked:pressed, QFrame#PrintDialog QPushButton#SettingsChoice:checked:pressed, QFrame#ClearDataDialog QPushButton#SettingsChoice:checked:pressed {{ background: {blend(p['accent'], 0.7, '#000000')}; }}
QFrame#PrintDialog QPushButton#SettingsChoice[wide="true"], QFrame#ClearDataDialog QPushButton#SettingsChoice[wide="true"] {{ text-align: left; padding: 6px 12px; }}
QFrame#PrintDialog QPushButton#PrintStep {{ padding: 0; font-size: 16px; }}
QFrame#PermissionPopover QPushButton#PermissionAllow, QFrame#LoginCard QPushButton#PermissionAllow, QFrame#ClearDataDialog QPushButton#ClearDataConfirm, QFrame#PrintDialog QPushButton#PrintConfirm {{
    background: {p['accent']}; color: {p['surface']}; border: 1px solid {p['accent']};
}}
QFrame#PermissionPopover QPushButton#PermissionAllow:hover, QFrame#LoginCard QPushButton#PermissionAllow:hover, QFrame#ClearDataDialog QPushButton#ClearDataConfirm:hover, QFrame#PrintDialog QPushButton#PrintConfirm:hover {{
    background: {blend(p['accent'], 0.85, p['surface'])};
}}
QFrame#PermissionPopover QPushButton#PermissionAllow:pressed, QFrame#LoginCard QPushButton#PermissionAllow:pressed, QFrame#ClearDataDialog QPushButton#ClearDataConfirm:pressed, QFrame#PrintDialog QPushButton#PrintConfirm:pressed {{
    background: {blend(p['accent'], 0.7, '#000000')};
}}
QFrame#ClearDataDialog QPushButton#ClearDataConfirm:disabled, QFrame#PrintDialog QPushButton#PrintConfirm:disabled {{
    background: {blend(p['accent'], 0.5, p['surface'])}; border: 1px solid {blend(p['accent'], 0.5, p['surface'])};
}}

QFrame#CollectionsMenu QLabel#CollectionsMenuName {{ font-size: 13px; font-weight: 600; padding: 2px 6px 0 6px; }}
QFrame#CollectionsMenu QLabel#CollectionsMenuStatus {{ color: {p['accent']}; font-size: 12px; padding: 0 6px 2px 6px; }}
QFrame#CollectionsMenu QPushButton {{
    background: transparent; color: {p['text_secondary']}; border: none; border-radius: 8px;
    padding: 6px 8px; font-size: 13px; text-align: left;
}}
QFrame#CollectionsMenu QPushButton:hover {{ background: {hover}; color: {p['text']}; }}
QFrame#CollectionsMenu QPushButton:pressed {{ background: {pressed}; }}
QFrame#CollectionsMenu QPushButton:disabled {{ color: {p['icon_disabled']}; background: transparent; }}

QFrame#CollectionNameDialog QLabel#CollectionTitle, QFrame#MapChoiceDialog QLabel#CollectionTitle {{ font-size: 15px; font-weight: 700; }}
QFrame#MapChoiceDialog QLabel#CollectionBody {{ font-size: 13px; }}
QFrame#CollectionNameDialog QLabel#CollectionError {{ color: {p['error']}; font-size: 12px; }}
QFrame#CollectionNameDialog QLineEdit#CollectionName {{
    background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 8px; padding: 6px 9px;
    selection-background-color: {p['accent']}; selection-color: {p['surface']};
}}
QFrame#CollectionNameDialog QLineEdit#CollectionName:focus {{ border: 1px solid {p['accent']}; }}
QFrame#CollectionNameDialog QPushButton, QFrame#MapChoiceDialog QPushButton {{
    background: {p['surface']}; color: {p['text']}; border: 1px solid {p['border_strong']}; border-radius: 8px;
    padding: 6px 14px; font-weight: 600;
}}
QFrame#CollectionNameDialog QPushButton:hover, QFrame#MapChoiceDialog QPushButton:hover {{ background: {hover}; }}
QFrame#CollectionNameDialog QPushButton:pressed, QFrame#MapChoiceDialog QPushButton:pressed {{ background: {pressed}; }}
QFrame#CollectionNameDialog QPushButton:focus, QFrame#MapChoiceDialog QPushButton:focus {{ border: 1px solid {p['accent']}; }}
QFrame#CollectionNameDialog QPushButton#CollectionConfirm, QFrame#MapChoiceDialog QPushButton#CollectionConfirm {{
    background: {p['accent']}; color: {p['surface']}; border: 1px solid {p['accent']};
}}
QFrame#CollectionNameDialog QPushButton#CollectionConfirm:hover, QFrame#MapChoiceDialog QPushButton#CollectionConfirm:hover {{
    background: {blend(p['accent'], 0.85, p['surface'])};
}}
QFrame#CollectionNameDialog QPushButton#CollectionConfirm:pressed, QFrame#MapChoiceDialog QPushButton#CollectionConfirm:pressed {{
    background: {blend(p['accent'], 0.7, '#000000')};
}}
QFrame#CollectionNameDialog QPushButton#CollectionConfirm:disabled, QFrame#MapChoiceDialog QPushButton#CollectionConfirm:disabled {{
    background: {blend(p['accent'], 0.5, p['surface'])}; border: 1px solid {blend(p['accent'], 0.5, p['surface'])};
}}

QFrame#DevToolsPanel {{ background: {p['surface']}; border: none; }}
QFrame#DevToolsPanel QFrame#DevToolsHeader {{ background: {p['surface']}; border: none; border-bottom: 1px solid {p['border']}; }}
QFrame#DevToolsPanel QLabel#DevToolsTitle {{ font-size: 12px; font-weight: 600; color: {p['text_secondary']}; }}
QFrame#DevToolsPanel QToolButton {{ padding: 4px; border-radius: 6px; }}

QFrame#DownloadToast QLabel#DownloadName {{ font-size: 13px; font-weight: 600; }}
QFrame#DownloadToast QLabel#DownloadStatus {{ color: {p['text_secondary']}; font-size: 12px; }}
QFrame#DownloadToast QLabel#DownloadStatus[state="failed"] {{ color: {p['error']}; }}
QFrame#DownloadToast QLabel#DownloadMore {{ color: {p['text_secondary']}; font-size: 12px; }}
QFrame#DownloadToast QProgressBar#DownloadBar {{ background: {p['border']}; border: none; border-radius: 2px; }}
QFrame#DownloadToast QProgressBar#DownloadBar::chunk {{ background: {p['accent']}; border-radius: 2px; }}

QMenu {{ background: {p['surface']}; border: 1px solid {p['border']}; padding: 6px; }}
QMenu::item {{ padding: 7px 24px 7px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: {hover}; color: {p['text']}; }}
QMenu::item:disabled {{ color: {p['text_secondary']}; }}
QMenu QWidget#ZoomRow {{ background: transparent; }}
QMenu QToolButton#ZoomRowStep {{ min-width: 24px; max-width: 24px; min-height: 24px; max-height: 24px; padding: 0; border-radius: 6px; font-size: 16px; }}
QMenu QToolButton#ZoomRowStep:hover, QMenu QToolButton#ZoomRowValue:hover {{ background: {hover}; }}
QMenu QToolButton#ZoomRowStep:pressed, QMenu QToolButton#ZoomRowValue:pressed {{ background: {pressed}; }}
QMenu QToolButton#ZoomRowStep:disabled, QMenu QToolButton#ZoomRowValue:disabled {{ color: {p['text_secondary']}; background: transparent; }}
QMenu QToolButton#ZoomRowValue {{ min-width: 46px; min-height: 24px; max-height: 24px; padding: 0 4px; border-radius: 6px; }}
QMenu::separator {{ height: 1px; background: {p['border']}; margin: 5px 8px; }}
"""
