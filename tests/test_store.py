"""Run: python3 tests/test_store.py"""
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent.parent / "plugin.video.streamflix"))
from store import Store, episode, movie

path = tempfile.mkdtemp() + "/s.db"
s = Store(path)
FILM = {"type": "movie", "id": "1", "title": "Nosferatu", "poster": "p"}
SHOW = {"type": "tv", "id": "1", "title": "Serie"}
E1, E2, E3 = (episode(1, {"number": n, "id": "e%d" % n}) for n in (1, 2, 3))
titles = lambda p="P": [(show["title"], v["season"], v["number"]) for show, v in s.continue_watching(p)]

s.set_pref("provider", "P")
assert Store(path).pref("provider") == "P" and s.pref("missing") is None

assert not s.progress("P", FILM, movie(FILM), 100, 1000)
assert not s.progress("P", SHOW, E1, 10, 100)
assert titles() == [("Serie", 1, 1), ("Nosferatu", 0, 0)] and titles("other") == []
assert s.badges("P")[2] == {"1": 0.1}, "a series with the same id must not mix with the movie"

assert s.progress("P", SHOW, E1, 90, 100), "90% counts as watched"
assert titles() == [("Nosferatu", 0, 0)]
s.queue("P", SHOW, E2)
assert titles()[0] == ("Serie", 1, 2)
assert not s.progress("P", SHOW, E2, 5, 0), "an unknown duration is never watched"
s.progress("P", SHOW, E3, 50, 100)
assert titles()[0] == ("Serie", 1, 3) and len(titles()) == 2, "one card per series, the latest"

s.forget("P", SHOW)
assert titles() == [("Nosferatu", 0, 0)] and s.videos("P", SHOW)[1, 1]["watched_at"]

s.mark("P", SHOW, [E1, E2, E3], True)
assert all(v["watched_at"] for v in s.videos("P", SHOW).values())
s.mark("P", SHOW, [E1, E2], False)
assert [k for k, v in s.videos("P", SHOW).items() if v["watched_at"]] == [(1, 3)]

s.played("P", FILM, movie(FILM))
s.played("P", SHOW, E1)
s.played("P", SHOW, E2)
recent = lambda: [(show["title"], v["number"]) for show, v in s.recently_watched("P")]
assert recent() == [("Serie", 2), ("Nosferatu", 0)]
s.forget_played("P", SHOW)
assert recent() == [("Nosferatu", 0)] and s.recently_watched("other") == []
s.forget_played("P")
assert recent() == []

# A database made by version 0.2.0 gets the new columns.
import sqlite3
old = sqlite3.connect(path + "-old")
old.execute("CREATE TABLE shows (provider TEXT, type TEXT, id TEXT, title TEXT, poster TEXT, banner TEXT, favorite_at REAL, PRIMARY KEY (provider, type, id))")
old.execute("INSERT INTO shows VALUES ('P', 'movie', '1', 'Old', NULL, NULL, 5)")
old.commit()
upgraded = Store(path + "-old")
upgraded.played("P", FILM, movie(FILM))
assert upgraded.favorites("P") and len(upgraded.recently_watched("P")) == 1

s.toggle_favorite("P", FILM)
s.progress("P", dict(FILM, poster=None), movie(FILM), 950, 1000)
favorite = s.favorites("P")
assert len(favorite) == 1 and favorite[0]["poster"] == "p", "progress must keep favorite and poster"
assert s.badges("P") == ({("movie", "1")}, {"1"}, {})
s.toggle_favorite("P", FILM)
assert s.favorites("P") == []

films = [dict(FILM, id=str(n), title=t) for n, t in ((1, "beta"), (2, "Alfa"), (3, "Gamma"))]
for film in films:
    s.toggle_favorite("F", film)
s.toggle_favorite("F", SHOW)
order = lambda sort: "".join(f["title"][0].lower() for f in s.favorites("F", sort) if f["type"] == "movie")
assert (order("recent"), order("title_asc"), order("title_desc"), order("manual")) == ("gab", "abg", "gba", "gab")
s.move_favorite("F", films[2], 2)
assert (order("manual"), order("recent")) == ("abg", "gab")
s.toggle_favorite("F", films[1])
s.toggle_favorite("F", films[1])
assert order("manual") == "bga", "added again, it goes last"
print("ok")
