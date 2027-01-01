"""Run: python3 tests/test_service.py"""
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import MagicMock

sys.dont_write_bytecode = True
for name in ("xbmc", "xbmcaddon", "xbmcgui", "xbmcvfs"):
    sys.modules[name] = MagicMock()
sys.modules["xbmc"].Player = object
sys.modules["xbmcgui"].WindowXMLDialog = type("Dialog", (), {
    "__init__": lambda self, *args: None, "setProperty": lambda *args: None, "show": lambda self: None, "close": lambda self: None})
addon = sys.modules["xbmcaddon"].Addon.return_value
addon.getSettingBool.return_value = True
settings = {"autoplay_buffer": 3, "skip_intro": 0}
addon.getSettingInt.side_effect = settings.get
profile = tempfile.mkdtemp()
sys.modules["xbmcaddon"].Addon.return_value.getAddonInfo.side_effect = lambda name: name
sys.modules["xbmcvfs"].translatePath.side_effect = lambda name: profile if name == "profile" else str(
    Path(__file__).parent.parent / "plugin.video.streamflix")
sys.path.insert(0, str(Path(__file__).parent.parent / "plugin.video.streamflix"))
import backend
import playback
import service

SHOW = {"type": "tv", "id": "s", "title": "Serie", "poster": None, "banner": None}
backend.show_details = lambda provider, show: {"seasons": [{"number": 1}, {"number": 2}]}
backend.episodes = lambda provider, show, season: [{"id": "e%d%d" % (season, n), "number": n, "title": "T"} for n in (1, 2)]

backend.reachable = lambda url: True
player = service.Player()
ITA, ENG, SUB = ["ita", "Italian"], ["eng", "English"], ["ita", "Full"]
state = {"audio": ITA, "sub": None}


def track(name):
    return name and {"language": name[0], "name": name[1]}


service.xbmc.executeJSONRPC.side_effect = lambda request: json.dumps({"result": {
    "audiostreams": [track(ITA), track(ENG)], "subtitles": [track(["eng", "Full"]), track(SUB)],
    "currentaudiostream": track(state["audio"]), "currentsubtitle": track(state["sub"] or SUB), "subtitleenabled": bool(state["sub"])}})
player.setAudioStream = lambda i: state.update(audio=(ITA, ENG)[i])
player.setSubtitleStream = lambda i: state.update(sub=(["eng", "Full"], SUB)[i])
player.showSubtitles = lambda on: state.update(sub=state["sub"] if on else None)
service.xbmc.getCondVisibility.return_value = False
backend.marks = lambda provider, show, video: (None, None)
player.isPlayingVideo = lambda: True
player.getPlayingFile = lambda: "url"
player.getTotalTime = lambda: 1000
player.isPlaying = lambda: False


started = []
playback.start = lambda store, provider, show, video, stream, position=None: started.append((video["season"], video["number"]))
backend.resolve = lambda provider, show, video: ("next", True, [])


def play(number, *positions, url="url", action=lambda: None, ended=False):
    video = {"season": 1, "number": number, "episode_id": "e1%d" % number, "title": "T"}
    playing = {"url": url, "provider": "P", "database": player.store.path, "show": SHOW, "video": video}
    service.xbmcgui.Window.return_value.getProperty.return_value = json.dumps(playing)
    player.onAVStarted()
    for position in positions:
        player.getTime = lambda: position
        player.poll()
        if player.next:
            player.next.result()  # Wait for the background lookup, then look again.
            player.poll()
        action()
    (player.onPlayBackEnded if ended else player.onPlayBackStopped)()
    player.queue_next()
    return [(v["season"], v["number"], v["position"]) for _, v in player.store.continue_watching("P")]


assert play(1, 500, url="another video") == [], "videos of other addons are not tracked"
assert play(1, 5) == [], "a few seconds do not count"
assert play(1, 300, 304) == [(1, 1, 304)], "stopping saves the exact position"
assert play(1, 950, 990) == [(1, 2, 0)], "a finished episode offers the next one"
assert play(2, 950) == [(2, 1, 0)], "and moves on to the next season"
assert not started, "stopping by hand never starts the next episode"


def press(choice):
    def action():
        assert player.box, "the box must be visible"
        player.box.choice = choice
        player.poll()
    return action


play(1, 945)
assert not started and not player.box
play(1, 975, action=press("play"))
assert started == [(1, 2)]
play(1, 975, action=press("hide"))
assert started == [(1, 2)] and not player.box
play(2, 998)
assert started == [(1, 2), (2, 1)], "switches by itself near the end"
play(1, 996, ended=True)
assert started[2:] == [(1, 2)], "also when the video ends between two checks"
play(1, 970, ended=True)
addon.getSettingBool.return_value = False
play(1, 998, ended=True)
assert len(started) == 3, "not after a dropped connection, nor when switched off"



