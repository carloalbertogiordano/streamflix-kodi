"""Kodi menus and playback on top of the local StreamFlix backend."""
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qsl, quote, urlencode, urljoin

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

PORT = 38917
BASE = "http://127.0.0.1:%d" % PORT
HOME_CACHE_SECONDS = 1800


class BackendError(Exception):
    pass


def api(path, body=None, **params):
    url = "%s/api/%s?%s" % (BASE, path, urlencode(params))
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data, {"Content-Type": "application/json"})
    monitor = xbmc.Monitor()
    deadline = time.time() + 30
    while True:
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as e:
            try:
                message = json.load(e).get("error")
            except ValueError:
                message = None
            raise BackendError(message or str(e))
        except urllib.error.URLError as e:
            # Right after Kodi starts the backend is still booting.
            refused = isinstance(e.reason, ConnectionRefusedError)
            if not refused or time.time() > deadline or monitor.waitForAbort(0.5):
                raise BackendError("Backend non raggiungibile: %s" % e.reason)
        except (OSError, ValueError) as e:
            raise BackendError(str(e))


def home(provider):
    """Cached, because opening a category would otherwise download the whole home again."""
    folder = xbmcvfs.translatePath(xbmcaddon.Addon().getAddonInfo("profile"))
    path = os.path.join(folder, "home-%s.json" % quote(provider, safe=""))
    try:
        if time.time() - os.path.getmtime(path) < HOME_CACHE_SECONDS:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass
    categories = api("home", provider=provider)
    if categories:
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(categories, f)
    return categories


def link(**params):
    return sys.argv[0] + "?" + urlencode({k: v for k, v in params.items() if v is not None})


def image(url):
    # Through the backend: some hosts need a referer or are blocked by the ISP's DNS.
    return BASE + "/image?" + urlencode({"url": url}) if url else ""


def add(label, folder=True, art=None, info=None, **params):
    item = xbmcgui.ListItem(label, offscreen=True)
    if art:
        item.setArt(art)
    if info:
        tag = item.getVideoInfoTag()
        for setter, value in info.items():
            if value is not None:
                getattr(tag, setter)(value)
    if not folder:
        item.setProperty("IsPlayable", "true")
    xbmcplugin.addDirectoryItem(int(sys.argv[1]), link(**params), item, folder)


def end(content="files"):
    xbmcplugin.setContent(int(sys.argv[1]), content)
    xbmcplugin.endOfDirectory(int(sys.argv[1]))


def add_shows(provider, shows):
    for show in shows:
        movie = show["type"] == "movie"
        poster = image(show.get("poster") or show.get("banner"))
        year = (show.get("released") or "")[:4]
        add(
            show["title"], folder=not movie,
            art={"poster": poster, "thumb": poster, "fanart": image(show.get("banner"))},
            info={
                "setMediaType": "movie" if movie else "tvshow",
                "setTitle": show["title"],
                "setPlot": show.get("overview"),
                "setYear": int(year) if year.isdigit() else None,
                "setRating": show.get("rating"),
                "setDuration": show["runtime"] * 60 if show.get("runtime") else None,
            },
            action="play" if movie else "seasons", provider=provider, id=show["id"],
        )


def root(other=None):
    language = xbmc.getLanguage(xbmc.ISO_639_1)
    providers = api("providers")
    mine = [p for p in providers if p["language"] == language]
    rest = [p for p in providers if p["language"] != language]
    for p in rest if other or not mine else mine:
        label = p["name"] if p["language"] == language else "%s [%s]" % (p["name"], p["language"])
        add(label, art={"icon": p["logo"], "thumb": p["logo"]}, action="provider", provider=p["name"])
    if mine and not other:
        add("Altre lingue", action="root", other=1)
    end()


def provider(provider):
    support = next((p for p in api("providers") if p["name"] == provider), {})
    add("Cerca", action="search", provider=provider)
    if support.get("movies"):
        add("Film", action="movies", provider=provider)
    if support.get("tvShows"):
        add("Serie TV", action="tvshows", provider=provider)
    try:
        categories = home(provider)
    except BackendError as e:
        # Search can still work when the home page is broken.
        notify(e)
        categories = []
    for index, category in enumerate(categories):
        add(category["name"] or "In evidenza", action="category", provider=provider, index=index)
    end()


def category(provider, index):
    categories = home(provider)
    if int(index) < len(categories):
        add_shows(provider, categories[int(index)]["items"])
    end("videos")


def search(provider, q=None):
    if q is None:
        q = xbmcgui.Dialog().input("Cerca")
        xbmcplugin.endOfDirectory(int(sys.argv[1]), succeeded=False)
        if q:
            # A URL of its own, so going back to the results does not ask again.
            xbmc.executebuiltin('Container.Update("%s")' % link(action="search", provider=provider, q=q))
        return
    add_shows(provider, api("search", provider=provider, q=q))
    end("videos")


def paged(path, provider, page):
    shows = api(path, provider=provider, page=page)
    add_shows(provider, shows)
    if shows:
        add("Pagina successiva", action=path, provider=provider, page=int(page) + 1)
    end("videos")


