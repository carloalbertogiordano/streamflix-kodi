"""Runs the bundled backend for as long as Kodi runs."""
import os
import subprocess

import xbmc
import xbmcaddon
import xbmcvfs

from plugin import BASE, PORT

addon = xbmcaddon.Addon()
backend = os.path.join(xbmcvfs.translatePath(addon.getAddonInfo("path")), "backend")
home = xbmcvfs.translatePath(addon.getAddonInfo("profile"))


class Player(xbmc.Player):
    def onPlayBackSpeedChanged(self, speed):
        # Rewinding freezes these streams, and remotes such as Kore always show the button.
        # shortcut: misses the few streams that bypass the local proxy, tag them in plugin.py if they matter.
        if speed < 0 and self.isPlaying() and self.getPlayingFile().startswith(BASE):
            xbmc.executebuiltin("PlayerControl(Play)")


def start():
    # Heap caps keep the JVM around 250 MB, so it fits next to Kodi on a 2 GB box.
    env = dict(
        os.environ,
        STREAMFLIX_BACKEND_PORT=str(PORT),
        JAVA_TOOL_OPTIONS="-Xmx256m -XX:+UseSerialGC -XX:MaxMetaspaceSize=128m -Xss512k -Duser.home=" + home,
    )
    # setpriv stops the backend even if Kodi crashes; an orphan would keep the port busy.
    # shortcut: needs util-linux, find another way if this must run on LibreELEC.
    return subprocess.Popen(
        ["setpriv", "--pdeathsig", "TERM", os.path.join(backend, "bin", "streamflix-backend")],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def main():
    os.makedirs(home, exist_ok=True)
    # Kodi drops the executable bits when it installs an addon from a zip.
    for path in ("bin/streamflix-backend", "lib/runtime/lib/jspawnhelper"):
        path = os.path.join(backend, path)
        if os.path.exists(path):
            os.chmod(path, 0o755)

    monitor = xbmc.Monitor()
    player = Player()  # Kept in a variable: callbacks stop once it is garbage collected.
    process = start()
    try:
        while not monitor.waitForAbort(5):
            if process.poll() is not None:
                xbmc.log("StreamFlix: backend exited with %s, restarting" % process.returncode, xbmc.LOGERROR)
                process = start()
    finally:
        process.terminate()
        try:
            process.wait(3)
        except subprocess.TimeoutExpired:
            process.kill()


if __name__ == "__main__":
    main()
