"""Runs the bundled backend for as long as Kodi runs, and remembers how far each video was watched."""
import json
import os
import subprocess

import xbmc
import xbmcgui

import backend
from store import Store, episode

PLAYING = "streamflix.playing"  # Set by app.py right before playing.
SAVE_EVERY = 10  # Seconds


class Player(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.store = Store(backend.DATABASE)
        self.current = None
        self.finished = []  # Watched episodes whose next one is still to look up.

    def onAVStarted(self):
        self.save()
        self.current = None
        raw = xbmcgui.Window(10000).getProperty(PLAYING)
        playing = json.loads(raw) if raw else None
        if playing and playing["url"] == self.getPlayingFile():
            self.current = dict(playing, position=0, duration=0, saved=0)

    def onPlayBackStopped(self):
        self.save()
        self.current = None

    # A dropped connection also "ends" the video, so only the last known position counts.
    onPlayBackEnded = onPlayBackError = onPlayBackStopped

    def onPlayBackSpeedChanged(self, speed):
        # Rewinding freezes these streams, and remotes such as Kore always show the button.
        if speed < 0 and self.current:
            xbmc.executebuiltin("PlayerControl(Play)")

    def poll(self):
        if self.current and self.isPlayingVideo():
            self.current.update(position=self.getTime(), duration=self.getTotalTime())
            if abs(self.current["position"] - self.current["saved"]) >= SAVE_EVERY:
                self.save()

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
                self.store.queue(done["provider"], show, episode(*found))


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
        while not monitor.waitForAbort(2):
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
