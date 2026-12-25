"""Run: python3 tests/test_service.py"""
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

sys.dont_write_bytecode = True
for name in ("xbmc", "xbmcaddon", "xbmcgui", "xbmcvfs"):
    sys.modules[name] = MagicMock()
sys.modules["xbmc"].Player = object
sys.modules["xbmcvfs"].translatePath.return_value = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).parent.parent / "plugin.video.streamflix"))
import backend
import service

SHOW = {"type": "tv", "id": "s", "title": "Serie", "poster": None, "banner": None}
backend.show_details = lambda provider, show: {"seasons": [{"number": 1}, {"number": 2}]}
backend.episodes = lambda provider, show, season: [{"id": "e%d%d" % (season, n), "number": n, "title": "T"} for n in (1, 2)]

player = service.Player()
player.isPlayingVideo = lambda: True
player.getPlayingFile = lambda: "url"
player.getTotalTime = lambda: 1000


def play(number, *positions, url="url"):
    video = {"season": 1, "number": number, "episode_id": "e1%d" % number, "title": "T"}
    playing = {"url": url, "provider": "P", "show": SHOW, "video": video}
    service.xbmcgui.Window.return_value.getProperty.return_value = json.dumps(playing)
    player.onAVStarted()
    for position in positions:
        player.getTime = lambda: position
        player.poll()
    player.onPlayBackStopped()
    player.queue_next()
    return [(v["season"], v["number"], v["position"]) for _, v in player.store.continue_watching("P")]


assert play(1, 500, url="another video") == [], "videos of other addons are not tracked"
assert play(1, 5) == [], "a few seconds do not count"
assert play(1, 300, 304) == [(1, 1, 304)], "stopping saves the exact position"
assert play(1, 950, 990) == [(1, 2, 0)], "a finished episode offers the next one"
assert play(2, 950) == [(2, 1, 0)], "and moves on to the next season"
print("ok")