def movies(provider, page=1):
    paged("movies", provider, page)


def tvshows(provider, page=1):
    paged("tvshows", provider, page)


def seasons(provider, id):
    show = api("tvshow", provider=provider, id=id)
    poster = image(show.get("poster"))
    for season in show["seasons"]:
        title = season.get("title") or "Stagione %d" % season["number"]
        add(
            title, art={"poster": poster, "thumb": poster, "fanart": image(show.get("banner"))},
            info={"setMediaType": "season", "setTitle": title, "setPlot": show.get("overview"),
                  "setSeason": season["number"], "setTvShowTitle": show["title"]},
            action="episodes", provider=provider, id=id, season=season["number"], show=show["title"],
        )
    end("seasons")


def episodes(provider, id, season, show):
    for episode in api("episodes", provider=provider, tvId=id, seasonNumber=season):
        title = episode.get("title") or ""
        if title in ("", str(episode["number"])):
            title = "Episodio %d" % episode["number"]
        add(
            "%d. %s" % (episode["number"], title), folder=False, art={"thumb": image(episode.get("poster"))},
            info={"setMediaType": "episode", "setTitle": title, "setPlot": episode.get("overview"),
                  "setSeason": int(season), "setEpisode": episode["number"], "setTvShowTitle": show},
            action="play", provider=provider, id=id, season=season,
            episode=episode["id"], number=episode["number"],
        )
    end("episodes")


def playlist_subtitles(master):
    """Saves the subtitle tracks of an HLS playlist as files: Kodi's HLS player ignores them.
    inputstream.adaptive lists them, but did not draw them and once went silent after a language switch."""
    folder = os.path.join(xbmcvfs.translatePath(xbmcaddon.Addon().getAddonInfo("profile")), "subtitles")
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)

    def fetch(url):
        with urllib.request.urlopen(urljoin(master, url), timeout=10) as response:
            return response.read().decode("utf-8", "replace")

    def save(track):
        index, attributes = track
        try:
            playlist = fetch(attributes["URI"])
            parts = [fetch(l) for l in playlist.splitlines() if l.strip() and not l.startswith("#")]
        except (OSError, ValueError) as e:
            xbmc.log("StreamFlix: subtitle skipped: %s" % e, xbmc.LOGWARNING)
            return None
        name = re.sub(r"[^\w -]", " ", attributes.get("NAME", "")).strip() or "Sub"
        forced = ".forced" if attributes.get("FORCED") == "YES" else ""
        # Kodi reads the track name, flags and language from the file name.
        path = os.path.join(folder, "%02d %s%s.%s.vtt" % (index, name, forced, attributes.get("LANGUAGE", "und")))
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n\n".join(parts))
        return path

    try:
        lines = fetch(master).splitlines()
    except (OSError, ValueError):
        return []
    tracks = [
        {k: v.strip('"') for k, v in re.findall(r'([A-Z-]+)=("[^"]*"|[^,]*)', line)}
        for line in lines if line.startswith("#EXT-X-MEDIA:") and "TYPE=SUBTITLES" in line
    ]
    with ThreadPoolExecutor(8) as pool:
        return [p for p in pool.map(save, enumerate((t for t in tracks if "URI" in t), 1)) if p]


def play(provider, id, season=None, episode=None, number=None):
    body = {"provider": provider, "itemId": id, "type": "movie"}
    if episode is not None:
        body.update(type="tv", seasonNumber=int(season), episodeId=episode, episodeNumber=int(number))
    stream = api("stream", body)
    if not stream["success"]:
        raise BackendError(stream.get("error") or "Nessun server disponibile")

    def absolute(url):
        return BASE + url if url.startswith("/") else url

    item = xbmcgui.ListItem(path=absolute(stream["manifestUrl"]), offscreen=True)
    if stream["type"] == "hls":
        item.setMimeType("application/vnd.apple.mpegurl")
        item.setContentLookup(False)
    subtitles = [absolute(s["url"]) for s in stream["subtitles"]]
    if stream["type"] == "hls":
        subtitles += playlist_subtitles(item.getPath())
    item.setSubtitles(subtitles)
    xbmcplugin.setResolvedUrl(int(sys.argv[1]), True, item)


def notify(error):
    xbmc.log("StreamFlix: %s" % error, xbmc.LOGERROR)
    xbmcgui.Dialog().notification("StreamFlix", str(error), xbmcgui.NOTIFICATION_ERROR)


ACTIONS = {f.__name__: f for f in (root, provider, category, search, movies, tvshows, seasons, episodes, play)}


def main():
    params = dict(parse_qsl(sys.argv[2].lstrip("?")))
    action = params.pop("action", "root")
    try:
        ACTIONS[action](**params)
    except BackendError as e:
        notify(e)
        if action == "play":
            xbmcplugin.setResolvedUrl(int(sys.argv[1]), False, xbmcgui.ListItem())
        else:
            xbmcplugin.endOfDirectory(int(sys.argv[1]), succeeded=False)


if __name__ == "__main__":
    main()
