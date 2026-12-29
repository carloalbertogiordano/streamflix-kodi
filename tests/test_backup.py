"""Run: python3 tests/test_backup.py"""
import os
import sys
import tempfile
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent.parent / "plugin.video.streamflix"))
import backup
from profiles import Profiles
from store import Store

folder, other = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
target = str(other / "b.zip")
p = Profiles(folder)
p.create("Anna")
p.switch(p.all[1]["id"])
Store(p.database()).set_pref("provider", "A")
Store(p.database("default")).set_pref("provider", "D")
(folder / ".streamflix").mkdir()
(folder / backup.BACKEND).write_text("key=1")
(folder / "settings.xml").write_text('<settings version="2"><setting id="skip_intro">2</setting><setting id="autoplay" default="true">true</setting></settings>')
(folder / "themes.json").write_text("[]")
(folder / "home-A.json").write_text("[]")
backup.save(folder, target)
assert len(zipfile.ZipFile(target).namelist()) == 6, "no caches"

new = Path(tempfile.mkdtemp())
Store(new / "streamflix.db").set_pref("provider", "old")
assert backup.restore(new, target) == {"skip_intro": "2", "autoplay": "true"}
again = Profiles(new)
assert again.current["name"] == "Anna" and Store(again.database()).pref("provider") == "A"
assert Store(again.database("default")).pref("provider") == "D" and (new / backup.BACKEND).read_text() == "key=1"
assert not (new / "settings.xml").exists(), "Kodi writes that one"


def broken(change):
    bad = str(other / "bad.zip")
    with zipfile.ZipFile(target) as old, zipfile.ZipFile(bad, "w") as out:
        for name in old.namelist():
            data = change(name, old.read(name))
            if data is not None:
                out.writestr(name, data)
    return bad


(other / "text.zip").write_text("not a zip")
whole = Path(target).read_bytes()
(other / "half.zip").write_bytes(whole[:len(whole) // 2])
for bad in (str(other / "text.zip"), str(other / "half.zip"), str(other / "missing.zip"),
            broken(lambda name, data: None if name == "profiles.json" else data),
            broken(lambda name, data: b'{"profiles": [], "active": "x"}' if name == "profiles.json" else data),
            broken(lambda name, data: b"junk" * 999 if name == "streamflix.db" else data)):
    try:
        backup.restore(new, bad)
        raise AssertionError("must refuse " + bad)
    except backup.BackupError:
        assert Store(new / "streamflix.db").pref("provider") == "D" and Profiles(new).current["name"] == "Anna", "nothing changed"
evil = str(other / "evil.zip")
with zipfile.ZipFile(target) as old, zipfile.ZipFile(evil, "w") as out:
    for name in old.namelist():
        out.writestr(name, old.read(name))
    out.writestr("../outside.db", "x")
    out.writestr("service.py", "x")
backup.restore(new, evil)
assert not (new.parent / "outside.db").exists() and not (new / "service.py").exists(), "only the files of a backup"
assert sorted(os.listdir(new)) == sorted([".streamflix", "profiles.json", "themes.json", "streamflix.db", os.path.basename(again.database())])
print("ok")
