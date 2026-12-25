"""What the user picked, watched and liked. One SQLite file, everything kept per provider like in StreamFlix."""
import json
import sqlite3
import time
from contextlib import closing

WATCHED_FROM = 0.9  # Same threshold as StreamFlix.

SCHEMA = """
CREATE TABLE IF NOT EXISTS prefs (name TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS shows (
    provider TEXT, type TEXT, id TEXT, title TEXT, poster TEXT, banner TEXT, favorite_at REAL,
    PRIMARY KEY (provider, type, id)
);
-- A movie is stored as season 0, number 0. engaged_at is set while the video belongs to "Continue watching".
CREATE TABLE IF NOT EXISTS videos (
    provider TEXT, type TEXT, show_id TEXT, season INTEGER, number INTEGER, episode_id TEXT, title TEXT,
    position REAL NOT NULL DEFAULT 0, duration REAL NOT NULL DEFAULT 0, watched_at REAL, engaged_at REAL,
    PRIMARY KEY (provider, type, show_id, season, number)
);
"""

# To "shows", after version 0.2.0. "played" is the last video started, as JSON.
ADDED_COLUMNS = [("played_at", "REAL"), ("played", "TEXT"), ("favorite_rank", "INTEGER")]
SORTS = {  # StreamFlix's names. By hand, new favorites go last.
    "manual": "favorite_rank IS NULL, favorite_rank, favorite_at DESC",
    "recent": "favorite_at DESC",
    "title_asc": "title COLLATE NOCASE",
    "title_desc": "title COLLATE NOCASE DESC",
}
RECENT = 10  # Movies, and as many series. StreamFlix's own limit.


def movie(show):
    return {"season": 0, "number": 0, "episode_id": None, "title": show["title"]}


def episode(season, data):
    return {"season": season, "number": data["number"], "episode_id": data["id"], "title": data.get("title")}


