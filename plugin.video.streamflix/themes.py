"""StreamFlix's color themes: background, highlight, text and secondary text. The skin reads them from Kodi's home window."""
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
    background, accent, text, secondary = THEMES.get(name, THEMES[DEFAULT])
    return {"streamflix.theme." + name: color for name, color in (
        ("background", background), ("shade", "B8" + background[2:]), ("accent", accent), ("text", text), ("secondary", secondary))}