def recover(seconds):
    """Runs the service's loop for a while, with a clock that needs no waiting."""
    for _ in range(seconds):
        clock[0] += 1
        player.recover()
        if player.finding:
            player.finding.result()


clock = [time.time()]
service.time = MagicMock(time=lambda: clock[0])
service.xbmcgui.DialogProgress.return_value.iscanceled.return_value = False
started.clear()
play(1, 400, ended=True)
recover(4)
assert started == [(1, 1)], "a stream that breaks off is resumed"
recover(30)
assert len(started) == 1, "time to open"
recover(20)
assert len(started) == 2, "it did not start: again"
play(1, 420)
recover(100)
assert len(started) == 2, "not when the user stops it"
working, backend.resolve = backend.resolve, MagicMock(side_effect=backend.BackendError("down"))
play(1, 600, ended=True)
recover(60)
assert len(started) == 2 and backend.resolve.call_count > 5, "keeps trying while the server is down"
backend.resolve = working
recover(10)
assert len(started) == 3
play(2, 300, ended=True)
player.isPlaying = lambda: True
recover(100)
assert len(started) == 3, "not over another video"
player.isPlaying = lambda: False
player.give_up()
play(2, 500, ended=True)
service.xbmcgui.DialogProgress.return_value.iscanceled.return_value = True
recover(100)
assert not player.lost and len(started) == 3, "until the user cancels"

pauses = []
paused = [False]
player.pause = lambda: (pauses.append(1), paused.__setitem__(0, not paused[0]))
service.xbmc.getCondVisibility.side_effect = lambda condition: paused[0]
player.current = {"url": "u", "position": 283}
player.getTime = lambda: 283
states = [(0, 30), (2, 5), (4, 0), (9, 0), (0, 5), (0, 14), (0, 14)]
seen = []
for waiting, ahead in states:
    backend.buffered = lambda url: {"waiting": waiting, "ahead": ahead, "arriving": False, "lower": None}
    player.hold()
    seen.append(paused[0])
assert seen == [False, False, True, True, True, False, False], "pauses until enough video is ready"

moves = []
player.seekTime = moves.append
player.isPlayingVideo = lambda: True
player.getTotalTime = lambda: 1000
for user, back in ((None, 283), (400, 400)):
    player.current = {"url": "u", "position": 283, "saved": 283, "duration": 1000, "provider": "P", "show": SHOW,
                      "video": {"season": 1, "number": 1, "episode_id": "e11", "title": "T"}}
    player.held = paused[0] = True
    player.getTime = lambda: 420  # Kodi's clock went on during the wait.
    backend.buffered = lambda url: {"waiting": 9, "ahead": 0, "arriving": False, "lower": None}
    player.poll()
    if user:
        player.onPlayBackSeek(user * 1000, 0)
    backend.buffered = lambda url: {"waiting": 0, "ahead": 14, "arriving": True, "lower": None}
    player.poll()
    assert moves.pop() == back and not player.held and not paused[0], "nothing is left out after a wait"
player.getTime = lambda: 500
paused[0] = True
player.hold()
assert paused[0], "the user's own pause is respected"

paused[0] = False
player.current = None
player.held_at = -1000
started.clear()
video = {"season": 1, "number": 1, "episode_id": "e11", "title": "T"}


def slow(seconds, arriving=True, lower=1200000):
    if not player.current:
        player.current = {"url": "u", "provider": "P", "show": SHOW, "video": video, "position": 500, "duration": 1000, "saved": 500}
    backend.buffered = lambda url: {"waiting": 4, "ahead": 0, "arriving": arriving, "lower": lower}
    for _ in range(seconds):
        clock[0] += 1
        if player.current:
            player.poll()
            if player.lowering:
                player.lowering[1].result()


streams = []
playback.start = lambda store, provider, show, video, stream, position=None: streams.append(stream[0])
backend.resolve = lambda provider, show, video: (backend.BASE + "/manifest.m3u8?token=t", True, [])
slow(6)
assert paused[0] and not streams, "a short pause is not enough"
slow(30, arriving=False)
assert not streams, "a lower quality does not help when nothing arrives"
slow(30, lower=None)
assert not streams, "nor is there always one"
slow(5)
assert streams == [backend.BASE + "/manifest.m3u8?token=t&max=1200000"]
player.replaced_at = clock[0]
player.onPlayBackStopped()
player.onPlayBackStopped()
assert player.lost and player.lost["max"] == 1200000, "closing the old stream is not the user stopping"
clock[0] += 10
player.onPlayBackStopped()
assert not player.lost, "this is"
assert backend.limit(streams[0]) == 1200000 and backend.limit(backend.BASE + "/manifest.m3u8?token=t") == 0
paused[0] = player.held = False
slow(4)
assert len(streams) == 2, "short pauses add up"
assert service.affordable(backend.BASE) == 1200000
backend.buffered = lambda url: None
assert service.affordable(streams[0]) == 1200000 and service.affordable(backend.BASE) == 0
player.current = player.lowering = None
player.held = False
backend.buffered = lambda url: None

