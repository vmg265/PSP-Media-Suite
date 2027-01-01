"""Colours, fonts and the style sheet.

The background is the colour the PSP wears each month, or one you pick. The
accent, which marks whatever is active or comes next, is a light tint of it.
"""

import datetime
import os
import tempfile

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase

from core.config import get_resource_path
from ui import icons

INK = "#14120b"

# January to December, as on the console: (name, hue, saturation)
COLOURS = {
    "silver": ("Silver", 212, 0.16),
    "yellow": ("Yellow", 46, 0.90),
    "lime": ("Lime", 84, 0.62),
    "pink": ("Pink", 338, 0.62),
    "green": ("Green", 146, 0.62),
    "lavender": ("Lavender", 262, 0.44),
    "turquoise": ("Turquoise", 180, 0.72),
    "blue": ("Blue", 214, 0.76),
    "purple": ("Purple", 288, 0.52),
    "gold": ("Gold", 34, 0.90),
    "bronze": ("Bronze", 20, 0.56),
    "red": ("Red", 354, 0.72),
}


def mix(a, b, amount):
    """Blend two colours; amount 0 gives a, 1 gives b."""
    a, b = QColor(a), QColor(b)
    parts = [round(x + (y - x) * amount) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])]
    return QColor(*parts).name()


def luminance(color):
    def linear(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b, _ = QColor(color).getRgbF()
    return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def ink_on(color):
    """Dark or white text, whichever reads better on the colour."""
    return INK if contrast(color, INK) > contrast(color, "#ffffff") else "#ffffff"


def _shade(hue, saturation, wanted):
    """The colour of this hue with a given brightness to the eye.

    Yellow and blue of equal lightness look nothing alike, so white text would be
    readable on one and lost on the other. Matching luminance keeps every month legible.
    """
    low, high = 0.0, 1.0
    for _ in range(18):
        middle = (low + high) / 2
        if luminance(QColor.fromHslF((hue % 360) / 360, saturation, middle)) < wanted:
            low = middle
        else:
            high = middle
    return QColor.fromHslF((hue % 360) / 360, saturation, low).name()


def ground_colors(name):
    """(bright, middle, deep) for the background: the hue turns slightly as it darkens."""
    _, hue, saturation = COLOURS[name]
    return (_shade(hue + 8, saturation, 0.125), _shade(hue - 6, saturation, 0.062), _shade(hue - 18, saturation * 0.9, 0.016))


def accent_colors(name):
    """(normal, hovered) accent for a background: its own hue, light enough to stand out on it."""
    _, hue, saturation = COLOURS[name]
    saturation = 0.38 + 0.3 * saturation  # never so grey that it looks like plain text, never neon
    return _shade(hue, saturation, 0.6), _shade(hue, saturation, 0.74)


class _Theme(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.colors = {}
        self.apply("month", notify=False)

    def __getattr__(self, name):
        try:
            return self.__dict__["colors"][name]
        except KeyError:
            raise AttributeError(name) from None

    def apply(self, colour, notify=True):
        """Wear one of COLOURS; anything else means the colour of the month."""
        if colour not in COLOURS:
            colour = list(COLOURS)[datetime.date.today().month - 1]
        bright, middle, deep = ground_colors(colour)
        self.ground = mix(bright, middle, 0.5), middle, mix(middle, deep, 0.5)
        accent, accent_hover = accent_colors(colour)
        dock = mix(deep, "#000000", 0.25)

        def lift(amount):
            return mix(middle, "#ffffff", amount)
        c = {
            "bg": middle, "surface": lift(0.09), "raised": lift(0.13), "hover": lift(0.2), "line": lift(0.2),
            "text": "#ffffff", "muted": lift(0.84), "good": "#c3f7cf", "bad": "#ffcabf",
            "accent": accent, "accent_hover": accent_hover, "accent_soft": lift(0.24), "on_accent": dock, "focus": "#ffffff",
            "dock": dock,
        }
        c["dock_muted"] = mix(c["dock"], "#ffffff", 0.7)
        c["dock_raised"] = mix(c["dock"], "#ffffff", 0.14)
        self.colors = c
        if notify:
            self.changed.emit()


theme = _Theme()

# M PLUS 1 stands in for the Japanese the other two do not have.
TEXT_FONTS = ["Figtree", "M PLUS 1"]
DISPLAY_FONTS = ["Barlow Condensed", "M PLUS 1"]


def load_fonts():
    """Register the bundled fonts and return the app font."""
    folder = get_resource_path(os.path.join("assets", "fonts"))
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if name.endswith((".otf", ".ttf")):
            QFontDatabase.addApplicationFont(os.path.join(folder, name))
    return font()


def font(size=14, weight=500, display=False):
    f = QFont()
    f.setFamilies(DISPLAY_FONTS if display else TEXT_FONTS)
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
QWidget {{ color: {c['text']}; font-size: 14px; }}
QDialog {{ background: {c['bg']}; }}
#page {{ background: transparent; }}
#transfers {{ background: {c['surface']}; border-radius: 14px; }}
#dock {{ background: {c['dock']}; }}
#dock QLabel {{ color: #ffffff; }}
#dock #small, #dock #muted {{ color: {c['dock_muted']}; }}
#dock #bad {{ color: #ffb3a7; }}
#dock QPushButton {{ color: #ffffff; background: {c['dock_raised']}; }}
#dock QPushButton:hover {{ background: {mix(c['dock'], '#ffffff', 0.24)}; }}
#dock QPushButton#quiet, #dock QPushButton#icononly {{ background: transparent; }}
#dock QPushButton#quiet:hover, #dock QPushButton#icononly:hover, #dock QPushButton#queued:hover {{ background: {c['dock_raised']}; }}
#dock QPushButton#queued {{ background: transparent; border-radius: 10px; padding: 0; }}
#dock QPushButton:focus {{ border-color: #ffffff; }}
#dock QPushButton:disabled {{ color: {mix(c['dock'], '#ffffff', 0.45)}; }}
#dock QPushButton#primary {{ background: {c['accent']}; color: {c['on_accent']}; font-size: 16px; border-radius: 22px; padding: 0 20px; }}
#dock QPushButton#primary:hover {{ background: {c['accent_hover']}; }}
#dock QPushButton#primary:disabled {{ background: {c['dock_raised']}; color: {c['dock_muted']}; }}
#dock QProgressBar {{ background: {mix(c['dock'], '#ffffff', 0.22)}; }}
#device {{ background: {c['dock_raised']}; border-radius: 12px; }}
QPushButton#cross {{ background: transparent; border: 2px solid transparent; border-radius: 12px; color: rgba(255,255,255,0.8);
    font-size: 13px; font-weight: 500; padding: 0; }}
