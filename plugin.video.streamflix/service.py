"""Runs the bundled backend for as long as Kodi runs, and remembers how far each video was watched."""
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import xbmc
import xbmcaddon
import xbmcgui

import backend
import playback
from backend import tr
from profiles import Profiles
from store import Store, episode

SAVE_EVERY = 10  # Seconds, like everything below. The last two are StreamFlix's own values.
STREAM_LIFETIME = 600
PREPARE_NEXT = 60
OFFER_NEXT = 30


class NextEpisode(xbmcgui.WindowXMLDialog):
    """The "up next" box shown over the end of an episode."""

    choice = None

    def onInit(self):
        self.setFocusId(10)

    def onClick(self, id):
        self.choice = "play" if id == 10 else "hide"

    def onAction(self, action):
        if action.getId() in (xbmcgui.ACTION_NAV_BACK, xbmcgui.ACTION_PREVIOUS_MENU):
            self.choice = "hide"


def find_next(playing):
    """The next episode, ready to play, or None."""
    provider, show, video = playing["provider"], playing["show"], playing["video"]
    try:
        found = playing.get("next") or backend.next_episode(
            provider, show, backend.show_details(provider, show)["seasons"], video["season"], video["number"])
        if not found:
            return None
        following = episode(*found)
        return {"provider": provider, "show": show, "video": following, "poster": found[1].get("poster") or show["banner"],
                "stream": backend.resolve(provider, show, following), "at": time.time()}
    except backend.BackendError as e:
        xbmc.log("StreamFlix: next episode not ready: %s" % e, xbmc.LOGWARNING)
        return None