class Store:
    def __init__(self, path):
        self.path = path
        with self._open() as db:
            db.executescript(SCHEMA)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(shows)")}
            for name, kind in ADDED_COLUMNS:
                if name not in columns:
                    db.execute("ALTER TABLE shows ADD COLUMN %s %s" % (name, kind))

    def _open(self):
        # A connection per call: the interface and the service are separate interpreters.
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return _Transaction(db)

    def pref(self, name):
        with self._open() as db:
            row = db.execute("SELECT value FROM prefs WHERE name = ?", (name,)).fetchone()
        return row["value"] if row else None

    def set_pref(self, name, value):
        with self._open() as db:
            db.execute("INSERT OR REPLACE INTO prefs VALUES (?, ?)", (name, value))

    @staticmethod
    def _save_show(db, provider, show):
        db.execute(
            """INSERT INTO shows (provider, type, id, title, poster, banner) VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT DO UPDATE SET title = excluded.title, poster = COALESCE(excluded.poster, poster),
                                         banner = COALESCE(excluded.banner, banner)""",
            (provider, show["type"], show["id"], show["title"], show.get("poster"), show.get("banner")),
        )

    @staticmethod
    def _save_video(db, provider, show, video, **values):
        key = (provider, show["type"], show["id"], video["season"], video["number"])
        db.execute(
            """INSERT INTO videos (provider, type, show_id, season, number, episode_id, title)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT DO UPDATE SET episode_id = excluded.episode_id, title = excluded.title""",
            key + (video["episode_id"], video["title"]),
        )
        db.execute(
            "UPDATE videos SET %s WHERE provider = ? AND type = ? AND show_id = ? AND season = ? AND number = ?"
            % ", ".join(name + " = ?" for name in values),
            tuple(values.values()) + key,
        )

    def toggle_favorite(self, provider, show):
        with self._open() as db:
            self._save_show(db, provider, show)
            db.execute(
                """UPDATE shows SET favorite_at = CASE WHEN favorite_at IS NULL THEN ? END, favorite_rank = NULL
                   WHERE provider = ? AND type = ? AND id = ?""",
                (time.time(), provider, show["type"], show["id"]),
            )

    def played(self, provider, show, video):
        with self._open() as db:
            self._save_show(db, provider, show)
            db.execute("UPDATE shows SET played_at = ?, played = ? WHERE provider = ? AND type = ? AND id = ?",
                       (time.time(), json.dumps(video), provider, show["type"], show["id"]))

    def recently_watched(self, provider):
        """(show, last video) pairs, latest first."""
        with self._open() as db:
            rows = [row for type in ("movie", "tv") for row in db.execute(
                """SELECT * FROM shows WHERE provider = ? AND type = ? AND played_at IS NOT NULL
                   ORDER BY played_at DESC LIMIT ?""", (provider, type, RECENT))]
        return [(dict(r), json.loads(r["played"])) for r in sorted(rows, key=lambda r: -r["played_at"])]

    def forget_played(self, provider, show=None):
        """Removes one show, or all of them, from "Recently watched"."""
        with self._open() as db:
            db.execute("UPDATE shows SET played_at = NULL WHERE provider = ?" + (" AND type = ? AND id = ?" if show else ""),
                       (provider, show["type"], show["id"]) if show else (provider,))

    def favorites(self, provider, sort="recent"):
        with self._open() as db:
            rows = db.execute(
                "SELECT * FROM shows WHERE provider = ? AND favorite_at IS NOT NULL ORDER BY " + SORTS[sort], (provider,)
            ).fetchall()
        return [dict(row) for row in rows]

    def move_favorite(self, provider, show, position):
        """Puts a favorite at `position` among those of its type."""
        ids = [s["id"] for s in self.favorites(provider, "manual") if s["type"] == show["type"]]
        ids.remove(show["id"])
        ids.insert(position, show["id"])
        with self._open() as db:
            db.executemany("UPDATE shows SET favorite_rank = ? WHERE provider = ? AND type = ? AND id = ?",
                           [(rank, provider, show["type"], id) for rank, id in enumerate(ids)])

    def progress(self, provider, show, video, position, duration):
        """Returns True once the video counts as watched."""
        now = time.time()
        watched = duration > 0 and position >= duration * WATCHED_FROM
        with self._open() as db:
            self._save_show(db, provider, show)
            if watched:
                self._save_video(db, provider, show, video, position=0, duration=duration, watched_at=now, engaged_at=None)
            else:
                self._save_video(db, provider, show, video, position=position, duration=duration, watched_at=None, engaged_at=now)
        return watched

    def queue(self, provider, show, video):
        """Offers a not yet started episode in "Continue watching"."""
        with self._open() as db:
            self._save_show(db, provider, show)
            self._save_video(db, provider, show, video, position=0, watched_at=None, engaged_at=time.time())

    def mark(self, provider, show, videos, watched):
        with self._open() as db:
            self._save_show(db, provider, show)
            for video in videos:
                self._save_video(db, provider, show, video, position=0, engaged_at=None,
                                 watched_at=time.time() if watched else None)

    def forget(self, provider, show):
        """Removes a movie or a whole series from "Continue watching", keeping what was watched."""
        with self._open() as db:
            db.execute(
                "UPDATE videos SET position = 0, engaged_at = NULL WHERE provider = ? AND type = ? AND show_id = ?",
                (provider, show["type"], show["id"]),
            )

    def continue_watching(self, provider):
        """(show, video) pairs, latest first, one per show."""
        with self._open() as db:
            rows = db.execute(
                """SELECT v.*, s.title AS show_title, s.poster, s.banner, MAX(v.engaged_at)
                   FROM videos v JOIN shows s ON s.provider = v.provider AND s.type = v.type AND s.id = v.show_id
                   WHERE v.provider = ? AND v.engaged_at IS NOT NULL
                   GROUP BY v.type, v.show_id ORDER BY v.engaged_at DESC""",
                (provider,),
            ).fetchall()
        return [
            ({"type": r["type"], "id": r["show_id"], "title": r["show_title"], "poster": r["poster"], "banner": r["banner"]},
             dict(r))
            for r in rows
        ]

    def videos(self, provider, show):
        """What is known about a show, by (season, number)."""
        with self._open() as db:
            rows = db.execute(
                "SELECT * FROM videos WHERE provider = ? AND type = ? AND show_id = ?", (provider, show["type"], show["id"])
            ).fetchall()
        return {(r["season"], r["number"]): dict(r) for r in rows}

    def badges(self, provider):
        """(favorite shows, watched movies, movie progress 0-1), for drawing any list of shows."""
        with self._open() as db:
            favorites = db.execute("SELECT type, id FROM shows WHERE provider = ? AND favorite_at IS NOT NULL", (provider,)).fetchall()
            movies = db.execute("SELECT * FROM videos WHERE provider = ? AND type = 'movie'", (provider,)).fetchall()
        return (
            {(r["type"], r["id"]) for r in favorites},
            {r["show_id"] for r in movies if r["watched_at"]},
            {r["show_id"]: r["position"] / r["duration"] for r in movies if r["position"] and r["duration"]},
        )


class _Transaction:
    """Commits or rolls back, then closes. sqlite3's own context manager leaves the connection open."""

    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.__enter__()
        return self.db

    def __exit__(self, *error):
        with closing(self.db):
            return self.db.__exit__(*error)
