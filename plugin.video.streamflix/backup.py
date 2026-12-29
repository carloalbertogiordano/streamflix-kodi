"""Everything the add-on remembers, in one zip file."""
import json
import os
import re
import shutil
import sqlite3
import tempfile
import xml.etree.ElementTree as ElementTree
import zipfile
import zlib
from contextlib import closing

SETTINGS = "settings.xml"  # Kodi's own file, so restore() only reads it.
BACKEND = ".streamflix/preferences.properties"
FILES = re.compile(r"(profiles|themes)\.json|streamflix(-[0-9a-f]{32})?\.db|" + re.escape(BACKEND))


class BackupError(Exception):
    pass


def save(folder, target):
    names = ["profiles.json", "themes.json", SETTINGS, BACKEND] + [n for n in os.listdir(folder) if n.endswith(".db") and FILES.fullmatch(n)]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zip, tempfile.TemporaryDirectory() as temp:
        for name in names:
            path = os.path.join(folder, name)
            if not os.path.exists(path):
                continue
            if name.endswith(".db"):  # The service may be writing to it.
                copy = os.path.join(temp, name)
                with closing(sqlite3.connect(path)) as db, closing(sqlite3.connect(copy)) as out:
                    db.backup(out)
                path = copy
            zip.write(path, name)


def restore(folder, source):
    """Replaces the current data, once the whole backup has been checked. Returns Kodi's settings as {id: text}."""
    temp = tempfile.mkdtemp(dir=folder)
    try:
        with zipfile.ZipFile(source) as zip:
            names = [n for n in zip.namelist() if FILES.fullmatch(n)]
            for name in names:
                zip.extract(name, temp)
            settings = zip.read(SETTINGS) if SETTINGS in zip.namelist() else b"<settings/>"
        with open(os.path.join(temp, "profiles.json")) as file:
            saved = json.load(file)
        if saved["active"] not in [p["id"] for p in saved["profiles"] if p["name"] and p["color"]]:
            raise ValueError("no active profile")
        for name in names:
            if name.endswith(".db"):
                with closing(sqlite3.connect(os.path.join(temp, name))) as db:
                    db.execute("SELECT count(*) FROM videos").fetchone()
        settings = {s.get("id"): s.text or "" for s in ElementTree.fromstring(settings).iter("setting")}
        for name in names:
            os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
            os.replace(os.path.join(temp, name), os.path.join(folder, name))
        return settings
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, zlib.error, sqlite3.Error, ElementTree.ParseError) as e:
        raise BackupError(str(e))
    finally:
        shutil.rmtree(temp, ignore_errors=True)
