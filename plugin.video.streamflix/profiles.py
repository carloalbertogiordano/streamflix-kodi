"""Who is watching. Each profile has its own database, so nothing else needs to know about profiles."""
import hashlib
import json
import os
import uuid

COLORS = [  # StreamFlix's palette.
    "FF1E88E5", "FF43A047", "FFE53935", "FFFB8C00", "FF8E24AA", "FF00ACC1", "FFD81B60", "FF3949AB", "FF6D4C41", "FF546E7A",
    "FF00897B", "FF7CB342", "FFC0CA33", "FFFDD835", "FFFFB300", "FFF4511E", "FF5E35B1", "FF039BE5", "FFEC407A", "FFAD1457",
]
NAME_LENGTH = 30


class Profiles:
    def __init__(self, folder, default_name="Default"):
        self.folder = folder
        self.path = os.path.join(folder, "profiles.json")
        self.all = [{"id": "default", "name": default_name, "color": COLORS[0]}]
        self.active = "default"
        if os.path.exists(self.path):
            with open(self.path) as file:
                saved = json.load(file)
            self.all, self.active = saved["profiles"], saved["active"]

    def save(self):
        with open(self.path + ".tmp", "w") as file:
            json.dump({"profiles": self.all, "active": self.active}, file)
        os.replace(self.path + ".tmp", self.path)

    @property
    def current(self):
        return next(p for p in self.all if p["id"] == self.active)

    def database(self, id=None):
        id = id or self.active
        return os.path.join(self.folder, "streamflix.db" if id == "default" else "streamflix-%s.db" % id)

    def switch(self, id):
        self.active = id
        self.save()

    def create(self, name):
        self.all.append({"id": uuid.uuid4().hex, "name": name[:NAME_LENGTH], "color": COLORS[len(self.all) % len(COLORS)]})
        self.save()

    @staticmethod
    def digest(profile, pin):
        # shortcut: keeps the PIN out of plain sight only. Whoever can read these files can also remove it.
        return hashlib.sha256((profile["id"] + pin).encode()).hexdigest()

    def set_pin(self, profile, pin):
        """An empty one removes it."""
        profile.pop("pin", None)
        if pin:
            profile["pin"] = self.digest(profile, pin)
        self.save()

    def delete(self, profile):
        """Deletes the profile and everything it remembers. The last one cannot be deleted."""
        if len(self.all) == 1:
            return False
        self.all.remove(profile)
        if self.active == profile["id"]:
            self.active = self.all[0]["id"]
        self.save()
        if os.path.exists(self.database(profile["id"])):
            os.remove(self.database(profile["id"]))
        return True
