"""Talks to the local StreamFlix backend."""
import http.client
import json
import os
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlparse

import xbmc
import xbmcaddon
import xbmcvfs

ID = "plugin.video.streamflix"
ADDON = xbmcaddon.Addon(ID)
VERSION = ADDON.getAddonInfo("version")
PATH = xbmcvfs.translatePath(ADDON.getAddonInfo("path"))
PROFILE = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
os.makedirs(PROFILE, exist_ok=True)

PORT = 38917
RUNNING = "streamflix.running"  # Kodi home window property: the version of the open StreamFlix window.
RESTART = "streamflix.restart"  # Kodi home window property: asks the service to start the backend again.
BASE = "http://127.0.0.1:%d" % PORT
HOME_CACHE_SECONDS = 1800
SUBTITLES_KEPT = 12 * 3600


def text_ids():
    path = os.path.join(PATH, "resources/language/resource.language.en_gb/strings.po")
    with open(path, encoding="utf-8") as file:
        return {text: int(id) for id, text in re.findall(r'msgctxt "#(\d+)"\nmsgid "(.*)"', file.read())}


TEXTS = text_ids()


def tr(text):
    """An English text from strings.po in Kodi's language, or as it is if nobody translated it yet."""
    return ADDON.getLocalizedString(TEXTS[text]) or text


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
                raise BackendError(tr("Backend not reachable: %s") % e.reason)
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise BackendError(str(e))


def home_cache(provider):
    return os.path.join(PROFILE, "home-%s.json" % quote(provider, safe=""))


def home(provider):
    """Cached, so going back to the home page is instant."""
    path = home_cache(provider)
    try:
        if time.time() - os.path.getmtime(path) < HOME_CACHE_SECONDS:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass
    categories = api("home", provider=provider)
    if categories:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(categories, f)
    return categories


def playlist_subtitles(master):
    """Saves the subtitle tracks of an HLS playlist as files: Kodi's HLS player ignores them.
    inputstream.adaptive lists them, but did not draw them and once went silent after a language switch."""
    parent = os.path.join(PROFILE, "subtitles")
    os.makedirs(parent, exist_ok=True)
    for old in os.scandir(parent):  # Not the recent ones: the next episode is prepared while this one plays.
        if old.stat().st_mtime < time.time() - SUBTITLES_KEPT:
            shutil.rmtree(old.path) if old.is_dir() else os.remove(old.path)
    folder = tempfile.mkdtemp(dir=parent)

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
        with open(path.encode(), "w", encoding="utf-8") as f:  # Python in Kodi may only know ASCII file names.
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


def set_address(provider, url=None):
    """Points a provider to its new site, or back to the built-in address. Returns the backend's answer."""
    body = {"provider": provider, "reset": True} if url is None else {"provider": provider, "url": url}
    result = api("settings/provider-url", body)
    if not result["success"]:
        raise BackendError(tr("Invalid address"))
    if os.path.exists(home_cache(provider)):
        os.remove(home_cache(provider))
    return result


def set_dns(provider, url):
    """An empty url means the system's DNS. The backend refuses a server that does not answer."""
    try:
        api("settings/dns", {"url": url})
    except BackendError:
        raise BackendError(tr("The chosen DNS does not answer, keeping the previous one"))
    if provider and os.path.exists(home_cache(provider)):
        os.remove(home_cache(provider))


def image(url):
    # Through the backend: some hosts need a referer or are blocked by the ISP's DNS.
    return BASE + "/image?" + urlencode({"url": url}) if url else ""


def thumbnail(url):
    """Reduced by Kodi: a wide picture takes 8 MB of memory at full size."""
    return "image://%s/transform?size=thumb" % quote(image(url), safe="") if url else ""


def youtube_id(url):
    found = re.search(r"(?:youtu\.be/|[?&]v=|/embed/)([\w-]{11})", url or "")
    return found.group(1) if found else None


def show_details(provider, show):
    return api("movie" if show["type"] == "movie" else "tvshow", provider=provider, id=show["id"])


def episodes(provider, show, season):
    return api("episodes", provider=provider, tvId=show["id"], seasonNumber=season)


def limited(url, bandwidth):
    """The same stream in the best quality within `bandwidth`."""
    return "%s&max=%d" % (url, bandwidth) if bandwidth and url.startswith(BASE + "/manifest.m3u8") else url


def limit(url):
    return int(parse_qs(urlparse(url).query).get("max", [0])[0])


def buffered(url):
    """How long the player has been waiting for this stream, the seconds ready ahead (None if up to the end),
    whether data is arriving and the bandwidth of the next quality down (None if there is none)."""
    return about("buffer", url)


def release(url):
    """Ends a stream that is about to be replaced: Kodi cannot close it while it waits for data."""
    about("release", url)


def reachable(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return bool(response.read(1))
    except (OSError, ValueError):
        return False


def about(name, url):
    token = parse_qs(urlparse(url).query).get("token")
    if not token or not url.startswith(BASE):
        return None
    try:
        with urllib.request.urlopen("%s/api/%s?token=%s" % (BASE, name, token[0]), timeout=2) as response:
            return json.load(response)
    except (OSError, ValueError):
        return None


def marks(provider, show, video):
    """((start, end) of the intro, start of the credits) in seconds, as reported to TheIntroDB. Either may be None."""
    imdb = api("imdb", provider=provider, id=show["id"])["imdbId"]
    if not imdb:
        return None, None
    url = "https://api.theintrodb.org/v3/media?" + urlencode(
        {"imdb_id": imdb, "season": video["season"], "episode": video["number"]})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Kodi"}), timeout=15) as response:
            found = json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None, None
        raise BackendError(str(e))
    except (OSError, ValueError) as e:
        raise BackendError(str(e))
    # No start means the very beginning. Without an end there is nowhere to go.
    intro = next((((i["start_ms"] or 0) / 1000, i["end_ms"] / 1000) for i in found.get("intro") or [] if i["end_ms"]), None)
    return intro, next((c["start_ms"] / 1000 for c in found.get("credits") or [] if c["start_ms"]), None)


def next_episode(provider, show, seasons, season, number):
    """(season, episode data) after the given one, or None at the end of the series."""
    later = sorted(s["number"] for s in seasons if s["number"] > season)
    for candidate in [season] + later:
        found = [e for e in episodes(provider, show, candidate) if candidate > season or e["number"] > number]
        if found:
            return candidate, min(found, key=lambda e: e["number"])
    return None


def resolve(provider, show, video):
    """(url, is HLS, subtitle files or urls) for a movie or an episode."""
    body = {"provider": provider, "itemId": show["id"], "type": show["type"]}
    if show["type"] == "tv":
        body.update(seasonNumber=video["season"], episodeId=video["episode_id"], episodeNumber=video["number"])
    stream = api("stream", body)
    if not stream["success"]:
        raise BackendError(stream.get("error") or tr("No server available"))
    url = urljoin(BASE, stream["manifestUrl"])
    hls = stream["type"] == "hls"
    subtitles = [urljoin(BASE, s["url"]) for s in stream["subtitles"]]
    return url, hls, subtitles + (playlist_subtitles(url) if hls else [])