seeks = []
player.seekTime = seeks.append
backend.marks = lambda provider, show, video: ((60, 90), None)


def intro(setting, *positions, choice=None):
    settings["skip_intro"] = setting
    shown = []
    seeks.clear()

    def action():
        if player.marks:
            player.marks.result()
            player.poll()
        shown.append(bool(player.intro_box))
        if player.intro_box and choice:
            player.intro_box.choice = choice
            player.poll()
    play(1, *positions, action=action)
    assert not player.intro_box and not player.intro and not player.marks
    return shown, list(seeks)


assert intro(0, 70) == ([False], [])
assert intro(1, 50, 70, 89) == ([False, True, False], []), "the button is there only during the intro"
assert intro(1, 70, 75, choice="play") == ([True, False], [90])
assert intro(1, 70, 75, choice="hide") == ([True, False], [])
assert intro(2, 50, 70, 65) == ([False, False, False], [90]), "once: rewinding shows the intro"
backend.marks = lambda provider, show, video: (None, None)
assert intro(2, 70) == ([False], [])
# The intro is known but was never skipped, as when resuming after it. The next episode must start all the same.
from concurrent.futures import Future
player.intro, player.next = (10, 60), Future()
player.next.set_result({"provider": "P", "show": SHOW, "video": video, "poster": None, "stream": ("n", True, []), "at": clock[0]})
player.current = {"url": "u", "provider": "P", "show": SHOW, "video": video, "position": 0, "duration": 1000, "saved": 0}
player.getTime = lambda: 998
streams.clear()
addon.getSettingBool.return_value = True
player.poll()
assert streams == ["n"] and not player.intro


def near(position, credits=None, pause=False):
    """What the "up next" box offers at this point: None, or the label of its second button."""
    paused[0] = pause
    player.current.update(credits=credits, position=position)
    player.getTime = lambda: position
    player.poll()
    player.next and player.next.result()
    player.poll()
    return player.box and ("resume" if player.box.paused else "hide")


player.onPlayBackStopped()
backend.resolve = lambda provider, show, video: ("n", True, [])
player.current = {"url": "u", "provider": "P", "show": SHOW, "video": video, "position": 0, "duration": 1000, "saved": 0}
streams.clear()
assert near(300) is None and near(850) is None
assert near(300, pause=True) == "resume", "a pause offers the next episode at any time"
player.box.choice = "hide"
player.poll()
assert not paused[0] and not player.box and near(301) is None, "resuming closes the box"
assert near(850, credits=840) == "hide", "the credits bring it earlier"
assert not streams, "but a scene after them is not lost"
assert near(300, credits=100) is None, "credits in the first half are a mistake"
assert near(850, credits=840, pause=True) == "resume" and near(851, credits=840) == "hide"
player.box.choice = "hide"
player.poll()
assert near(860, credits=840) is None and near(990, credits=840) is None, "hidden means hidden"
seeks = []
player.seekTime = seeks.append
for speed in (2, 1, 2, 1):
    player.onPlayBackSpeedChanged(speed)
near(500)
player.onPlayBackSpeedChanged(-2)
near(5)
assert seeks == [520, 0], "fast forward and rewind jump, once per press"
near(400, pause=True)
player.box.choice = "play"
player.poll()
assert streams == ["n"]


def watch(number, change=None):
    """Plays an episode where Kodi starts in Italian without subtitles, and returns what was on."""
    state.update(audio=ITA, sub=None)
    service.xbmcgui.Window.return_value.getProperty.return_value = json.dumps(
        {"url": "url", "provider": "P", "database": player.store.path, "show": dict(SHOW, id="tracks"),
         "video": {"season": 1, "number": number, "episode_id": "e", "title": "T"}})
    player.getTime = lambda: 100
    player.onAVStarted()
    player.poll()
    seen = state["audio"], state["sub"]
    state.update(change or {})
    player.poll()
    player.onPlayBackStopped()
    return seen


paused[0] = False
assert watch(1) == (ITA, None) and not player.store.pref("tracks P tv tracks"), "Kodi's own choice is not saved"
watch(1, {"audio": ENG, "sub": SUB})
assert watch(2) == (ENG, SUB), "the next episode keeps audio and subtitles"
watch(2, {"sub": None})
assert watch(3) == (ENG, None), "also when they are turned off"
assert service.same_track(["ita", "Forced"], [["eng", "A"], ["ita", "B"]]) == 1 and service.same_track(["fra", ""], [ITA]) is None

