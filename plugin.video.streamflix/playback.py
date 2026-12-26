"""Starts a video. Used by the interface and, for the next episode, by the service."""
import json
import re

import xbmc
import xbmcgui

import backend
from backend import tr

PLAYING = "streamflix.playing"  # Kodi home window property: tells the service what is being played.
RESUME_FROM = 20  # Seconds. StreamFlix ignores anything shorter too.


def episode_title(video):
    title = video["title"] or ""
    return tr("Episode %d") % video["number"] if title in ("", str(video["number"])) else title


def start(store, provider, show, video, stream, position=None):
    """Plays from `position`, or from where it was left."""
    url, hls, subtitles = stream
    if position is None:
        state = store.videos(provider, show).get((video["season"], video["number"]))
        position = state["position"] if state else 0
    item = xbmcgui.ListItem(show["title"], path=url, offscreen=True)
    item.setArt({"poster": backend.image(show.get("poster")), "thumb": backend.image(show.get("poster")),
                 "fanart": backend.image(show.get("banner"))})
    tag = item.getVideoInfoTag()
    if re.match(r"\d{4}", show.get("released") or ""):
        tag.setYear(int(show["released"][:4]))  # For subtitle add-ons, as titles are not unique.
    if show["type"] == "movie":
        tag.setMediaType("movie")
        tag.setTitle(show["title"])
    else:
        tag.setMediaType("episode")
        tag.setTitle(episode_title(video))
        tag.setTvShowTitle(show["title"])
        tag.setSeason(video["season"])
        tag.setEpisode(video["number"])
    if hls:
        item.setMimeType("application/vnd.apple.mpegurl")
        item.setContentLookup(False)
    if position > RESUME_FROM:
        item.setProperty("StartOffset", str(position))
    item.setSubtitles(subtitles)
    xbmcgui.Window(10000).setProperty(PLAYING, json.dumps({
        "url": url, "provider": provider, "database": store.path,
        "show": {k: show.get(k) for k in ("type", "id", "title", "poster", "banner")},
        "video": {k: video[k] for k in ("season", "number", "episode_id", "title")}}))
    xbmc.Player().play(url, item)
