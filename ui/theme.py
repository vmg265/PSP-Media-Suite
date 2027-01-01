"""Colours, fonts and the style sheet.

One flat pastel fills the window: the colour the PSP wears each month, or one you
pick. Text and every other colour are darker steps of it, so they always match.
"""

import datetime
import os
import re
import tempfile

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase

from core.config import get_resource_path
from ui import icons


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


def _shade(hue, saturation, wanted):
    """The colour of this hue with a given brightness to the eye.

    Yellow and blue of equal lightness look nothing alike, so the same text would be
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
    """(ground, deep, deeper) pastels: the window, what sits on it, and that under the pointer."""
    _, hue, saturation = COLOURS[name]
    saturation = 0.34 + 0.24 * saturation
    return _shade(hue, saturation, 0.8), _shade(hue, saturation, 0.66), _shade(hue, saturation, 0.55)


def ink_colors(name):
    """(text, muted): nearly black, and a softer step for what matters less."""
    _, hue, saturation = COLOURS[name]
    return _shade(hue, saturation * 0.8, 0.012), _shade(hue, saturation * 0.7, 0.05)


def accent_colors(name):
    """(normal, hovered) accent: the background's own hue at full strength."""
    _, hue, saturation = COLOURS[name]
    saturation = max(0.35, saturation)
    return _shade(hue, saturation, 0.085), _shade(hue, saturation, 0.05)