# The next episode does not open: it is tried again, unless the user stops.
starts = []
playback.start = lambda store, provider, show, video, stream, position=None: starts.append((video["number"], position))
following = {"provider": "P", "show": SHOW, "video": dict(video, number=2), "poster": None, "stream": ("n", True, []), "at": clock[0]}


def loop(seconds):
    for _ in range(seconds):
        clock[0] += 1
        player.recover()
        if player.finding:
            player.finding.result()


player.replaced_at = 0
backend.reachable = lambda url: False
service.xbmcgui.DialogProgress.return_value.iscanceled.return_value = False
player.play_next(following)
loop(5)
assert starts == [(2, None)]
for expected in (2, 3):
    player.onPlayBackStopped()
    loop(8)
    assert starts == [(2, None)] * expected, "as long as it takes"
backend.reachable = lambda url: True
player.onPlayBackStopped()
loop(60)
assert len(starts) == 3 and not player.lost

# It breaks off near the end, where the saved position is already 0.
player.current = {"url": "u", "provider": "P", "show": SHOW, "video": video, "position": 950, "duration": 1000, "saved": 950}
starts.clear()
player.onPlayBackEnded()
loop(5)
assert starts == [(1, 950)]
player.give_up()

# Kodi's player dies while it opens a video: Kodi restarts and tries again, then without subtitles, then no more.
restarts, streams, waiting = [], [], [0]
player.isPlaying = lambda: True
backend.buffered = lambda url: {"waiting": waiting[0], "ahead": 20, "arriving": True, "lower": None}
backend.resolve = lambda provider, show, video: ("again", True, ["subtitle"])
clock = [time.time() + 1000]
service.time.time = lambda: clock[0]
service.os._exit = restarts.append


def ask(url):
    raw = json.dumps({"url": url, "provider": "P", "database": player.store.path, "show": SHOW, "video": video})
    service.xbmcgui.Window.return_value.getProperty.return_value = raw
    player.getPlayingFile = lambda: url


def start_video(store, provider, show, video, stream, position=None):
    streams.append(stream[2])
    ask("again%d" % len(streams))


playback.start = start_video


def stuck_loop(seconds):
    for _ in range(seconds):
        clock[0] += 1
        player.unstick()


ask("slow")
waiting[0] = 5
stuck_loop(100)
assert not restarts, "a slow connection is not a dead player"
waiting[0] = 0
known, backend.buffered = backend.buffered, lambda url: None
ask("direct file")
stuck_loop(100)
assert not restarts, "nor is a slow one that cannot be told apart"
backend.buffered = known
ask("dead")
for times in (1, 2, 3):
    stuck_loop(service.OPENING)
    assert len(restarts) == times - 1, "it gets time to start"
    stuck_loop(5)
    assert restarts == [service.RESTART] * times
    player = service.Player()
    player.isPlaying = lambda: False
    player.resume()
    for _ in range(5):
        clock[0] += 1
        player.recover()
        time.sleep(0.02)
    player.isPlaying = lambda: True
    player.getPlayingFile = lambda: "again%d" % len(streams)
assert streams == [["subtitle"], []] and not player.lost
stuck_loop(100)
ask("mine")
player.getPlayingFile = lambda: "from another add-on"
stuck_loop(100)
assert len(restarts) == 3
player.resume()
assert not player.lost, "only once"
update = service.xbmc.executebuiltin
update.reset_mock()
player.isPlaying = lambda: playing
day = None
for hour, yday, playing, expected in ((5, 1, False, 0), (6, 1, True, 0), (6, 1, False, 1), (6, 1, False, 1), (6, 2, False, 2)):
    service.time.localtime = lambda: MagicMock(tm_hour=hour, tm_yday=yday)
    day = service.look_for_updates(player, day)
    assert update.call_count == expected, "once a day, at six, not during a video"

# A window left open during an update: Kodi restarts at the first key, when the TV is surely on.
restarts.clear()
window, idle, playing = ["old"], [1], [False]
service.xbmcgui.Window.return_value.getProperty.side_effect = lambda name: window[0] if name == backend.RUNNING else ""
service.xbmc.getGlobalIdleTime = lambda: idle[0]
player.isPlaying = lambda: playing[0]
long_ago = clock[0] - 100
for window[0], idle[0], playing[0], started_at, expected, why in (
    ("", 1, False, long_ago, False, "no window"),
    (backend.VERSION, 1, False, long_ago, False, "the window is new"),
    ("old", 500, False, long_ago, False, "nobody is there"),
    ("old", 1, True, long_ago, False, "a video is playing"),
    ("old", 1, False, clock[0], False, "other add-ons may be updating"),
    ("old", 1, False, long_ago, True, "restart"),
    ("1", 1, False, long_ago, True, "0.9.2 and older"),
):
    restarts.clear()
    service.replace_old_window(player, started_at)
    assert restarts == [service.RESTART] * expected, why

print("ok")
