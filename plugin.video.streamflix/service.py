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
RETRY_AFTER = 60  # A video that breaks again sooner than this is tried again more and more slowly.
OPENING = 40  # Time for a video to start before trying again.
HOLD_AFTER = 3  # Kodi itself holds about 8 seconds of video, so this comes before the picture freezes.
HOLD_UNTIL = 12
INTRO_BUTTON, INTRO_ALWAYS = 1, 2  # Values of the skip_intro setting. 0 is off.


class Box(xbmcgui.WindowXMLDialog):
    """Buttons shown over the video: "up next" and "skip intro"."""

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


def resolve_again(playing):
    try:
        return backend.resolve(playing["provider"], playing["show"], playing["video"])
    except backend.BackendError as e:
        xbmc.log("StreamFlix: not back yet: %s" % e, xbmc.LOGWARNING)
        return None


def find_intro(playing):
    try:
        return backend.intro(playing["provider"], playing["show"], playing["video"])
    except backend.BackendError as e:
        xbmc.log("StreamFlix: intro not found: %s" % e, xbmc.LOGWARNING)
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
        self.intro = None  # Future of find_intro(), None once skipped or refused.
        self.intro_box = None
        self.broken = None  # What was playing the last time a video broke off.
        self.breaks = 0
        self.lost = None  # The same, until it plays again.
        self.try_at = 0
        self.finding = None  # Future of resolve_again().
        self.dialog = None
        self.held = False  # Paused by hold().

    def onAVStarted(self):
        self.save()
        self.give_up()
        self.current = None
        self.held = False
        self.end_intro()
        raw = xbmcgui.Window(10000).getProperty(playback.PLAYING)
        playing = json.loads(raw) if raw else None
        if playing and playing["url"] == self.getPlayingFile():
            self.current = dict(playing, position=0, duration=0, saved=0)
            self.store = Store(playing["database"])
            self.store.played(playing["provider"], playing["show"], playing["video"])
            if playing["show"]["type"] == "tv" and skip_intro():
                self.intro = self.executor.submit(find_intro, playing)

    def onPlayBackStopped(self):
        self.save()
        self.current = self.next = None
        self.hide_box()
        self.hidden = False
        self.end_intro()
        self.give_up()

    def onPlayBackError(self):
        lost, finding = self.lost, self.finding
        self.onPlayBackStopped()
        self.lost, self.finding = lost, finding  # A new stream that does not open is not the user stopping.

    def onPlayBackEnded(self):
        # A dropped connection also "ends" the video, so only the last known position counts.
        now, following = self.current, self.next
        self.onPlayBackStopped()
        if now and following and now["duration"] - now["position"] <= autoplay_buffer() + 3 and autoplay():
            self.play_next(following.result())
        elif now and now["duration"] - now["position"] > OFFER_NEXT:
            self.play_again(now)

    def play_again(self, now):
        """The stream broke off: recover() gets a new one and goes on from the saved position."""
        self.breaks = self.breaks + 1 if self.broken and now["position"] - self.broken["position"] < RETRY_AFTER else 0
        self.broken = self.lost = now
        self.try_at = time.time() + min(2 ** self.breaks - 1, 30)
        xbmc.log("StreamFlix: the video broke off at %ds" % now["position"], xbmc.LOGWARNING)

    def recover(self):
        """Tries until the video is back, or the user cancels or starts something else."""
        if not self.lost:
            return
        if self.isPlaying():
            return self.close_dialog()
        if self.dialog and self.dialog.iscanceled():
            return self.give_up()
        if time.time() < self.try_at:
            if self.dialog:
                self.dialog.update(0, tr("Waiting for the video…"))
            return
        if not self.dialog:
            self.dialog = xbmcgui.DialogProgress()
            self.dialog.create("StreamFlix", tr("Waiting for the video…"))
        if not self.finding:
            self.finding = self.executor.submit(resolve_again, self.lost)
        elif self.finding.done():
            stream, self.finding = self.finding.result(), None
            self.try_at = time.time() + (OPENING if stream else 5)
            if stream:
                self.close_dialog()
                playback.start(self.store, self.lost["provider"], self.lost["show"], self.lost["video"], stream)

    def close_dialog(self):
        if self.dialog:
            self.dialog.close()
            self.dialog = None

    def give_up(self):
        self.lost = self.finding = None
        self.close_dialog()

    def hold(self):
        """Pauses while the video is not arriving. Kodi's clock would go on, and then it would rush to catch up."""
        state = backend.buffered(self.current["url"])
        if not state:
            return
        ready = state["ahead"] is None or state["ahead"] >= HOLD_UNTIL
        paused = xbmc.getCondVisibility("Player.Paused")
        if self.held and (ready or not paused):
            self.held = False
            if paused:
                self.pause()  # Also resumes.
        elif not self.held and not paused and state["waiting"] >= HOLD_AFTER:
            self.held = True
            self.pause()
            xbmcgui.Dialog().notification("StreamFlix", tr("Waiting for the video…"), sound=False)

    def onPlayBackSpeedChanged(self, speed):
        # Rewinding freezes these streams, and remotes such as Kore always show the button.
        if speed < 0 and self.current:
            xbmc.executebuiltin("PlayerControl(Play)")

    def poll(self):
        if self.current and self.isPlayingVideo():
            self.current.update(position=self.getTime(), duration=self.getTotalTime())
            if abs(self.current["position"] - self.current["saved"]) >= SAVE_EVERY:
                self.save()
            self.hold()
            if self.current["show"]["type"] == "tv" and self.current["duration"]:
                self.offer_next(self.current["duration"] - self.current["position"])
            if self.intro and self.intro.done():
                self.offer_skip(self.intro.result(), self.current["position"])

    def offer_skip(self, intro, position):
        if not intro:
            return self.end_intro()
        start, end = intro
        inside = start <= position < end - 2
        choice = self.intro_box and self.intro_box.choice
        if inside and (choice == "play" or skip_intro() == INTRO_ALWAYS):
            self.end_intro()  # Only once, so rewinding shows the intro.
            self.seekTime(end)
        elif choice:
            self.end_intro()
        elif not inside:
            self.hide_intro_box()
        elif not self.intro_box:
            self.intro_box = Box("streamflix-intro.xml", backend.PATH, "Default", "1080i")
            self.intro_box.show()

    def hide_intro_box(self):
        if self.intro_box:
            self.intro_box.close()
            self.intro_box = None

    def end_intro(self):
        self.intro = None
        self.hide_intro_box()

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
                self.box = Box("streamflix-next.xml", backend.PATH, "Default", "1080i")
                self.box.setProperty("poster", backend.image(following["poster"]))
                self.box.setProperty("episode", "S%d E%d" % (video["season"], video["number"]))
                self.box.setProperty("title", playback.episode_title(video))
                self.box.show()
            self.box.setProperty("countdown", tr("Starts in %ds") % max(0, remaining - autoplay_buffer())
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


def skip_intro():
    return xbmcaddon.Addon(backend.ID).getSettingInt("skip_intro")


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
            player.recover()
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