class Player(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.store = Store(Profiles(backend.PROFILE).database())
        self.current = None
        self.finished = []  # Watched episodes whose next one is still to look up.
        self.executor = ThreadPoolExecutor(1)
        self.next = None  # Future of find_next().
        self.box = None
        self.hidden = False

    def onAVStarted(self):
        self.save()
        self.current = None
        raw = xbmcgui.Window(10000).getProperty(playback.PLAYING)
        playing = json.loads(raw) if raw else None
        if playing and playing["url"] == self.getPlayingFile():
            self.current = dict(playing, position=0, duration=0, saved=0)
            self.store = Store(playing["database"])
            self.store.played(playing["provider"], playing["show"], playing["video"])

    def onPlayBackStopped(self):
        self.save()
        self.current = self.next = None
        self.hide_box()
        self.hidden = False

    onPlayBackError = onPlayBackStopped

    def onPlayBackEnded(self):
        # A dropped connection also "ends" the video, so only the last known position counts.
        now, following = self.current, self.next
        self.onPlayBackStopped()
        if now and following and now["duration"] - now["position"] <= autoplay_buffer() + 3 and autoplay():
            self.play_next(following.result())

    def onPlayBackSpeedChanged(self, speed):
        # Rewinding freezes these streams, and remotes such as Kore always show the button.
        if speed < 0 and self.current:
            xbmc.executebuiltin("PlayerControl(Play)")

    def poll(self):
        if self.current and self.isPlayingVideo():
            self.current.update(position=self.getTime(), duration=self.getTotalTime())
            if abs(self.current["position"] - self.current["saved"]) >= SAVE_EVERY:
                self.save()
            if self.current["show"]["type"] == "tv" and self.current["duration"]:
                self.offer_next(self.current["duration"] - self.current["position"])

    def offer_next(self, remaining):
        if remaining > PREPARE_NEXT:
            return self.hide_box()
        if not self.next:
            self.next = self.executor.submit(find_next, dict(self.current))
        following = self.next.result() if self.next.done() else None
        if not following:
            return
        choice = self.box and self.box.choice
        if choice == "play" or (autoplay() and remaining <= autoplay_buffer()):
            self.play_next(following)
        elif choice == "hide":
            self.hidden = True
            self.hide_box()
        elif remaining > max(OFFER_NEXT, autoplay_buffer()) or self.hidden:
            self.hide_box()
        else:
            if not self.box:
                video = following["video"]
                self.box = NextEpisode("streamflix-next.xml", backend.PATH, "Default", "1080i")
                self.box.setProperty("poster", backend.image(following["poster"]))
                self.box.setProperty("episode", "S%d E%d" % (video["season"], video["number"]))
                self.box.setProperty("title", playback.episode_title(video))
                self.box.show()
            self.box.setProperty("countdown", tr("Next episode in %ds") % max(0, remaining - autoplay_buffer())
                                 if autoplay() else tr("Next episode ready"))

    def hide_box(self):
        if self.box:
            self.box.close()
            self.box = None

    def play_next(self, following):
        if not following:
            return
        self.save()
        self.current = self.next = None
        self.hide_box()
        if time.time() - following["at"] > STREAM_LIFETIME:  # Paused for long near the end.
            following = find_next(dict(following, next=(following["video"]["season"], dict(
                following["video"], id=following["video"]["episode_id"], poster=following["poster"]))))
            if not following:
                return
        playback.start(self.store, following["provider"], following["show"], following["video"], following["stream"])

    def save(self):
        now = self.current
        if not now or now["position"] < 20 or now["position"] == now["saved"]:
            return
        now["saved"] = now["position"]
        watched = self.store.progress(now["provider"], now["show"], now["video"], now["position"], now["duration"])
        if watched and now["show"]["type"] == "tv" and not now.get("queued"):
            now["queued"] = True
            self.finished.append(now)

    def queue_next(self):
        while self.finished:
            done = self.finished.pop()
            show, video = done["show"], done["video"]
            try:
                seasons = backend.show_details(done["provider"], show)["seasons"]
                found = backend.next_episode(done["provider"], show, seasons, video["season"], video["number"])
            except backend.BackendError as e:
                xbmc.log("StreamFlix: next episode not found: %s" % e, xbmc.LOGWARNING)
                continue
            if found:
                done["next"] = found
                self.store.queue(done["provider"], show, episode(*found))


def autoplay():
    return xbmcaddon.Addon(backend.ID).getSettingBool("autoplay")


def autoplay_buffer():
    return xbmcaddon.Addon(backend.ID).getSettingInt("autoplay_buffer")


def start():
    # Heap caps keep the JVM around 250 MB, so it fits next to Kodi on a 2 GB box.
    env = dict(
        os.environ,
        STREAMFLIX_BACKEND_PORT=str(backend.PORT),
        JAVA_TOOL_OPTIONS="-Xmx256m -XX:+UseSerialGC -XX:MaxMetaspaceSize=128m -Xss512k -Duser.home=" + backend.PROFILE,
    )
    # setpriv stops the backend even if Kodi crashes; an orphan would keep the port busy.
    # shortcut: needs util-linux, find another way if this must run on LibreELEC.
    return subprocess.Popen(
        ["setpriv", "--pdeathsig", "TERM", os.path.join(backend.PATH, "backend", "bin", "streamflix-backend")],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def main():
    # Kodi drops the executable bits when it installs an addon from a zip.
    for path in ("bin/streamflix-backend", "lib/runtime/lib/jspawnhelper"):
        path = os.path.join(backend.PATH, "backend", path)
        if os.path.exists(path):
            os.chmod(path, 0o755)

    monitor = xbmc.Monitor()
    player = Player()
    process = start()
    try:
        while not monitor.waitForAbort(1):
            player.poll()
            player.queue_next()
            if process.poll() is not None:
                xbmc.log("StreamFlix: backend exited with %s, restarting" % process.returncode, xbmc.LOGERROR)
                process = start()
    finally:
        player.save()
        process.terminate()
        try:
            process.wait(3)
        except subprocess.TimeoutExpired:
            process.kill()


if __name__ == "__main__":
    main()
