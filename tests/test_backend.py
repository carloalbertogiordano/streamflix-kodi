"""Run: python3 tests/test_backend.py"""
import http.client
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

# Kodi's Python has only ASCII file names where the system has no language set.
if "PYTHONCOERCECLOCALE" not in os.environ:
    ascii_only = dict(os.environ, LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0")
    subprocess.run([sys.executable, __file__], env=ascii_only, check=True)

sys.dont_write_bytecode = True
for name in ("xbmc", "xbmcaddon", "xbmcgui", "xbmcvfs"):
    sys.modules[name] = MagicMock()
profile = tempfile.mkdtemp()
sys.modules["xbmcaddon"].Addon.return_value.getAddonInfo.side_effect = lambda name: name
sys.modules["xbmcvfs"].translatePath.side_effect = lambda name: profile if name == "profile" else str(
    Path(__file__).parent.parent / "plugin.video.streamflix")
sys.path.insert(0, str(Path(__file__).parent.parent / "plugin.video.streamflix"))
import backend

real = backend.urllib.request.urlopen
backend.urllib.request.urlopen = MagicMock(side_effect=http.client.IncompleteRead(b""))
try:
    backend.api("search")
    raise AssertionError("must fail")
except backend.BackendError:  # Whoever is waiting for the answer handles this one only.
    pass
backend.urllib.request.urlopen = real

PLAYLISTS = {
    "/manifest.m3u8?token=x": '#EXTM3U\n#EXT-X-MEDIA:TYPE=SUBTITLES,NAME="Italian, CC",FORCED=YES,LANGUAGE="ita",URI="/sub?a=1,2"\n'
                              '#EXT-X-MEDIA:TYPE=SUBTITLES,NAME="Français",LANGUAGE="fra",URI="/sub?a=1,2"\n'
                              '#EXT-X-MEDIA:TYPE=SUBTITLES,NAME="Broken",LANGUAGE="eng",URI="/missing"\n#EXT-X-STREAM-INF:BANDWIDTH=1\n/v',
    "/sub?a=1,2": "#EXTM3U\n#EXTINF:9,\n/seg?1\n#EXT-X-ENDLIST", "/seg?1": "WEBVTT\n\n00:01.000 --> 00:02.000\nCiao",
}


def urlopen(url, timeout):
    path = url[len(backend.BASE):]
    if path not in PLAYLISTS:
        raise OSError("404")
    return io.BytesIO(PLAYLISTS[path].encode())


backend.urllib.request.urlopen = urlopen
SHOW = {"type": "tv", "id": "s"}
SEASONS = {1: [2, 1], 2: [], 3: [5, 4]}
calls = []


def api(path, body=None, **params):
    calls.append((path, body or params))
    if path == "episodes":
        return [{"id": "e%d" % n, "number": n} for n in SEASONS[params["seasonNumber"]]]
    return {"success": True, "manifestUrl": "/manifest.m3u8?token=x", "type": "hls", "subtitles": [{"url": "/segment?a"}]}


backend.api = api
after = lambda season, number: backend.next_episode("P", SHOW, [{"number": n} for n in SEASONS], season, number)
assert after(1, 1)[1]["id"] == "e2"
assert after(1, 2) == (3, {"id": "e4", "number": 4}), "must skip the empty season"
assert after(3, 5) is None

url, hls, subtitles = backend.resolve("P", SHOW, {"season": 1, "number": 2, "episode_id": "e2"})
assert calls[-1][1] == {"provider": "P", "itemId": "s", "type": "tv", "seasonNumber": 1, "episodeId": "e2", "episodeNumber": 2}
assert url == backend.BASE + "/manifest.m3u8?token=x" and hls
assert [Path(s).name for s in subtitles] == ["segment?a", "01 Italian  CC.forced.ita.vtt", "02 Français.fra.vtt"], subtitles
assert "Ciao" in Path(subtitles[1]).read_text()
again = backend.resolve("P", SHOW, {"season": 1, "number": 2, "episode_id": "e2"})[2]
assert Path(subtitles[1]).exists() and again[1] != subtitles[1], "preparing the next episode keeps the subtitles of this one"
os.utime(Path(subtitles[1]).parent, (0, 0))
backend.resolve("P", SHOW, {"season": 1, "number": 2, "episode_id": "e2"})
assert not Path(subtitles[1]).exists() and Path(again[1]).exists(), "old ones go away"

for link in ("https://www.youtube.com/watch?v=FC6jFoYm3xs", "https://youtu.be/FC6jFoYm3xs?t=1", "https://www.youtube.com/embed/FC6jFoYm3xs"):
    assert backend.youtube_id(link) == "FC6jFoYm3xs"
assert backend.youtube_id(None) is None and backend.youtube_id("https://example.com/a.mp4") is None

Path(backend.home_cache("P")).write_text("[]")
backend.api = lambda path, body: {"success": body.get("reset") or "." in body["url"]}
try:
    backend.set_address("P", "wrong")
    raise AssertionError("must refuse")
except backend.BackendError:
    assert Path(backend.home_cache("P")).exists()
backend.set_address("P", "example.org")
assert not Path(backend.home_cache("P")).exists(), "the old site's home page must not be shown again"
print("ok")
