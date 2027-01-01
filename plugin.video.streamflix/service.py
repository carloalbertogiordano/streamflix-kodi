"""Runs the bundled backend for as long as Kodi runs, and remembers how far each video was watched."""
import json
import os
import subprocess
import time
import traceback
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
ENDED = 6  # Seconds. With more left than this, the video broke off.
SKIP = 10  # Seconds.
UPDATES_AT = 6
RETRY_AFTER = 60  # A video that breaks again sooner than this is tried again more and more slowly.
SETTLED = 60  # Time for Kodi to finish updating other add-ons.
CLOSING = 5  # Kodi may report the end of a replaced video more than once.
OPENING = 40  # Time for a video to start before trying again.
RESTART = 65  # Exit code that makes Kodi's launcher start it again.
RESTARTING = 180  # A video from before the restart is not started again later than this.
HOLD_AFTER = 3  # Kodi itself holds about 8 seconds of video, so this comes before the picture freezes.
HOLD_UNTIL = 12
TOO_SLOW = 8  # Seconds of pause with data arriving that call for a lower quality. Kodi gives up after 20 without a segment.
SLOW_WITHIN = 300  # Pauses closer than this add up.
INTRO_BUTTON, INTRO_ALWAYS = 1, 2  # Values of the skip_intro setting. 0 is off.


class Box(xbmcgui.WindowXMLDialog):
    """Buttons shown over the video: "up next" and "skip intro"."""

    choice = None
    focus = 10

    def onInit(self):
        self.setFocusId(self.focus)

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


def affordable(url):
    """The bandwidth to try next: one quality down if this stream was arriving too slowly."""
    state = backend.buffered(url)
    return state["lower"] if state and state["arriving"] and state["lower"] else backend.limit(url)


def tracks():
    """The languages of the playing video, and which ones are on: {"audio": [...], "subtitles": [...], "chosen": [audio, subtitle or None]}."""
    answer = json.loads(xbmc.executeJSONRPC(json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "Player.GetProperties", "params": {"playerid": 1, "properties": [
            "audiostreams", "subtitles", "currentaudiostream", "currentsubtitle", "subtitleenabled"]}}))).get("result") or {}
    name = lambda track: [track.get("language") or "", track.get("name") or ""]
    audio, subtitle = answer.get("currentaudiostream"), answer.get("currentsubtitle")
    return {
        "audio": [name(t) for t in answer.get("audiostreams") or []], "subtitles": [name(t) for t in answer.get("subtitles") or []],
        "chosen": [name(audio) if audio else None, name(subtitle) if subtitle and answer.get("subtitleenabled") else None]}


def same_track(wanted, names):
    """The position of a track, by language and name, or by language alone. None if it is not there."""
    if wanted in names:
        return names.index(wanted)
    return next((i for i, (language, _) in enumerate(names) if language and language == wanted[0]), None)


