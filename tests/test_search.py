"""Run: python3 tests/test_search.py"""
import sys
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path
from unittest.mock import MagicMock

sys.dont_write_bytecode = True
for name in ("xbmc", "xbmcaddon", "xbmcgui", "xbmcvfs"):
    sys.modules[name] = MagicMock()
sys.modules["xbmcgui"].WindowXML = sys.modules["xbmcgui"].WindowXMLDialog = object
profile = tempfile.mkdtemp()
sys.modules["xbmcaddon"].Addon.return_value.getAddonInfo.side_effect = lambda name: name
sys.modules["xbmcvfs"].translatePath.side_effect = lambda name: profile if name == "profile" else str(
    Path(__file__).parent.parent / "plugin.video.streamflix")
sys.path.insert(0, str(Path(__file__).parent.parent / "plugin.video.streamflix"))
import app
import backend
from profiles import Profiles
from store import Store, movie

app.tr = lambda text: text
answers = {"A": [{"type": "movie", "id": "1", "title": "Film"}], "B": [], "C": backend.BackendError("down"),
           "D": [{"type": "tv", "id": "1", "title": "Serie"}, {"type": "tv", "id": "2", "title": "Serie 2"}]}


def api(path, provider, q=None, page=1, id=None):
    if path == "genre":
        return {"items": pages.get(page, [])}
    if path == "genres":
        return [{"id": "g", "name": "Horror"}]
    if isinstance(answers[provider], Exception):
        raise answers[provider]
    return answers[provider]


backend.api = api
window = app.App()
window.lock, window.closed = threading.RLock(), threading.Event()
window.store = Store(profile + "/test.db")
window.profiles = Profiles(profile)
window.provider, window.locked, window.skin, window.described = "A", False, "", None
window.providers = [dict(name=n, language=l, iptv=i, logo="") for n, l, i in (
    ("A", "it", False), ("B", "it", False), ("C", "it", False), ("D", "it", False), ("TV", "it", True), ("E", "en", False))]
window.pages, window.cards, properties = [], {}, defaultdict(str)
window.setProperty = properties.__setitem__
window.getProperty = properties.__getitem__
window.getFocusId = lambda: app.SIDEBAR
window.focus = lambda id: None
controls = defaultdict(MagicMock)
controls[app.SIDEBAR].size.return_value = 0
window.getControl = controls.__getitem__
informed = []
window.inform = informed.append
select = app.select = MagicMock()

select.return_value = 1
assert window.search_everywhere() == ["A", "B", "C", "D"], "same language, and no live TV"
listed, window.providers = window.providers, []
assert window.search_everywhere() == [], "the list of providers may not have loaded"
window.providers = listed
assert [app.year({"released": r}) for r in ("1922-03-04", "9", None)] == ["1922", "", ""]
select.return_value = 0
assert window.search_everywhere() == []
select.return_value = -1
assert window.search_everywhere() is None

window.providers, loaded = [], window.providers
assert window.search_everywhere() == []
window.providers = loaded

window.search_all("x", ["A", "B", "C", "D"])
deadline = time.time() + 5
while not informed and time.time() < deadline:
    time.sleep(0.01)
assert informed == ["No answer from: C"], "one that fails does not stop the others"
rows = {properties["row.%d" % i] for i in range(2)}
assert rows == {"A  •  1", "D  •  2"} and not properties["row.2"] and not properties["empty"]

card = next(c for cards in window.cards.values() for c in cards if c.provider == "D")
window.load = lambda work, done: None
window.open(card)
assert window.provider == "D" == window.store.pref("provider"), "opening a result moves to its provider"

informed.clear()
answers["D"] = answers["A"] = []
window.search_all("x", ["A", "D"])
while properties["empty"] != "No results" and time.time() < deadline:
    time.sleep(0.01)
assert properties["empty"] == "No results"

# Genres, and their next pages.
pages = {n: [{"type": "movie", "id": "%d-%d" % (n, i), "title": "T"} for i in range(20)] for n in (1, 2)}
window.load = lambda work, done: done(work())
select.return_value = 0
window.open_section("genres")
grid = controls[app.GRID]
grid.size.return_value, grid.getSelectedPosition.return_value = 20, 0
assert window.page["title"] == "Horror" and len(window.page["shows"]) == 20
window.load_more(app.GRID)
assert not window.page.get("loading"), "not before the end is near"
grid.getSelectedPosition.return_value = 19
window.load_more(app.SIDEBAR)
assert not window.page.get("loading"), "only from the grid"
for expected in (40, 40):
    window.load_more(app.GRID)
    while window.page.get("loading"):
        time.sleep(0.01)
    assert len(window.page["shows"]) == expected == len(window.cards[app.GRID])
assert window.page["more"] is None, "the pages are over"
grid.selectItem.assert_called_with(19)  # Adding items sends Kodi back to the first one.

