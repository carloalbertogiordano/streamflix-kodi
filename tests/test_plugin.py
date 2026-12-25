"""Walks the menus with a fake Kodi and a fake backend. Run: python3 tests/test_plugin.py"""
import io
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock
from urllib.parse import parse_qsl, urlsplit

for name in ("xbmc", "xbmcaddon", "xbmcgui", "xbmcplugin", "xbmcvfs"):
    sys.modules[name] = MagicMock()
sys.path.insert(0, str(Path(__file__).parent.parent / "plugin.video.streamflix"))
import plugin

plugin.xbmc.getLanguage.return_value = "it"
plugin.xbmcvfs.translatePath.return_value = tempfile.mkdtemp()
SHOW = {"id": "a&b/1", "title": "Città", "type": "tv", "released": None, "seasons": [{"id": "s", "number": 1}]}
MOVIE = {"id": "m?1", "title": "Film", "type": "movie", "released": "1922-02-16", "runtime": 90, "rating": 7.5}
RESPONSES = {
    "providers": [{"name": "TMDB (ITA)", "language": "it", "movies": True, "tvShows": True, "logo": ""},
                  {"name": "Other", "language": "en", "movies": True, "tvShows": False, "logo": ""}],
    "home": [{"name": "", "items": [MOVIE, SHOW]}],
    "movies": [MOVIE], "tvshows": [], "tvshow": SHOW, "search": [MOVIE],
    "episodes": [{"id": "e&1", "number": 3, "title": None}],
    "stream": {"success": True, "manifestUrl": "/manifest.m3u8?token=x", "type": "hls", "subtitles": [{"url": "/segment?a"}]},
}
PLAYLISTS = {
    "/manifest.m3u8?token=x": '#EXTM3U\n#EXT-X-MEDIA:TYPE=SUBTITLES,NAME="Italian, CC",FORCED=YES,LANGUAGE="ita",URI="/sub?a=1,2"\n'
                              '#EXT-X-MEDIA:TYPE=SUBTITLES,NAME="Broken",LANGUAGE="eng",URI="/missing"\n#EXT-X-STREAM-INF:BANDWIDTH=1\n/v',
    "/sub?a=1,2": "#EXTM3U\n#EXTINF:9,\n/seg?1\n#EXT-X-ENDLIST", "/seg?1": "WEBVTT\n\n00:01.000 --> 00:02.000\nCiao",
}


def urlopen(url, timeout):
    path = url[len(plugin.BASE):]
    if path not in PLAYLISTS:
        raise OSError("404")
    return io.BytesIO(PLAYLISTS[path].encode())


plugin.urllib.request.urlopen = urlopen
plugin.xbmcgui.ListItem.side_effect = lambda *a, **k: MagicMock(**{"getPath.return_value": k.get("path")})
calls = []
plugin.api = lambda path, body=None, **p: calls.append((path, body or p)) or RESPONSES[path]


def visit(url):
    plugin.xbmcplugin.reset_mock()
    sys.argv = ["plugin://plugin.video.streamflix/", "1", "?" + urlsplit(url).query]
    plugin.main()
    return [c.args[1] for c in plugin.xbmcplugin.addDirectoryItem.call_args_list]


def find(urls, action):
    return next(u for u in urls if dict(parse_qsl(urlsplit(u).query))["action"] == action)


main_menu = visit("")
assert len(main_menu) == 2 and len(visit(main_menu[-1])) == 1
menu = visit(main_menu[0])
listing = visit(find(menu, "category"))
assert sum(c[0] == "home" for c in calls) == 1, "home must come from the cache"
assert len(visit(find(menu, "movies"))) == 2 and visit(find(menu, "tvshows")) == []

visit(find(listing, "play"))
assert calls[-1][1] == {"provider": "TMDB (ITA)", "itemId": "m?1", "type": "movie"}
visit(find(visit(find(visit(find(listing, "seasons")), "episodes")), "play"))
assert calls[-1][1] == {"provider": "TMDB (ITA)", "itemId": "a&b/1", "type": "tv",
                        "seasonNumber": 1, "episodeId": "e&1", "episodeNumber": 3}
assert plugin.xbmcplugin.setResolvedUrl.call_args.args[1] is True
subtitles = plugin.xbmcplugin.setResolvedUrl.call_args.args[2].setSubtitles.call_args.args[0]
assert [Path(s).name for s in subtitles] == ["segment?a", "01 Italian  CC.forced.ita.vtt"], subtitles
assert "Ciao" in Path(subtitles[1]).read_text()

RESPONSES["stream"] = {"success": False, "error": "no server"}
visit(find(listing, "play"))
assert plugin.xbmcplugin.setResolvedUrl.call_args.args[1] is False
print("ok")