def find_marks(playing):
    try:
        return backend.marks(playing["provider"], playing["show"], playing["video"])
    except backend.BackendError as e:
        xbmc.log("StreamFlix: intro and credits not found: %s" % e, xbmc.LOGWARNING)
        return None, None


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
        self.marks = None  # Future of find_marks().
        self.intro = None  # (start, end), None once skipped or refused.
        self.intro_box = None
        self.broken = None  # What was playing the last time a video broke off.
        self.breaks = 0
        self.lost = None  # The same, until it plays again.
        self.try_at = 0
        self.finding = None  # Future of resolve_again().
        self.dialog = None
        self.held = False  # Paused by hold().
        self.skip = 0  # Seconds to jump, from the fast forward and rewind buttons.
        self.held_at = 0
        self.slow = 0
        self.replaced_at = 0  # When start_again() closed the old stream.
        self.lowering = None  # (bandwidth, Future of resolve_again()).
        self.starting = None  # The next episode, until it plays.
        self.started_at = 0
        self.asked = self.shown = xbmcgui.Window(10000).getProperty(playback.PLAYING)  # The last video asked for, and the last one that started.
        self.asked_at = 0
        self.resumed = None  # What resume() is starting, until a video plays.

    def onAVStarted(self):
        self.shown = xbmcgui.Window(10000).getProperty(playback.PLAYING)
        self.resumed = None
        self.save()
        self.give_up()
        self.current = self.lowering = self.starting = None
        self.held = False
        self.slow = self.skip = 0
        self.end_intro()
        raw = xbmcgui.Window(10000).getProperty(playback.PLAYING)
        playing = json.loads(raw) if raw else None
        if playing and playing["url"] == self.getPlayingFile():
            self.current = dict(playing, position=0, duration=0, saved=0)
            self.store = Store(playing["database"])
            self.store.played(playing["provider"], playing["show"], playing["video"])
            self.choose_tracks()
            if playing["show"]["type"] == "tv" and skip_intro():  # "Never" also means not asking TheIntroDB.
                self.marks = self.executor.submit(find_marks, playing)

    def choose_tracks(self):
        """Audio and subtitles as the user left them in this show."""
        now = self.current
        found = tracks()
        saved = self.store.pref(tracks_pref(now))
        if saved:
            audio, subtitle = json.loads(saved)
            playing_audio, playing_subtitle = found["chosen"]
            index = audio and same_track(audio, found["audio"])
            if index is not None and playing_audio in found["audio"] and index != found["audio"].index(playing_audio):
                self.setAudioStream(index)
            index = subtitle and same_track(subtitle, found["subtitles"])
            if index is not None:
                self.setSubtitleStream(index)
            if bool(playing_subtitle) != (index is not None):
                self.showSubtitles(index is not None)
        now["tracks"] = None

    def remember_tracks(self):
        """Only what the user changes: Kodi's own choice stays Kodi's."""
        now, chosen = self.current, tracks()["chosen"]
        if now.get("tracks") and chosen != now["tracks"] and chosen[0]:
            self.store.set_pref(tracks_pref(now), json.dumps(chosen))
        now["tracks"] = chosen

    def onPlayBackStopped(self):
        self.save()
        self.current = self.next = None
        self.hide_box()
        self.hidden = False
        self.end_intro()
        if time.time() - self.replaced_at <= CLOSING:  # Closing the old stream is not the user stopping.
            return
        opening = self.lost and self.lost.get("opening") and self.lost
        if not opening and time.time() - self.started_at < OPENING:
            opening = self.starting
        self.give_up()
        # Kodi reports a stream that does not open in the same way as the user stopping.
        if opening and not backend.reachable(opening["url"]):
            self.lost, self.starting = opening, None
            self.try_at = time.time() + 5

    def onPlayBackError(self):
        self.onPlayBackStopped()

    def onPlayBackEnded(self):
        # A dropped connection also "ends" the video, so only the last known position counts.
        now, following = self.current, self.next
        self.onPlayBackStopped()
        if now and now["duration"] - now["position"] > ENDED:
            self.play_again(now)
        elif now and following and autoplay():
            self.play_next(following.result())

    def play_again(self, now):
        """The stream broke off: recover() gets a new one and goes on from the saved position."""
        self.breaks = self.breaks + 1 if self.broken and abs(now["position"] - self.broken["position"]) < RETRY_AFTER else 0
        self.broken = self.lost = now
        now["max"] = affordable(now["url"])
        self.try_at = time.time() + min(2 ** self.breaks - 1, 30)
        xbmc.log("StreamFlix: the video broke off at %ds" % now["position"], xbmc.LOGWARNING)

    def unstick(self):
        """Kodi's player can die while it opens a video. It then looks busy forever, other videos only queue behind it,
        and Kodi crashes when it closes that player (xbmc issue 31334). So it ends at once, and resume() goes on after the restart."""
        asked = xbmcgui.Window(10000).getProperty(playback.PLAYING)
        if asked != self.asked:
            self.asked, self.asked_at = asked, time.time()
        if not asked or asked == self.shown or time.time() - self.asked_at < OPENING or not self.isPlaying():
            return
        playing = json.loads(asked)
        state = backend.buffered(playing["url"])
        if self.getPlayingFile() != playing["url"] or state and state["waiting"]:  # Something else, or just a slow connection.
            return
        if not state and time.time() - self.asked_at < 3 * OPENING:  # It cannot be told from a slow one, so give it longer.
            return
        self.shown = asked
        again = self.resumed and self.resumed["video"] == playing["video"] and self.resumed["show"]["id"] == playing["show"]["id"]
        xbmc.log("StreamFlix: Kodi's player is stuck, restarting Kodi", xbmc.LOGERROR)
        with open(stuck_path(), "w", encoding="utf-8") as f:
            json.dump(dict(playing, at=time.time(), times=self.resumed["times"] + 1 if again else 1), f)
        restart_kodi(tr("The video is stuck: restarting Kodi"))

    def resume(self):
        """After unstick(): the same video again, the second time without subtitles, as Kodi was loading them when it happened."""
        try:
            with open(stuck_path(), encoding="utf-8") as f:
                playing = json.load(f)
            os.remove(stuck_path())
        except (OSError, ValueError):
            return
        if time.time() - playing["at"] > RESTARTING:
            return
        if playing["times"] > 2:
            xbmcgui.Dialog().notification("StreamFlix", tr("The video does not start"), xbmcgui.NOTIFICATION_ERROR)
            return
        self.store = Store(playing["database"])
        self.lost = self.resumed = dict(playing, max=None)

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
            if self.lost.get("opening"):  # The last try has not started yet.
                state = backend.buffered(self.lost["url"])
                if state and state["arriving"] and not state["lower"]:
                    self.try_at = time.time() + 5  # Nothing would be faster.
                    return
                self.lost["max"] = affordable(self.lost["url"])
                self.lost["opening"] = False
            self.finding = self.executor.submit(resolve_again, self.lost)
        elif self.finding.done():
            stream, self.finding = self.finding.result(), None
            self.try_at = time.time() + 5
            if stream:
                self.close_dialog()
                self.start_again(self.lost, stream, self.lost["max"])

    def start_again(self, now, stream, bandwidth):
        """If it does not start in time, recover() tries again."""
        url, hls, subtitles = stream
        if now.get("times") == 2:
            subtitles = []
        url = backend.limited(url, bandwidth)
        self.lost = dict(now, url=url, max=bandwidth, opening=True)
        self.try_at = time.time() + OPENING
        self.replaced_at = time.time() if self.isPlaying() else 0
        backend.release(now["url"])
        # The saved position is 0 near the end, where a video counts as watched.
        playback.start(self.store, now["provider"], now["show"], now["video"], (url, hls, subtitles), now.get("position"))

    def lower(self, state):
        """Starts the video again from here in a lower quality, if it arrives but too slowly."""
        if self.lowering:
            bandwidth, stream = self.lowering
            if stream.done():
                self.lowering = None
                if stream.result():
                    now = self.current
                    self.save()
                    self.current = None
                    xbmc.log("StreamFlix: slow connection, going on with at most %d kbps" % (bandwidth // 1000), xbmc.LOGWARNING)
                    self.start_again(now, stream.result(), bandwidth)
        elif state["lower"] and state["arriving"]:
            self.slow += 1
            if self.slow > TOO_SLOW:
                self.lowering = state["lower"], self.executor.submit(resolve_again, self.current)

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
            if self.getTime() > self.current["position"] + 1:
                self.seekTime(self.current["position"])
            if paused:
                self.pause()  # Also resumes.
        elif self.held:
            self.lower(state)
        elif not paused and state["waiting"] >= HOLD_AFTER:
            self.held = True
            if time.time() - self.held_at > SLOW_WITHIN:
                self.slow = 0
            self.held_at = time.time()
            self.lowering = None
            self.pause()
            xbmcgui.Dialog().notification("StreamFlix", tr("Waiting for the video…"), sound=False)

    def onPlayBackSpeedChanged(self, speed):
        # Rewinding freezes these streams, and fast forward outruns them. Remotes such as Kore always show the buttons.
        if self.current and (speed < 0 or speed > 1):
            xbmc.executebuiltin("PlayerControl(Play)", True)
            self.skip += SKIP if speed > 0 else -SKIP  # Later: going back to normal speed undoes a seek made now.

    def onPlayBackSeek(self, time, offset):
        now = self.current
        if now:
            now["position"] = time / 1000

    def poll(self):
        if self.current and self.isPlayingVideo():
            self.current["duration"] = self.getTotalTime()
            if not self.held:  # Kodi's clock can go on while it waits, and would leave out what comes late.
                self.current["position"] = self.getTime()
            if abs(self.current["position"] - self.current["saved"]) >= SAVE_EVERY:
                self.save()
            now = self.current
            self.remember_tracks()
            if self.skip:
                self.seekTime(max(0, now["position"] + self.skip))
                self.skip = 0
            if self.marks and self.marks.done():
                self.intro, now["credits"] = self.marks.result()
                self.marks = None
            if self.intro and skip_intro():
                self.offer_skip(now["position"])
            if now["show"]["type"] == "tv" and now["duration"]:
                self.offer_next(now)
            if self.current:  # offer_next() may have moved on.
                self.hold()  # Last, as it may start the video again.

    def offer_skip(self, position):
        start, end = self.intro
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
        self.intro = self.marks = None
        self.hide_intro_box()

    def offer_next(self, now):
        """The next episode starts by itself at the end. Its button is there from the credits on, and whenever the video is paused."""
        remaining = now["duration"] - now["position"]
        paused = not self.held and xbmc.getCondVisibility("Player.Paused")
        credits = now.get("credits") or now["duration"]
        if credits < now["duration"] / 2:  # Reported for something else.
            credits = now["duration"]
        if self.box and self.box.paused != paused:
            self.hide_box()
        if not paused and min(remaining, credits - now["position"]) > PREPARE_NEXT:
            if self.next and self.next.done() and not self.next.result():
                self.next = None  # It may be there next time.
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
            self.hide_box()
            if paused:
                self.pause()  # Resumes.
            else:
                self.hidden = True
        elif not paused and (self.hidden or remaining > max(OFFER_NEXT, autoplay_buffer()) and now["position"] < credits):
            self.hide_box()
        else:
            if not self.box:
                video = following["video"]
                self.box = Box("streamflix-next.xml", backend.PATH, "Default", "1080i")
                self.box.paused = paused
                self.box.focus = 11 if paused else 10
                self.box.setProperty("hide", tr("Resume") if paused else tr("Hide"))
                self.box.setProperty("poster", backend.image(following["poster"]))
                self.box.setProperty("episode", "S%d E%d" % (video["season"], video["number"]))
                self.box.setProperty("title", playback.episode_title(video))
                self.box.show()
            self.box.setProperty("countdown", tr("Starts in %ds") % max(0, remaining - autoplay_buffer())
                                 if autoplay() and not paused else tr("Next episode ready"))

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
        self.end_intro()
        if time.time() - following["at"] > STREAM_LIFETIME:  # Paused for long near the end.
            following = find_next(dict(following, next=(following["video"]["season"], dict(
                following["video"], id=following["video"]["episode_id"], poster=following["poster"]))))
            if not following:
                return
        self.starting = {k: following[k] for k in ("provider", "show", "video")}
        self.starting.update(url=following["stream"][0], opening=True)
        self.started_at = time.time()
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


def stuck_path():
    return os.path.join(backend.PROFILE, "stuck.json")


def tracks_pref(playing):
    return "tracks %s %s %s" % (playing["provider"], playing["show"]["type"], playing["show"]["id"])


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
        # Some providers write a cache folder wherever the backend is started from.
        env=env, cwd=backend.PROFILE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def restart_kodi(reason):
    xbmcgui.Dialog().notification("StreamFlix", reason, xbmcgui.NOTIFICATION_WARNING)
    xbmc.Monitor().waitForAbort(3)  # Time to read that.
    os._exit(RESTART)


def replace_old_window(player, started):
    """A window left open during an update keeps running the old code, and Kodi can crash when it closes.
    So Kodi restarts, at the first key: until then the TV may be off, and Kodi would start without a picture."""
    version = xbmcgui.Window(10000).getProperty(backend.RUNNING)
    if version in ("", backend.VERSION) or player.isPlaying():
        return
    if time.time() - started > SETTLED and xbmc.getGlobalIdleTime() < 2:
        restart_kodi(tr("StreamFlix was updated: restarting Kodi"))


def look_for_updates(player, day):
    """Once a day, early. Kodi looks 24 hours after the last time, and an update in the evening would stop the video."""
    now = time.localtime()
    if now.tm_hour != UPDATES_AT or now.tm_yday == day or player.isPlaying():
        return day
    xbmc.executebuiltin("UpdateAddonRepos")
    return now.tm_yday


def main():
    # Kodi drops the executable bits when it installs an addon from a zip.
    for path in ("bin/streamflix-backend", "lib/runtime/lib/jspawnhelper"):
        path = os.path.join(backend.PATH, "backend", path)
        if os.path.exists(path):
            os.chmod(path, 0o755)

    monitor = xbmc.Monitor()
    player = Player()
    process = start()
    player.resume()
    day, started = None, time.time()
    try:
        while not monitor.waitForAbort(1):
            try:
                player.poll()
                player.unstick()
                player.recover()
                player.queue_next()
            except Exception:  # Kodi's callbacks can end the video at any point. Leaving would take the backend down too.
                xbmc.log("StreamFlix: %s" % traceback.format_exc(), xbmc.LOGERROR)
            day = look_for_updates(player, day)
            replace_old_window(player, started)
            home = xbmcgui.Window(10000)
            if home.getProperty(backend.RESTART):
                home.clearProperty(backend.RESTART)
                process.terminate()
                process.wait()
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