window.search_all = lambda query, providers: searched.append((query, providers))
searched = []
window.provider = "A"
window.selected = lambda id: app.Card.of({"type": "movie", "id": "9", "title": "Film (2020) [HD]"})
select.side_effect = lambda heading, labels: labels.index("Search in the other providers")
window.options()
assert searched == [("Film", ["B", "C", "D"])]

# The home page: plots that the list leaves out, and nothing twice.
del window.selected
window.hero, window.learned, asked = 0, {}, []
films = [{"type": "movie", "id": str(i), "title": "Film %d" % i, "overview": None} for i in range(3)]
backend.show_details = lambda provider, show: asked.append(show["id"]) or {"overview": "Plot " + show["id"], "title": "Other"}
window.pages = [{"view": "home", "hero": films, "rows": []}]
for film in films[:2]:
    window.store.played("A", film, movie(film))
window.store.progress("A", films[0], movie(films[0]), 60, 600)
window.draw_home()
while properties["hero.plot"] != "Plot 0" or len(asked) < 2:
    time.sleep(0.01)
assert properties["hero.title"] == "Film 0" and sorted(asked) == ["0", "1"], "this one and the next"
window.show_hero(0)
assert len(asked) == 2, "asked only once"
assert [c.show["id"] for c in window.cards[app.FIRST_ROW]] == ["0"]
assert [c.show["id"] for c in window.cards[app.FIRST_ROW + 1]] == ["1"], "what is still to finish is not repeated"

window.skin, window.push = "light", lambda page, reset: pushed.append(page)
pushed = []
window.on_home([{"name": "", "items": films}, {"name": "Row", "items": films[1:]}])
assert pushed[0]["hero"] == [] and [(t, len(cards)) for t, cards in pushed[0]["rows"]] == [("Featured", 1), ("Row", 2)]
del window.push

# Cinema describes the selected title, and its picture only once the cursor rests.
window.skin, window.closed, window.player = "cinema", MagicMock(), MagicMock()
window.player.isPlaying.return_value = False
window.pages[0]["hero"] = []  # As on_home() leaves it.
window.draw_home()
assert properties["hero.title"] == ""
window.getFocusId = lambda: app.FIRST_ROW
controls[app.FIRST_ROW].getSelectedPosition.return_value = 0
seen = []
window.describe = lambda show, picture=True: seen.append((show["id"], picture))
window.closed.wait.side_effect = [False, False, False, True]
window.follow_focus()
assert seen == [("0", False), ("0", True)]
del window.describe
window.skin, window.closed, window.getFocusId = "", threading.Event(), lambda: app.SIDEBAR

# A profile with a PIN shows nothing before it.
window.fill_sidebar = window.draw = lambda: None
window.remember_focus = lambda: None
window.push = lambda page, reset=False: shown.append(page["view"])
backend.home = lambda provider: []
typed = []
app.xbmcgui.Dialog.return_value.numeric.side_effect = lambda *args: typed.pop(0)
window.profiles.create("Anna")
anna = window.profiles.all[1]
window.profiles.set_pin(anna, "1234")


def enter(*pins):
    typed[:] = pins
    shown.clear()
    window.switch_profile(anna["id"])
    return shown


shown = []
assert enter("1111") == enter("") == [] and window.profiles.active == "default", "a wrong PIN changes nothing"
assert enter("1234") == ["providers"] and window.profiles.active == anna["id"]
window.open_profile()  # As after a restart.
typed[:] = [""]
shown.clear()
window.enter()
for section in ("home", "settings", "favorites", "provider"):
    window.open_section(section)
assert set(shown) == {"profiles"} and window.locked
assert enter("1234") == ["providers"] and not window.locked

# The settings menu comes back after a change, with the cursor where it was, and closes with the rest.
window.locked, addon = False, app.xbmcaddon.Addon.return_value
values = {"autoplay": True, "recently_watched": True, "skip_intro": 1, "autoplay_buffer": 7}
addon.getSettingBool.side_effect = addon.getSettingInt.side_effect = values.get
addon.setSettingBool.side_effect = addon.setSettingInt.side_effect = values.__setitem__
menus, picks = [], [0, 1, 6, 2, 2, 4, 1]
select.side_effect = lambda heading, options, current=-1, position=None: menus.append((heading, options, current, position)) or picks.pop(0)
window.restore = lambda: None
closed = []
window.close = lambda: closed.append(True)
window.settings()
assert closed and window.changing_skin and app.skin_of(window.store) == "cinema", "another skin is another window"
window.store.set_pref("skin", "gone")
assert app.skin_of(window.store) == ""
assert values == {"autoplay": False, "recently_watched": True, "skip_intro": 2, "autoplay_buffer": 20}
assert menus[1][1][0] == ("Play the next episode automatically", "Off") and menus[1][3] == 0
assert menus[2][1:3] == (["1", "3", "5", "7", "10", "15", "20", "30"], 3)
print("ok")
