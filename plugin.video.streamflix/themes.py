"""StreamFlix's color themes: background, highlight, text and secondary text. The skin reads them from Kodi's home window."""
import json
import os
import re

import backend
from backend import tr

DEFAULT = "default"
THEMES = {
    DEFAULT: ("FF181818", "FFFFFFFF", "FFFFFFFF", "B3FFFFFF"),
    "Nero Amoled/Oled": ("FF000000", "FFFFFFFF", "FFFFFFFF", "FFBDBDBD"),
    "Sunset Cinema": ("FF201410", "FFF39A5B", "FFFFF0E5", "FFD7B7A4"),
    "Steel Blue": ("FF141C25", "FF7DB3E8", "FFEAF4FF", "FFADC5DA"),
    "Forest Night": ("FF101816", "FF65D7C2", "FFE6FFF8", "FFA8D1C7"),
    "Crimson Noir": ("FF1C1014", "FFD86A7A", "FFFFECEF", "FFD6B2BA"),
    "Midnight Violet": ("FF151523", "FFAFA3FF", "FFF1EEFF", "FFBFB9DD"),
    "Nord Frost": ("FF182029", "FF8ED0E8", "FFEAF7FD", "FFB1C9D6"),
    "Emerald Luxe": ("FF11201B", "FF7ED6A3", "FFEDF9F2", "FFB6D0C0"),
    "Retro Neon": ("FF16161D", "FF4DE0D7", "FFF4F7FF", "FFCFB7DA"),
}


def properties(name):
    background, accent, text, secondary = available().get(name, THEMES[DEFAULT])
    return {"streamflix.theme." + name: color for name, color in (
        ("background", background), ("shade", "B8" + background[2:]), ("accent", accent), ("text", text), ("secondary", secondary))}


# Themes that users install. The file is described in THEMES.md.

COLORS = "background", "accent", "text", "secondary"
LARGEST_FILE = 65536


def path():
    return os.path.join(backend.PROFILE, "themes.json")


def check(theme):
    """(name, colors) of a theme file's content. BackendError says what to correct."""
    if not isinstance(theme, dict):
        raise backend.BackendError(tr("This is not a theme file"))
    name = str(theme.get("name") or "").strip()
    if not re.fullmatch(r"[^\[\]\x00-\x1f]{1,30}", name):  # Kodi reads [B] and the like as formatting.
        raise backend.BackendError(tr("The name of the theme must have 1 to 30 characters, without square brackets"))
    if name.casefold() in [n.casefold() for n in (*THEMES, tr("Default"))]:
        raise backend.BackendError(tr("StreamFlix already has a theme with this name"))
    for key in COLORS:
        if not re.fullmatch("#[0-9a-fA-F]{6}", str(theme.get(key))):
            raise backend.BackendError(tr("%s must be a color like #1E88E5") % key)
    return name, tuple("FF" + theme[key][1:].upper() for key in COLORS)


def installed():
    try:
        with open(path(), encoding="utf-8") as file:
            return dict(check(theme) for theme in json.load(file))
    except (OSError, ValueError, TypeError, backend.BackendError):  # None yet, or damaged.
        return {}


def available():
    return {**THEMES, **installed()}


def save(themes):
    with open(path() + ".tmp", "w", encoding="utf-8") as file:
        json.dump([dict(zip(("name",) + COLORS, [name] + ["#" + color[2:] for color in colors])) for name, colors in themes.items()], file)
    os.replace(path() + ".tmp", path())


def install(data):
    """Adds the theme in the bytes of a file, in place of one with the same name. Returns its name."""
    try:
        theme = json.loads(bytes(data).decode("utf-8-sig"))  # Notepad may add a mark at the start.
    except (ValueError, RecursionError):
        raise backend.BackendError(tr("This is not a theme file"))
    name, colors = check(theme)
    save({**installed(), name: colors})
    return name


def remove(name):
    """Profiles that use it go back to the default colors."""
    save({n: colors for n, colors in installed().items() if n != name})