class _Theme(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.colors = {}
        self.scale = 1.0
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
        ground, deep, deeper = ground_colors(colour)
        text, muted = ink_colors(colour)
        accent, accent_hover = accent_colors(colour)
        c = {
            "bg": ground, "deep": deep, "deeper": deeper, "text": text, "muted": muted,
            "faint": mix(text, deep, 0.5),  # for what cannot be used right now
            "panel": mix(ground, "#ffffff", 0.75),  # menus and messages, which float above the rest
            "good": "#0d5226", "bad": "#96140d",
            "accent": accent, "accent_hover": accent_hover, "on_accent": "#ffffff", "focus": text,
        }
        self.colors = c
        if notify:
            self.changed.emit()

    def set_scale(self, scale):
        """How much larger than written everything is drawn. See ui.scale."""
        if scale != self.scale:
            self.scale = scale
            self.changed.emit()


theme = _Theme()


def px(size):
    """A size in the code as pixels on this screen."""
    return round(size * theme.scale)


# M PLUS 1 stands in for the Japanese the other two do not have.
TEXT_FONTS = ["Google Sans Flex", "M PLUS 1"]
DISPLAY_FONTS = ["Google Sans Flex Condensed", "M PLUS 1"]


def load_fonts():
    """Register the bundled fonts and return the app font."""
    folder = get_resource_path(os.path.join("assets", "fonts"))
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if name.endswith((".otf", ".ttf")):
            QFontDatabase.addApplicationFont(os.path.join(folder, name))
    return font()


def font(size=15, weight=500, display=False):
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


def _pill(height, side):
    """A fully rounded button. Qt ignores a radius over half the height, so the height is fixed.

    PX marks sizes that are final; stylesheet() scales the others.
    """
    height = px(height)
    inner = height - 4  # the border that shows focus
    return (f"min-height: {inner}PX; max-height: {inner}PX; border: 2PX solid transparent; "
            f"border-radius: {height // 2}PX; padding: 0 {side}px;")


def stylesheet():
    c = theme.colors
    sheet = f"""
* {{ outline: none; }}
QWidget {{ color: {c['text']}; font-size: 15px; }}
#root, QDialog {{ background: {c['bg']}; }}
#page, #side {{ background: transparent; }}
#card {{ background: {c['deep']}; border-radius: 14px; }}
#toast {{ background: {c['panel']}; border-radius: 14px; }}
#lead {{ font-size: 18px; }}
#heading {{ font-size: 20px; font-weight: 700; }}
#name {{ font-size: 26px; font-weight: 700; }}
#strong {{ font-size: 18px; font-weight: 600; }}
#muted, #small {{ color: {c['muted']}; }}
#small {{ font-size: 14px; }}
#good {{ color: {c['good']}; font-weight: 600; }}
#bad {{ color: {c['bad']}; font-size: 14px; }}
#address {{ font-family: "Google Sans Flex Condensed"; font-size: 46px; font-weight: 700; }}
QToolTip {{ background: {c['panel']}; color: {c['text']}; border: none; padding: 6px 9px; }}

QPushButton {{ {_pill(40, 18)} background: {c['deep']}; font-weight: 600; }}
QPushButton:hover {{ background: {c['deeper']}; }}
QPushButton:focus {{ border-color: {c['focus']}; }}
QPushButton:disabled {{ color: {c['faint']}; }}
QPushButton#primary {{ background: {c['accent']}; color: {c['on_accent']}; font-weight: 700; }}
QPushButton#primary:hover {{ background: {c['accent_hover']}; }}
QPushButton#primary:disabled {{ background: {c['deep']}; color: {c['faint']}; }}
QPushButton#danger {{ background: #b3161f; color: #ffffff; font-weight: 700; }}
QPushButton#danger:hover {{ background: #8f0f17; }}
QPushButton#white {{ background: #ffffff; }}
QPushButton#white:hover {{ background: {c['accent']}; color: {c['on_accent']}; }}
QPushButton#white:disabled {{ background: {c['deep']}; color: {c['muted']}; }}
QPushButton#link {{ {_pill(36, 0)} background: transparent; text-align: left; }}
QPushButton#link:hover {{ text-decoration: underline; }}
QPushButton#icononly {{ {_pill(40, 0)} min-width: {px(40) - 4}PX; max-width: {px(40) - 4}PX; background: transparent; }}
QPushButton#icononly:hover {{ background: {c['deep']}; }}
QPushButton#insearch {{ {_pill(42, 0)} min-width: {px(42) - 4}PX; max-width: {px(42) - 4}PX; background: transparent; }}
QPushButton#insearch:hover {{ background: {c['bg']}; }}
QPushButton::menu-indicator {{ image: none; width: 0; }}
QPushButton#nav {{ {_pill(44, 19)} background: transparent; font-size: 19px; }}
QPushButton#nav:hover {{ background: {c['deep']}; }}
QPushButton#nav:checked {{ background: {c['accent']}; color: {c['on_accent']}; }}
QPushButton#nav:focus {{ border-color: {c['focus']}; }}
QPushButton#segment {{ {_pill(36, 16)} background: transparent; }}
QPushButton#segment:checked {{ background: {c['accent']}; color: {c['on_accent']}; }}
#segments {{ background: {c['deep']}; border-radius: {px(36) // 2 + px(3)}PX; }}
#card QPushButton, #card QComboBox, #card #segments {{ background: {c['bg']}; }}
#card QPushButton:hover, #card QComboBox:hover {{ background: {c['deeper']}; }}
#card QPushButton:disabled {{ background: {c['deep']}; color: {c['faint']}; }}
#card QPushButton#primary {{ background: {c['accent']}; }}
#card QPushButton#primary:hover {{ background: {c['accent_hover']}; }}
#card QPushButton#segment, #card QPushButton#link {{ background: transparent; }}
#card QPushButton#segment:checked {{ background: {c['accent']}; }}

#dock {{ background: {c['deep']}; }}
#dock #muted {{ font-size: 16px; }}
#dock QPushButton#link {{ font-size: 16px; }}
#dock QPushButton#device {{ {_pill(40, 0)} background: transparent; font-size: 20px; font-weight: 700; }}
#dock QPushButton#device:hover {{ text-decoration: underline; }}
#dock QPushButton#device:disabled {{ color: {c['text']}; }}
#dock QPushButton#primary {{ {_pill(54, 28)} font-size: 21px; }}
#dock QPushButton#primary:disabled {{ background: {c['bg']}; color: {c['faint']}; }}

QLineEdit, QComboBox {{ {_pill(40, 16)} background: {c['deep']};
    selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; }}
QLineEdit {{ placeholder-text-color: {c['muted']}; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {c['focus']}; }}
QLineEdit#search {{ {_pill(60, 24)} background: #ffffff; placeholder-text-color: {c['muted']};
    font-size: 21px; font-weight: 600; }}
QLineEdit#search:focus {{ border-color: {c['accent']}; }}
QComboBox {{ padding-right: 28px; }}
QComboBox::drop-down {{ border: none; width: 32px; }}
QComboBox::down-arrow {{ image: url({_icon_file('chevron-down', c['text'])}); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: none; padding: 6px;
    selection-background-color: {c['deep']}; selection-color: {c['text']}; }}

QCheckBox {{ spacing: 11px; padding: 5px 0; }}
QCheckBox::indicator, QListView::indicator {{ width: 18px; height: 18px; border: 2px solid {c['text']}; border-radius: 4px; background: transparent; }}
QCheckBox::indicator:checked, QListView::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']};
    image: url({_icon_file('check', c['on_accent'])}); }}
QCheckBox::indicator:focus {{ border-color: {c['accent']}; }}

QProgressBar {{ background: {c['deep']}; border: none; max-height: 6px; min-height: 6px; }}
QProgressBar::chunk {{ background: {c['accent']}; }}
QSlider {{ min-height: 24px; }}
QSlider::groove:horizontal {{ background: {c['deep']}; height: 6px; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {c['accent']}; width: 18px; margin: -6px 0; border-radius: {px(18) // 2}PX; }}

QListView, QPlainTextEdit, QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QListView#plain::item {{ padding: 9px 12px; border-radius: 8px; }}
QListView#plain::item:hover, QListView#plain::item:selected {{ background: {c['deep']}; color: {c['text']}; }}
QPlainTextEdit {{ background: {c['deep']}; border-radius: 14px; padding: 12px; }}

QMenu {{ background: {c['panel']}; border: none; padding: 8px; }}
QMenu::item {{ padding: 9px 24px 9px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: {c['deep']}; }}
QMenu::item:disabled {{ color: {c['faint']}; }}
QMenu::separator {{ height: 1px; background: {c['deep']}; margin: 6px 10px; }}
QMenu::indicator {{ width: 14px; height: 14px; margin-left: 8px; }}
QMenu::indicator:checked {{ image: url({_icon_file('check', c['accent'])}); }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px 0 2px 2px; }}
QScrollBar::handle:vertical {{ background: {c['deep']}; border-radius: 4px; min-height: 40px; }}
QScrollBar::handle:vertical:hover {{ background: {c['deeper']}; }}
QScrollBar:horizontal {{ height: 0; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; height: 0; width: 0; }}
"""
    return re.sub(r"(\d+)px", lambda size: f"{px(int(size[1]))}px", sheet).replace("PX", "px")
