"""Run: python3 tests/test_themes.py   Checks the installed themes, and those in themes/."""
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

sys.dont_write_bytecode = True
for name in ("xbmc", "xbmcaddon", "xbmcgui", "xbmcvfs"):
    sys.modules[name] = MagicMock()
ROOT = Path(__file__).parent.parent
profile = Path(tempfile.mkdtemp())
sys.modules["xbmcaddon"].Addon.return_value.getAddonInfo.side_effect = lambda name: name
sys.modules["xbmcaddon"].Addon.return_value.getLocalizedString.return_value = ""
sys.modules["xbmcvfs"].translatePath.side_effect = lambda name: str(profile if name == "profile" else ROOT / "plugin.video.streamflix")
sys.path.insert(0, str(ROOT / "plugin.video.streamflix"))
import backend
import themes

for file in (ROOT / "themes").iterdir():
    themes.install(file.read_bytes())
example = (ROOT / "themes/ocean-night.json").read_text()
assert example in (ROOT / "THEMES.md").read_text(), "the guide shows the same file"
colors = themes.properties("Ocean Night")
assert colors["streamflix.theme.background"] == "FF0B1B2B" and colors["streamflix.theme.shade"] == "B80B1B2B"

theme = json.loads(example)
themes.install(b"\xef\xbb\xbf" + json.dumps(dict(theme, name=" Città ", accent="#abcdef")).encode())
assert themes.available()["Città"][1] == "FFABCDEF"
themes.install(json.dumps(dict(theme, accent="#000000")).encode())
assert themes.installed()["Ocean Night"][1] == "FF000000" and len(themes.installed()) == 2, "the same name replaces it"

before = themes.installed()
for bad, message in (
        (b"", "not a theme"), (b"\xff\xd8\xff", "not a theme"), (b"[" * 60000, "not a theme"), (b"[]", "not a theme"), (example[:40].encode(), "not a theme"),
        ({"name": ""}, "name"), ({"name": "x" * 31}, "name"), ({"name": "[B]x"}, "name"), ({"name": "a\nb"}, "name"),
        ({"name": "nord frost"}, "already"), ({"name": "Default"}, "already"),
        ({"text": "white"}, "text must"), ({"accent": None}, "accent must"), ({"accent": "#FFFFFF\n"}, "accent must"), ({"secondary": 5}, "secondary must")):
    try:
        themes.install(bad if isinstance(bad, bytes) else json.dumps(dict(theme, **bad)).encode())
    except backend.BackendError as e:
        assert message in str(e), (bad, e)
    else:
        raise AssertionError("must refuse %s" % bad)
assert themes.installed() == before

themes.remove("Ocean Night")
assert list(themes.installed()) == ["Città"] and themes.properties("Ocean Night") == themes.properties("default")
for damaged in ("{", "5", '[{"name": "x"}]'):
    (profile / "themes.json").write_text(damaged)
    assert themes.available() == themes.THEMES
print("ok")
