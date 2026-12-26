"""Run: python3 tests/test_profiles.py"""
import os
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent.parent / "plugin.video.streamflix"))
from profiles import Profiles
from store import Store

folder = tempfile.mkdtemp()
p = Profiles(folder)
assert p.current["name"] == "Default" and p.database().endswith("/streamflix.db"), "the existing history stays with the first profile"
assert not p.delete(p.current)
Store(p.database()).set_pref("provider", "A")
p.create("Anna")
anna = p.all[1]
p.switch(anna["id"])
assert Store(p.database()).pref("provider") is None
again = Profiles(folder)
assert again.current == anna and anna["color"] != again.all[0]["color"]
removed = again.database()
assert again.delete(again.current) and again.active == "default" and not os.path.exists(removed)
assert Store(Profiles(folder).database()).pref("provider") == "A"

p = Profiles(folder)
p.create("Bruno")
bruno = p.all[1]
p.set_pin(bruno, "1234")
saved = Profiles(folder).all[1]
assert saved["pin"] == p.digest(saved, "1234") != p.digest(saved, "1235") and "1234" not in Path(p.path).read_text()
p.set_pin(bruno, "")
assert "pin" not in Profiles(folder).all[1]
print("ok")
