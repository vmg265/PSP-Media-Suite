"""Colours, fonts and the style sheet.

The two themes are named after PSP shells. Accents are the colours the XMB
wears through the year; "month" follows it.
"""

import datetime
import os
import tempfile

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase

from core.config import get_resource_path
from ui import icons

PIANO_BLACK = {
    "bg": "#15171c", "side": "#101216", "surface": "#1d2027", "raised": "#282c35", "hover": "#323743",
    "line": "#2c313b", "text": "#f0f2f6", "muted": "#9aa3b2", "good": "#6fd49a", "warn": "#f3b65f", "bad": "#ff8078",
}
CERAMIC_WHITE = {
    "bg": "#f3f4f7", "side": "#e8eaef", "surface": "#ffffff", "raised": "#e9ecf1", "hover": "#dde1e8",
    "line": "#d9dde5", "text": "#171a21", "muted": "#596273", "good": "#1c7a47", "warn": "#8f5a00", "bad": "#c0362c",
}

# name: (label, accent on Piano Black, accent on Ceramic White)
ACCENTS = {
    "silver": ("Silver", "#b9c2cf", "#5b6675"),
    "yellow": ("Yellow", "#ecd04f", "#7d6500"),
    "lime": ("Lime", "#a5d453", "#4b7311"),
    "pink": ("Pink", "#f490b4", "#b83a6b"),
    "green": ("Green", "#5cc98a", "#1f7a48"),
    "lavender": ("Lavender", "#b3a4f5", "#6650c4"),
    "turquoise": ("Turquoise", "#51c9cf", "#0f747b"),
    "blue": ("Blue", "#5b9dff", "#1f62cf"),
    "purple": ("Purple", "#cd8bf0", "#8a3bb5"),
    "gold": ("Gold", "#f0ab45", "#8f5a00"),
    "bronze": ("Bronze", "#d49a72", "#8b5230"),
    "red": ("Red", "#ff7a72", "#c0362c"),
}
MONTH_ORDER = list(ACCENTS)  # January to December, as on the console


def mix(a, b, amount):
    """Blend two colours; amount 0 gives a, 1 gives b."""
    a, b = QColor(a), QColor(b)
    parts = [round(x + (y - x) * amount) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])]
    return QColor(*parts).name()


def _luminance(color):
    def linear(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b, _ = QColor(color).getRgbF()
    return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)


def ink_on(color):
    """Black or white, whichever reads better on the colour."""
    lum = _luminance(color)
    return "#0d0f13" if (lum + 0.05) / 0.055 > 1.05 / (lum + 0.05) else "#ffffff"


