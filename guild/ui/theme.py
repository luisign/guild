from __future__ import annotations
import os

PALETTE = {
    "background": "#FAFAF8",
    "surface": "#FFFFFF",
    "text": "#171717",
    "icon": "#292929",
    "icon_disabled": "#B4B4AE",
    "text_secondary": "#6F6F6F",
    "border": "#E5E5E2",
    "border_strong": "#BDBDB8",
    "map_line": "#8A8A85",
    "accent": "#222222",
    "gradient_top": "#FFFFFF",
    "gradient_bottom": "#F2F4F3",
    "secure": "#1B6E3C",
    "insecure": "#8A4B00",
    "error": "#B3261E",
}

GLASS_TOP_ALPHA = 235
GLASS_ALPHA = 184
SHADOW_RGB = (25, 35, 45)
SHADOW_ALPHA = 20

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
        hover, pressed = "rgba(23, 23, 23, 0.07)", "rgba(23, 23, 23, 0.13)"
    else:
        window_bg = p["background"]
        hover, pressed = "#EFEFEC", "#E5E5E2"

    def tint(key: str, alpha: float) -> str:
        if not effects:
            return blend(p[key], alpha, p["surface"])
        h = p[key]
        return f"rgba({int(h[1:3], 16)}, {int(h[3:5], 16)}, {int(h[5:7], 16)}, {alpha})"

    return f"""
QMainWindow {{ background: {window_bg}; }}
QMainWindow[translucent="true"] {{ background: transparent; }}
QWidget#WindowBody {{ background: {window_bg}; }}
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
QToolButton#CloseButton:hover {{ background: {p['error']}; }}
QToolButton#CloseButton:pressed {{ background: {blend(p['error'], 0.85, '#000000')}; }}

QGraphicsView#MapView {{ border: none; background: {window_bg}; }}

QLabel#PrivateBadge {{
    background: {pressed}; color: {p['text']}; border-radius: 9px; padding: 3px 11px; font-size: 12px; font-weight: 600;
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
QFrame#ListPanel QToolButton#PanelTextButton {{ padding: 4px 9px; font-size: 12px; color: {p['text_secondary']}; }}
QFrame#ListPanel QToolButton#PanelTextButton[confirming="true"] {{ color: {p['error']}; font-weight: 600; }}
QFrame#ListPanel QToolButton#PanelTextButton:disabled {{ color: {p['icon_disabled']}; }}
QFrame#ListPanel QListWidget {{ background: transparent; border: none; outline: none; }}

QFrame#PermissionPopover QLabel#PermissionMessage {{ font-size: 13px; }}
QFrame#PermissionPopover QLabel#PermissionMore {{ color: {p['text_secondary']}; font-size: 12px; }}
QFrame#ClearDataDialog QLabel#ClearDataTitle {{ font-size: 15px; font-weight: 700; }}
QFrame#ClearDataDialog QLabel#ClearDataBody {{ font-size: 13px; }}
QFrame#ClearDataDialog QLabel#ClearDataNote {{ color: {p['text_secondary']}; font-size: 12px; }}
QFrame#SettingsDialog QScrollArea#SettingsScroll {{ background: transparent; border: none; }}
QFrame#SettingsDialog QWidget#SettingsBody {{ background: transparent; }}
QFrame#SettingsDialog QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QFrame#SettingsDialog QScrollBar::handle:vertical {{ background: {p['border_strong']}; border-radius: 4px; min-height: 24px; }}
QFrame#SettingsDialog QScrollBar::add-line:vertical, QFrame#SettingsDialog QScrollBar::sub-line:vertical {{ height: 0; }}
QFrame#SettingsDialog QScrollBar::add-page:vertical, QFrame#SettingsDialog QScrollBar::sub-page:vertical {{ background: transparent; }}
QFrame#SettingsDialog QLabel#SettingsTitle {{ font-size: 15px; font-weight: 700; }}
QFrame#SettingsDialog QLabel#SettingsHeading {{ color: {p['text_secondary']}; font-size: 12px; font-weight: 700; }}
QFrame#SettingsDialog QLabel#SettingsNote {{ color: {p['text_secondary']}; font-size: 12px; }}
QFrame#SettingsDialog QLabel#SettingsFolder {{ font-size: 13px; }}
QFrame#PermissionPopover QPushButton, QFrame#ClearDataDialog QPushButton, QFrame#SettingsDialog QPushButton {{
    background: {p['surface']}; color: {p['text']}; border: 1px solid {p['border_strong']}; border-radius: 8px;
    padding: 6px 14px; font-weight: 600;
}}
QFrame#PermissionPopover QPushButton:hover, QFrame#ClearDataDialog QPushButton:hover, QFrame#SettingsDialog QPushButton:hover {{ background: {hover}; }}
QFrame#PermissionPopover QPushButton:pressed, QFrame#ClearDataDialog QPushButton:pressed, QFrame#SettingsDialog QPushButton:pressed {{ background: {pressed}; }}
QFrame#ClearDataDialog QPushButton:focus, QFrame#SettingsDialog QPushButton:focus {{ border: 1px solid {p['accent']}; }}
QFrame#SettingsDialog QPushButton:disabled {{ color: {p['icon_disabled']}; border: 1px solid {p['border']}; }}
QFrame#SettingsDialog QPushButton#SettingsChoice:checked {{ background: {p['accent']}; color: {p['surface']}; border: 1px solid {p['accent']}; }}
QFrame#SettingsDialog QPushButton#SettingsChoice:checked:hover {{ background: {blend(p['accent'], 0.85, '#FFFFFF')}; }}
QFrame#SettingsDialog QPushButton#SettingsChoice:checked:pressed {{ background: {blend(p['accent'], 0.7, '#000000')}; }}
QFrame#PermissionPopover QPushButton#PermissionAllow, QFrame#ClearDataDialog QPushButton#ClearDataConfirm {{
    background: {p['accent']}; color: {p['surface']}; border: 1px solid {p['accent']};
}}
QFrame#PermissionPopover QPushButton#PermissionAllow:hover, QFrame#ClearDataDialog QPushButton#ClearDataConfirm:hover {{
    background: {blend(p['accent'], 0.85, '#FFFFFF')};
}}
QFrame#PermissionPopover QPushButton#PermissionAllow:pressed, QFrame#ClearDataDialog QPushButton#ClearDataConfirm:pressed {{
    background: {blend(p['accent'], 0.7, '#000000')};
}}
QFrame#ClearDataDialog QPushButton#ClearDataConfirm:disabled {{
    background: {blend(p['accent'], 0.5, '#FFFFFF')}; border: 1px solid {blend(p['accent'], 0.5, '#FFFFFF')};
}}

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
QMenu::separator {{ height: 1px; background: {p['border']}; margin: 5px 8px; }}
"""