QPushButton#cross:hover {{ color: #ffffff; background: rgba(255,255,255,0.12); }}
QPushButton#cross:checked {{ color: #ffffff; font-size: 15px; font-weight: 700; }}
QPushButton#cross:focus {{ border-color: rgba(255,255,255,0.75); }}
#card {{ background: {c['surface']}; border-radius: 12px; }}
#title {{ font-family: "Barlow Condensed", "M PLUS 1"; font-size: 38px; font-weight: 700; }}
#heading {{ font-size: 17px; font-weight: 700; }}
#strong {{ font-weight: 600; }}
#muted {{ color: {c['muted']}; }}
#small {{ color: {c['muted']}; font-size: 13px; }}
#good {{ color: {c['good']}; font-size: 13px; font-weight: 600; }}
#bad {{ color: {c['bad']}; font-size: 13px; }}
#address {{ font-family: "Barlow Condensed"; font-size: 46px; font-weight: 700; color: {c['accent']}; }}
QToolTip {{ background: {c['raised']}; color: {c['text']}; border: 1px solid {c['line']}; padding: 5px 8px; }}

QPushButton {{ background: {c['raised']}; border: 2px solid transparent; border-radius: 10px; padding: 8px 14px; font-weight: 600; }}
QPushButton:hover {{ background: {c['hover']}; }}
QPushButton:pressed {{ background: {c['line']}; }}
QPushButton:focus {{ border-color: {c['focus']}; }}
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
QPushButton#segment {{ background: transparent; border-radius: 6px; padding: 6px 14px; color: {c['muted']}; }}
QPushButton#segment:hover {{ color: {c['text']}; }}
QPushButton#segment:checked {{ background: {c['accent']}; color: {c['on_accent']}; font-weight: 700; }}
#segments {{ background: {c['raised']}; border-radius: 8px; }}
QPushButton#chip {{ background: {c['surface']}; border-radius: 17px; padding: 7px 15px; }}
QPushButton#chip:hover {{ background: {c['raised']}; }}

QLineEdit, QComboBox, QSpinBox {{ background: {c['raised']}; border: 1px solid transparent; border-radius: 8px; padding: 8px 10px;
    selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; }}
QLineEdit {{ placeholder-text-color: {c['muted']}; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {c['focus']}; }}
QLineEdit#big {{ font-size: 17px; padding: 12px 16px; border-radius: 12px; }}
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