class _Theme(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.dark = True
        self.colors = {}
        self.apply(True, "blue", notify=False)

    def __getattr__(self, name):
        try:
            return self.__dict__["colors"][name]
        except KeyError:
            raise AttributeError(name) from None

    def apply(self, dark, accent, notify=True):
        if accent == "month":
            accent = MONTH_ORDER[datetime.date.today().month - 1]
        _, on_dark, on_light = ACCENTS.get(accent, ACCENTS["blue"])
        self.dark = dark
        base = dict(PIANO_BLACK if dark else CERAMIC_WHITE)
        base["accent"] = on_dark if dark else on_light
        base["accent_hover"] = mix(base["accent"], "#ffffff" if dark else "#000000", 0.14)
        base["accent_soft"] = mix(base["surface"], base["accent"], 0.2 if dark else 0.14)
        base["on_accent"] = ink_on(base["accent"])
        self.colors = base
        if notify:
            self.changed.emit()


theme = _Theme()
FAMILY = "M PLUS 1"


def load_fonts():
    """Register the bundled fonts and return the app font."""
    global FAMILY
    folder = get_resource_path(os.path.join("assets", "fonts"))
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if name.endswith(".otf"):
            font_id = QFontDatabase.addApplicationFont(os.path.join(folder, name))
            families = QFontDatabase.applicationFontFamilies(font_id)
            if families and name.endswith("Regular.otf"):
                FAMILY = families[0]
    return font()


def font(size=13, weight=400):
    f = QFont(FAMILY)
    f.setPixelSize(size)
    f.setWeight(QFont.Weight(weight))
    return f


def _icon_file(name, color):
    """Style sheets can only load images from disk, so icons they need are drawn there."""
    path = os.path.join(tempfile.gettempdir(), f"pspms-{name}-{color.lstrip('#')}.png")
    if not os.path.exists(path):
        icons.pixmap(name, color, 14).save(path)
    return path.replace("\\", "/")


def stylesheet():
    c = theme.colors
    return f"""
* {{ outline: none; }}
QWidget {{ color: {c['text']}; font-size: 13px; }}
QMainWindow, QDialog, #page {{ background: {c['bg']}; }}
#sidebar {{ background: {c['side']}; border-right: 1px solid {c['line']}; }}
#transfers {{ background: {c['side']}; border-left: 1px solid {c['line']}; }}
#card {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 10px; }}
#rowline {{ background: transparent; border: none; border-bottom: 1px solid {c['line']}; }}
#title {{ font-size: 24px; font-weight: 700; }}
#heading {{ font-size: 15px; font-weight: 700; }}
#strong {{ font-weight: 500; }}
#muted {{ color: {c['muted']}; }}
#small {{ color: {c['muted']}; font-size: 12px; }}
#good {{ color: {c['good']}; font-size: 12px; font-weight: 500; }}
#bad {{ color: {c['bad']}; font-size: 12px; }}
#address {{ font-size: 30px; font-weight: 700; color: {c['accent']}; }}
QToolTip {{ background: {c['raised']}; color: {c['text']}; border: 1px solid {c['line']}; padding: 5px 8px; }}

QPushButton {{ background: {c['raised']}; border: 1px solid transparent; border-radius: 8px; padding: 8px 14px; font-weight: 500; }}
QPushButton:hover {{ background: {c['hover']}; }}
QPushButton:pressed {{ background: {c['line']}; }}
QPushButton:focus {{ border-color: {c['accent']}; }}
QPushButton:disabled {{ color: {mix(c['muted'], c['bg'], 0.45)}; background: {c['surface']}; }}
QPushButton#primary {{ background: {c['accent']}; color: {c['on_accent']}; font-weight: 700; }}
QPushButton#primary:hover {{ background: {c['accent_hover']}; }}
QPushButton#primary:focus {{ border-color: {c['text']}; }}
QPushButton#primary:disabled {{ background: {c['raised']}; color: {c['muted']}; }}
QPushButton#danger {{ background: {c['bad']}; color: {ink_on(c['bad'])}; font-weight: 700; }}
QPushButton#quiet {{ background: transparent; padding: 7px 10px; }}
QPushButton#quiet:hover {{ background: {c['raised']}; }}
QPushButton#quiet:checked {{ background: {c['raised']}; }}
QPushButton#quiet::menu-indicator, QPushButton::menu-indicator {{ image: none; width: 0; }}
QPushButton#icononly {{ background: transparent; padding: 6px; min-width: 18px; }}
QPushButton#icononly:hover {{ background: {c['raised']}; }}
QPushButton#icononly:checked {{ background: {c['accent_soft']}; }}
QPushButton#nav {{ background: transparent; text-align: left; padding: 9px 12px; border-radius: 8px; }}
QPushButton#nav:hover {{ background: {c['surface']}; }}
QPushButton#nav:checked {{ background: {c['accent_soft']}; font-weight: 700; }}
QPushButton#segment {{ background: transparent; border-radius: 6px; padding: 6px 14px; color: {c['muted']}; }}
QPushButton#segment:hover {{ color: {c['text']}; }}
QPushButton#segment:checked {{ background: {c['surface'] if not theme.dark else c['hover']}; color: {c['text']}; font-weight: 700; }}
#segments {{ background: {c['raised']}; border-radius: 8px; }}
QPushButton#chip {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 15px; padding: 6px 14px; }}
QPushButton#chip:hover {{ border-color: {c['accent']}; }}

QLineEdit, QComboBox, QSpinBox {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 8px; padding: 8px 10px;
    selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {c['accent']}; }}
QLineEdit#big {{ font-size: 15px; padding: 11px 12px; }}
QComboBox {{ padding-right: 26px; min-height: 18px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url({_icon_file('chevron-down', c['muted'])}); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{ background: {c['surface']}; border: 1px solid {c['line']}; padding: 4px;
    selection-background-color: {c['accent_soft']}; selection-color: {c['text']}; }}

QCheckBox {{ spacing: 9px; padding: 3px 0; }}
QCheckBox::indicator, QListView::indicator {{ width: 17px; height: 17px; border: 1px solid {c['muted']}; border-radius: 5px; background: transparent; }}
QCheckBox::indicator:checked, QListView::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']};
    image: url({_icon_file('check', c['on_accent'])}); }}
QCheckBox::indicator:focus {{ border-color: {c['text']}; }}

QProgressBar {{ background: {c['raised']}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 3px; }}
QSlider::groove:horizontal {{ background: {c['raised']}; height: 4px; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {c['accent']}; width: 16px; margin: -6px 0; border-radius: 8px; }}

QListView, QPlainTextEdit, QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QListView#plain::item {{ padding: 9px 10px; border-radius: 7px; }}
QListView#plain::item:hover {{ background: {c['surface']}; }}
QListView#plain::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
QPlainTextEdit {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 8px; padding: 8px; }}

QMenu {{ background: {c['surface']}; border: 1px solid {c['line']}; padding: 5px; }}
QMenu::item {{ padding: 8px 22px 8px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {c['accent_soft']}; }}
QMenu::item:disabled {{ color: {c['muted']}; }}
QMenu::separator {{ height: 1px; background: {c['line']}; margin: 5px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; margin-left: 6px; }}
QMenu::indicator:checked {{ image: url({_icon_file('check', c['accent'])}); }}

QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c['hover']}; border-radius: 3px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: {c['muted']}; }}
QScrollBar:horizontal {{ height: 0; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; height: 0; width: 0; }}
"""
