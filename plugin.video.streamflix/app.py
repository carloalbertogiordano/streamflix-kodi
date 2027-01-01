"""StreamFlix's TV interface as a Kodi window."""
import os
import re
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

import backend
import backup
import playback
import themes
from backend import tr
from menu import select
from playback import episode_title
from profiles import COLORS, NAME_LENGTH, Profiles
from store import Store, episode, movie

SIDEBAR, HERO_BUTTON, WATCH_BUTTON, FAVORITE_BUTTON, TRAILER_BUTTON, TO_CONTENT = 10, 201, 301, 302, 303, 99
GRID, EPISODES, PROVIDERS, PROFILES, FIRST_ROW, ROWS = 400, 500, 600, 700, 2000, 24
SKINS = [("", "Classic"), ("cinema", "Cinema"), ("light", "Light, for devices with little memory")]  # One XML file each.
HERO_SECONDS = 8
SKIP_INTRO = ("Never", "Show a button", "Always")  # In the order of settings.xml.
LEARNED = ("overview", "logo", "banner", "released", "rating", "runtime")
SEARCHES = 4  # Providers searched at the same time, to spare memory.

DNS = [  # StreamFlix's own list.
    (tr("System DNS"), ""),
    ("Google", "https://dns.google/dns-query"),
    ("Cloudflare", "https://cloudflare-dns.com/dns-query"),
    ("OpenDNS", "https://doh.opendns.com/dns-query"),
    ("Quad9", "https://dns.quad9.net/dns-query"),
    ("CleanBrowsing (Family Filter)", "https://doh.cleanbrowsing.org/doh/family-filter/"),
    ("AdGuard", "https://dns.adguard-dns.com/dns-query"),
    ("DNS4EU", "https://unfiltered.joindns4.eu/dns-query"),
    ("FDN", "https://ns0.fdn.fr/dns-query"),
]

SECTIONS = [
    ("profile", tr("Profile"), ""),
    ("provider", tr("Change provider"), ""),
    ("search", tr("Search"), "ic_menu_search.png"),
    ("home", tr("Home"), "ic_menu_home.png"),
    ("movies", tr("Movies"), "ic_menu_movie.png"),
    ("tvshows", tr("TV series"), "ic_menu_tv.png"),
    ("genres", tr("Genres"), "genres.png"),
    ("favorites", tr("Favorites"), "ic_favorite_enable.png"),
    ("settings", tr("Settings"), "ic_menu_settings.png"),
]


def year(show):
    """Some providers put other numbers there."""
    found = re.match(r"\d{4}", show.get("released") or "")
    return found[0] if found else ""


def meta(show):
    parts = [tr("Movie") if show["type"] == "movie" else tr("TV series"), year(show)]
    if show.get("runtime"):
        parts.append("%d min" % show["runtime"])
    if show.get("rating"):
        parts.append("%.1f/10" % show["rating"])
    return "     ".join(p for p in parts if p)


def episode_info(video):
    return "S%d E%d  %s" % (video["season"], video["number"], episode_title(video))


def bar(fraction):
    return "progress%d.png" % min(20, max(1, round(fraction * 20))) if fraction else ""


def progress(video):
    return bar(video["position"] / video["duration"]) if video and video["position"] and video["duration"] else ""


class Card:
    """Something selectable: a show, a season, or a playable video when `video` is set."""

    def __init__(self, show, label, label2="", video=None, season=None, poster=None, plot="", recent=False,
                 provider=None):
        self.show, self.label, self.label2, self.video, self.season = show, label, label2, video, season
        self.poster, self.plot, self.recent = poster or show.get("poster") or show.get("banner"), plot, recent
        self.provider = provider  # Only when it may not be the current one.

    @classmethod
    def of(cls, show, provider=None):
        """Also takes a person, as made by person_card()."""
        return cls(show, show["title"], year(show), provider=provider)


def person_card(person):
    return Card.of({"type": "person", "id": person["id"], "title": person["name"], "poster": person.get("image")})


class App(xbmcgui.WindowXML):
    def start(self, skin="", unlocked=False):
        """Returns True if the window has to open again, in another skin."""
        self.skin, self.changing_skin = skin, False
        self.lock = threading.RLock()
        self.closed = threading.Event()
        self.profiles = Profiles(backend.PROFILE, tr("Default"))
        self.open_profile()
        self.locked = self.locked and not unlocked
        self.providers = []
        self.player = xbmc.Player()
        self.pages = []  # The back stack. Each page is a dict with at least "view".
        self.cards = {}  # Cards shown by each list, by control id.
        self.hero = 0
        self.described = None  # The card described on top of the page, in Cinema.
        self.learned = {}  # What lists leave out, by (provider, type, id).
        self.token = None
        self.moving = None  # (list id, show) while a favorite is being moved.
        self.ready = False
        self.doModal()
        self.closed.set()
        return self.changing_skin

    def open_profile(self):
        self.store = Store(self.profiles.database())
        self.provider = self.store.pref("provider")
        self.locked = "pin" in self.profiles.current
        self.draw_theme()

    def draw_theme(self):
        for name, color in themes.properties(self.store.pref("theme")).items():
            xbmcgui.Window(10000).setProperty(name, color)

    # Kodi callbacks

    def onInit(self):
        with self.lock:
            if self.ready:  # Kodi calls this again when the video closes.
                self.restore()
                return
            self.ready = True
            self.fill_sidebar()
            threading.Thread(target=self.follow_focus if self.skin == "cinema" else self.rotate_hero, daemon=True).start()
            self.load(lambda: backend.api("providers"), self.on_providers)

    def onFocus(self, id):
        if id == TO_CONTENT:
            self.focus_content()

    def onAction(self, action):
        with self.lock:
            id = action.getId()
            if self.moving and self.move_favorite(id):
                return
            if id in (xbmcgui.ACTION_NAV_BACK, xbmcgui.ACTION_PREVIOUS_MENU):
                self.back()
            elif id == xbmcgui.ACTION_CONTEXT_MENU:
                self.options()
            elif self.getFocusId() == HERO_BUTTON and id == xbmcgui.ACTION_MOVE_RIGHT:
                self.show_hero(self.hero + 1)
            else:
                self.load_more(self.getFocusId())

    def onClick(self, id):
        with self.lock:
            if self.moving:
                self.end_moving()
            elif id == SIDEBAR:
                self.open_section(SECTIONS[self.getControl(id).getSelectedPosition()][0])
            elif id == HERO_BUTTON:
                self.open(Card.of(self.page["hero"][self.hero]))
            elif id == WATCH_BUTTON:
                self.play(self.page["watch"])
            elif id == FAVORITE_BUTTON:
                self.store.toggle_favorite(self.provider, self.page["show"])
                self.draw_detail()
            elif id == PROFILES:
                self.choose_profile(self.getControl(id).getSelectedPosition())
            elif id == TRAILER_BUTTON:
                self.play_trailer(self.page["show"]["trailer"])
            elif id == PROVIDERS:
                self.choose_provider(self.providers[self.getControl(id).getSelectedPosition()])
            else:
                card = self.selected(id)
                if card:
                    self.open(card)

    # Loading

    def load(self, work, done):
        """Runs `work` in the background, then `done` with its result, unless the user moved on."""
        self.token = token = object()
        self.setProperty("busy", "1")

        def run():
            result = error = None
            try:
                result = work()
            except backend.BackendError as e:
                error = str(e)
            except Exception:
                xbmc.log("StreamFlix: " + traceback.format_exc(), xbmc.LOGERROR)
                error = tr("Unexpected error")
            with self.lock:
                if token is not self.token or self.closed.is_set():
                    return
                self.setProperty("busy", "")
                if error is None:
                    done(result)
                else:
                    self.notify(error)
                    if not self.pages:
                        self.focus(SIDEBAR)

        threading.Thread(target=run, daemon=True).start()

    def notify(self, message):
        xbmc.log("StreamFlix: %s" % message, xbmc.LOGERROR)
        xbmcgui.Dialog().notification("StreamFlix", message, xbmcgui.NOTIFICATION_ERROR)

    # Navigation

    @property
    def page(self):
        return self.pages[-1] if self.pages else {"view": ""}

    def push(self, page, reset=False):
        self.remember_focus()
        self.pages = [page] if reset else self.pages + [page]
        self.draw()

    def back(self):
        if self.getProperty("busy"):
            self.token = None
            self.setProperty("busy", "")
        elif len(self.pages) > 1:
            self.pages.pop()
            self.draw()
            page = self.page
            if page["view"] == "detail" and "person" not in page:  # Episodes may have been marked in the season page.
                self.load(lambda: self.next_to_watch(page["show"]), lambda watch: (page.update(watch=watch), self.draw_watch()))
        elif self.getFocusId() != SIDEBAR:
            self.focus(SIDEBAR)
        else:
            self.close()

    def open_section(self, section):
        if self.locked:
            section = "profile"
        if section == "provider" and not self.providers:  # It did not load at the start.
            self.load(lambda: backend.api("providers"), self.on_providers)
        elif section == "provider":
            self.push({"view": "providers", "section": section})
        elif section == "profile":
            self.push({"view": "profiles", "section": section})
        elif section == "settings":
            self.settings()
        elif not self.provider:
            self.notify(tr("Choose a provider first"))
        elif section == "home":
            self.load(lambda: backend.home(self.provider), self.on_home)
        elif section == "favorites":
            self.push({"view": "home", "section": section, "hero": [], "favorites": True}, reset=True)
        elif section == "search":
            query = xbmcgui.Dialog().input(tr("Search"))
            everywhere = query and self.search_everywhere()
            if everywhere:
                self.search_all(query, everywhere)
            elif query and everywhere is not None:
                self.open_grid(section, tr("Results for “%s”") % query, "search", q=query)
        elif section == "genres":
            self.load(lambda: backend.api("genres", provider=self.provider), self.choose_genre)
        else:
            self.open_grid(section, dict((s[0], s[1]) for s in SECTIONS)[section], section)

    def open_grid(self, section, title, path, **params):
        """A page of titles, with more of them as the user scrolls."""
        provider = self.provider

        def more(number):
            found = backend.api(path, provider=provider, page=number, **params)
            return found["items"] if path == "genre" else found

        self.load(lambda: more(1), lambda shows: self.push({"view": "grid", "section": section, "shows": shows, "title": title,
                                                            "more": more, "number": 1}, reset=True))

    def choose_genre(self, genres):
        if not genres:
            return self.inform(tr("No genres in this provider"))
        picked = select(tr("Genres"), [g["name"] for g in genres])
        if picked >= 0:
            self.open_grid("genres", genres[picked]["name"], "genre", id=genres[picked]["id"])

    def search_everywhere(self):
        """The providers to search, none for just the current one, or None if the user goes back."""
        similar = self.similar(self.provider)
        if len(similar) < 2:
            return []
        picked = select(tr("Search in"), [self.provider, tr("All %d providers in this language") % len(similar)],
                        current=1 if self.store.pref("search_all") else 0)
        if picked < 0:
            return None
        self.store.set_pref("search_all", "1" if picked else "")
        return similar if picked else []

    def similar(self, provider):
        """The providers of the same kind and language, this one included. Empty if the list did not load."""
        current = next((p for p in self.providers if p["name"] == provider), None)
        return [p["name"] for p in self.providers if current and p["language"] == current["language"] and p["iptv"] == current["iptv"]]

    def search_all(self, query, providers):
        """One row per provider, added below the others as soon as it answers, so nothing moves under the cursor."""
        page = {"view": "home", "section": "search", "hero": [], "results": [], "status": tr("Searching…")}
        self.push(page, reset=True)
        missing = list(providers)
        failed = []

        def search(provider):
            shows = []
            try:
                shows = backend.api("search", provider=provider, q=query)
            except backend.BackendError as e:
                xbmc.log("StreamFlix: search in %s: %s" % (provider, e), xbmc.LOGWARNING)
                failed.append(provider)
            with self.lock:
                missing.remove(provider)
                if shows:
                    page["results"].append((provider, shows))
                page["status"] = "" if page["results"] else tr("Searching…") if missing else tr("No results")
                if self.page is not page or self.closed.is_set():
                    return
                self.setProperty("empty", page["status"])
                if shows and len(page["results"]) <= ROWS:
                    self.fill_row(len(page["results"]) - 1, *self.result_row(provider, shows))
                    if len(page["results"]) == 1 and self.getFocusId() == SIDEBAR:
                        self.focus(FIRST_ROW)
                if failed and not missing:
                    self.inform(tr("No answer from: %s") % ", ".join(failed))

        executor = ThreadPoolExecutor(SEARCHES)
        for provider in providers:
            executor.submit(search, provider)
        executor.shutdown(wait=False)

    @staticmethod
    def result_row(provider, shows):
        return "%s  •  %d" % (provider, len(shows)), [Card.of(s, provider) for s in shows]

    def on_providers(self, providers):
        language = xbmc.getLanguage(xbmc.ISO_639_1)
        self.providers = sorted(providers, key=lambda p: (p["language"] != language, p["language"]))
        self.enter()

    def enter(self):
        """Goes to the home page, or to the provider choice when there is none yet."""
        self.locked = self.locked and not self.unlock(self.profiles.current)
        if skin_of(self.store) != self.skin and not self.locked:
            self.changing_skin = True
            return self.close()
        self.fill_sidebar()
        if any(p["name"] == self.provider for p in self.providers):
            self.open_section("home")
        else:
            self.provider = None
            self.open_section("provider")

    def choose_provider(self, provider):
        self.use_provider(provider["name"])
        self.open_section("home")

    def use_provider(self, name):
        self.provider = name
        self.store.set_pref("provider", name)
        self.fill_sidebar()

    def choose_profile(self, position):
        if position == len(self.profiles.all):
            name = xbmcgui.Dialog().input(tr("New profile")).strip()
            if name:
                self.profiles.create(name)
                self.draw()
        else:
            self.switch_profile(self.profiles.all[position]["id"])

    def switch_profile(self, id):
        if id == self.profiles.active and not self.locked:
            return self.open_section("home")
        if self.unlock(next(p for p in self.profiles.all if p["id"] == id)):
            self.profiles.switch(id)
            self.open_profile()
            self.locked = False
            self.enter()

    def unlock(self, profile):
        """Asks for the PIN of the profile, if it has one."""
        if "pin" not in profile:
            return True
        typed = self.ask_pin(tr("PIN of %s") % profile["name"])
        if typed and self.profiles.digest(profile, typed) != profile["pin"]:
            self.inform(tr("Wrong PIN"))
            return False
        return bool(typed)

    @staticmethod
    def ask_pin(heading):
        return xbmcgui.Dialog().numeric(0, heading, "", True)

    def change_pin(self, profile):
        pin = "" if "pin" in profile else self.ask_pin(tr("New PIN"))
        if pin and self.ask_pin(tr("Repeat the PIN")) != pin:
            return self.inform(tr("The two PINs are different"))
        self.profiles.set_pin(profile, pin)

    def profile_options(self):
        position = self.getControl(PROFILES).getSelectedPosition()
        if position == len(self.profiles.all):
            return
        profile = self.profiles.all[position]
        labels = [tr("Switch to this profile"), tr("Rename"), tr("Change color"),
                  tr("Remove PIN") if "pin" in profile else tr("Lock with a PIN"), tr("Delete")]
        picked = select(profile["name"], labels if len(self.profiles.all) > 1 else labels[:-1])
        if picked > 0 and not self.unlock(profile):
            return
        if picked == 0:
            self.switch_profile(profile["id"])
        elif picked == 1:
            name = xbmcgui.Dialog().input(tr("Rename profile"), profile["name"]).strip()
            if name:
                profile["name"] = name[:NAME_LENGTH]
        elif picked == 2:
            color = select(tr("Profile color"), ["[COLOR %s]██████[/COLOR]" % c for c in COLORS],
                           current=COLORS.index(profile["color"]))
            if color >= 0:
                profile["color"] = COLORS[color]
        elif picked == 3:
            self.change_pin(profile)
        elif picked == 4 and xbmcgui.Dialog().yesno(tr("Delete profile"), tr("Are you sure you want to delete “%s”?") % profile["name"]):
            was_active = profile["id"] == self.profiles.active
            self.profiles.delete(profile)
            if was_active:
                self.open_profile()
                return self.enter()
        if picked > 0:
            self.profiles.save()
            self.fill_sidebar()
            self.restore()

    def draw_profiles(self):
        self.setProperty("title", tr("Who is watching?"))
        items = []
        for name, color in [(p["name"] + ("  (PIN)" if "pin" in p else ""), p["color"]) for p in self.profiles.all] + [(tr("Add profile"), "FF404040")]:
            item = xbmcgui.ListItem(name, "+" if color == "FF404040" else name[0].upper(), offscreen=True)
            item.setProperty("color", color)
            items.append(item)
        control = self.getControl(PROFILES)
        control.reset()
        control.addItems(items)
        self.page.setdefault("focus", (PROFILES, self.profiles.all.index(self.profiles.current), {}))

    def on_home(self, categories):
        hero = next((c["items"] for c in categories if not c["name"]), [])[:10]
        rows = [(c["name"], [Card.of(s) for s in c["items"]]) for c in categories if c["name"]]
        if self.skin:  # Only Classic has room for them on top.
            listed = {self.key(card.show) for _, cards in rows for card in cards}
            rows, hero = [(tr("Featured"), [Card.of(s) for s in hero if self.key(s) not in listed])] + rows, []
        self.push({"view": "home", "section": "home", "hero": hero, "rows": rows}, reset=True)

    def open(self, card):
        show = card.show
        if card.provider and card.provider != self.provider:
            self.use_provider(card.provider)  # Like StreamFlix, so its history and favorites are at hand.
        if card.video:
            self.play(card)
        elif show["type"] == "person":
            provider = self.provider
            self.load(lambda: backend.api("people", provider=self.provider, id=show["id"]),
                      lambda person: self.push({
                          "view": "detail", "show": show, "person": person, "shows": person["filmography"], "list": FIRST_ROW,
                          "more": lambda number: backend.api("people", provider=provider, id=show["id"], page=number)["filmography"],
                          "number": 1}))
        elif card.season is not None:
            self.load(lambda: backend.episodes(self.provider, show, card.season),
                      lambda episodes: self.push({"view": "season", "show": show, "season": card.season, "episodes": episodes}))
        else:
            self.load(lambda: self.details(show), self.push)

    def details(self, show):
        details = backend.show_details(self.provider, show)
        # Lists sometimes know more than the details page.
        details = dict(show, **{k: v for k, v in details.items() if v})
        return {"view": "detail", "show": details, "watch": self.next_to_watch(details)}

    def next_to_watch(self, show):
        """The card behind the "watch" button: what was left halfway, or the first episode still to see."""
        known = self.store.videos(self.provider, show)
        if show["type"] == "movie":
            return Card(show, show["title"], video=movie(show))
        started = [v for v in known.values() if v["engaged_at"]]
        if started:
            return Card(show, show["title"], video=max(started, key=lambda v: v["engaged_at"]))
        seasons = show.get("seasons") or []
        watched = [key for key, v in known.items() if v["watched_at"]]
        found = backend.next_episode(self.provider, show, seasons, *max(watched)) if watched else None
        if not found and seasons:
            first = min((s["number"] for s in seasons), key=lambda n: (n == 0, n))  # Season 0 holds the specials.
            listed = backend.episodes(self.provider, show, first)
            found = (first, min(listed, key=lambda e: e["number"])) if listed else None
        return Card(show, show["title"], video=episode(*found)) if found else None

    # Drawing

    def draw(self):
        page = self.page
        view = page["view"]
        self.setProperty("empty", "")
        self.setProperty("title", page.get("title", ""))
        for index, (section, _, _) in enumerate(SECTIONS):
            self.getControl(SIDEBAR).getListItem(index).select(section == self.pages[0].get("section"))
        if view == "home":
            self.draw_home()
        elif view == "detail":
            self.draw_detail()
        elif view == "season":
            self.draw_season()
        elif view == "grid":
            self.draw_grid()
        elif view == "providers":
            self.draw_providers()
        elif view == "profiles":
            self.draw_profiles()
        self.setProperty("view", view)
        self.focus_content()

    def restore(self):
        """After a video: the marks and the progress bars may have changed."""
        page = self.page
        if page["view"] == "detail" and "person" not in page:
            self.remember_focus()
            self.load(lambda: self.next_to_watch(page["show"]), lambda watch: (page.update(watch=watch), self.draw()))
        elif page["view"]:
            self.remember_focus()
            self.draw()

    def draw_home(self):
        page = self.page
        if self.skin == "cinema":
            self.described = None
            for name in ("title", "logo", "meta", "plot"):
                self.setProperty("hero." + name, "")
        if page.get("favorites"):
            return self.draw_favorites()
        if "results" in page:
            self.setProperty("hero.count", "")
            self.setProperty("background", "")
            self.setProperty("empty", page["status"])
            return self.fill_rows([self.result_row(*r) for r in page["results"]])
        watching = [Card(show, *self.video_labels(show, video), video=video)
                    for show, video in self.store.continue_watching(self.provider)]
        unfinished = {(c.show["type"], c.show["id"]) for c in watching}
        recent = [Card(show, *self.video_labels(show, video), recent=True)
                  for show, video in self.store.recently_watched(self.provider) if (show["type"], show["id"]) not in unfinished]
        if not xbmcaddon.Addon(backend.ID).getSettingBool("recently_watched"):
            recent = []
        favorites = [Card.of(s) for s in self.store.favorites(self.provider)]
        self.setProperty("hero.count", str(len(page["hero"]) or ""))
        self.setProperty("background", "")
        if page["hero"]:
            self.show_hero(self.hero)
        self.fill_rows([
            (tr("Continue watching"), watching),
            (tr("Recently watched"), recent),
            (tr("Favorite movies"), [c for c in favorites if c.show["type"] == "movie"]),
            (tr("Favorite TV series"), [c for c in favorites if c.show["type"] == "tv"]),
        ] + page["rows"])

    @staticmethod
    def video_labels(show, video):
        return show["title"], tr("Movie") if show["type"] == "movie" else episode_info(video)

    def draw_favorites(self):
        shows = self.store.favorites(self.provider, self.store.pref("favorites_sort") or "manual")
        rows = [(title, type, [Card.of(s) for s in shows if s["type"] == type])
                for title, type in ((tr("Favorite movies"), "movie"), (tr("Favorite TV series"), "tv"))]
        if self.store.pref("favorites_reversed"):
            rows.reverse()
        moving = self.moving and self.moving[1]["type"]
        self.setProperty("hero.count", "")
        self.setProperty("background", "")
        self.setProperty("empty", "" if shows else tr("You have no favorites yet"))
        self.fill_rows([(title + ("  •  " + tr("Moving, press OK to confirm") if type == moving else ""), cards)
                        for title, type, cards in rows])

    def move_favorite(self, action):
        """The list has already moved the cursor: bring the favorite there. Returns True if the action was used."""
        id, show = self.moving
        ended = action in (xbmcgui.ACTION_NAV_BACK, xbmcgui.ACTION_PREVIOUS_MENU)
        if self.getFocusId() != id or ended:
            self.end_moving()
            return ended
        position = self.getControl(id).getSelectedPosition()
        if action in (xbmcgui.ACTION_MOVE_LEFT, xbmcgui.ACTION_MOVE_RIGHT):
            self.store.move_favorite(self.provider, show, position)
            self.draw_favorites()
            self.getControl(id).selectItem(position)
        return action != xbmcgui.ACTION_SELECT_ITEM

    def end_moving(self):
        id = self.moving[0]
        position = self.getControl(id).getSelectedPosition()
        self.moving = None
        self.draw_favorites()
        self.getControl(id).selectItem(position)

    def sort_favorites(self):
        labels = {"manual": tr("By hand"), "recent": tr("Recently added"), "title_asc": tr("Title A–Z"), "title_desc": tr("Title Z–A")}
        sorts = list(labels)
        picked = select(tr("Sort favorites"), list(labels.values()),
                        current=sorts.index(self.store.pref("favorites_sort") or "manual"))
        if picked >= 0:
            self.store.set_pref("favorites_sort", sorts[picked])
            self.restore()

    def show_hero(self, index):
        self.hero = index % len(self.page["hero"])
        self.setProperty("hero.index", str(self.hero))
        self.describe(self.shown())
        self.learn(self.shown())
        self.learn(self.page["hero"][(self.hero + 1) % len(self.page["hero"])])  # So its plot is there from the start.

    def shown(self):
        """The show described on top of the home page."""
        page = self.page
        if self.skin == "cinema":
            return self.described and self.described.show
        return page["hero"][self.hero] if page["view"] == "home" and page["hero"] else None

    def describe(self, show, picture=True):
        show = dict(self.learned.get(self.key(show), {}), **{k: v for k, v in show.items() if v})
        self.setProperty("hero.title", show["title"])
        self.setProperty("hero.logo", backend.image(show.get("logo")))
        self.setProperty("hero.meta", meta(show))
        self.setProperty("hero.plot", show.get("overview") or "")
        if picture:
            self.setProperty("background", backend.image(show.get("banner") or show.get("poster")))

    def key(self, show):
        return self.provider, show["type"], show["id"]

    def learn(self, show):
        """Asks once for the details of a show listed without a plot, and describes it again if it is still there."""
        provider, key = self.provider, self.key(show)
        if show.get("overview") or key in self.learned:
            return
        self.learned[key] = {}

        def run():
            try:
                details = backend.show_details(provider, show)
            except backend.BackendError as e:
                xbmc.log("StreamFlix: no details: %s" % e, xbmc.LOGWARNING)
                return
            with self.lock:
                self.learned[key] = {k: details[k] for k in LEARNED if details.get(k)}
                if self.shown() is show and not self.closed.is_set():
                    self.describe(show)

        threading.Thread(target=run, daemon=True).start()

    def follow_focus(self):
        """Cinema: describes the selected title. Its picture waits until the cursor rests, to spare slow devices."""
        resting = True
        while not self.closed.wait(0.25):
            with self.lock:
                card = self.selected(self.getFocusId()) if self.page["view"] == "home" and not self.player.isPlaying() else None
                if card and card is not self.described:
                    self.described, resting = card, False
                    self.describe(card.show, picture=False)
                elif card and not resting:
                    resting = True
                    self.describe(card.show)
                    self.learn(card.show)

    def rotate_hero(self):
        while not self.closed.wait(HERO_SECONDS):
            with self.lock:
                if self.page["view"] == "home" and len(self.page["hero"]) > 1 and not self.player.isPlaying():
                    self.show_hero(self.hero + 1)

    def draw_person(self):
        person = self.page["person"]
        show = self.page["show"]
        self.setProperty("background", "")
        self.setProperty("detail.poster", backend.image(person.get("image") or show.get("poster")))
        self.setProperty("detail.title", show["title"])
        self.setProperty("detail.logo", "")
        self.setProperty("detail.meta", "     ".join(p for p in (person.get("birthday"), person.get("placeOfBirth")) if p))
        self.setProperty("detail.plot", person.get("biography") or "")
        for name in ("genres", "watch", "progress", "trailer"):
            self.setProperty("detail." + name, "")
        self.fill_rows([(tr("Filmography"), [Card.of(s) for s in person["filmography"]])])
        if not person["filmography"]:
            self.setProperty("empty", tr("No titles available"))

    def draw_detail(self):
        page = self.page
        if "person" in page:
            return self.draw_person()
        show = page["show"]
        favorites, _, _ = self.store.badges(self.provider)
        self.setProperty("background", backend.image(show.get("banner") or show.get("poster")))
        self.setProperty("detail.poster", backend.image(show.get("poster") or show.get("banner")))
        self.setProperty("detail.title", show["title"])
        self.setProperty("detail.logo", backend.image(show.get("logo")))
        self.setProperty("detail.meta", meta(show))
        self.setProperty("detail.genres", ", ".join(g["name"] for g in show.get("genres") or []))
        self.setProperty("detail.plot", show.get("overview") or "")
        self.setProperty("detail.favorite", tr("Remove from favorites") if (show["type"], show["id"]) in favorites else tr("Add to favorites"))
        self.setProperty("detail.trailer", "1" if backend.youtube_id(show.get("trailer")) else "")
        self.draw_watch()
        rows = []
        if show.get("seasons"):
            rows.append((tr("Seasons"), [
                Card(show, s.get("title") or tr("Season %d") % s["number"], season=s["number"]) for s in show["seasons"]]))
        if show.get("cast"):
            rows.append((tr("Cast"), [person_card(p) for p in show["cast"]]))
        if show.get("recommendations"):
            rows.append((tr("You may also like"), [Card.of(s) for s in show["recommendations"]]))
        self.fill_rows(rows)

    def draw_watch(self):
        show, watch = self.page["show"], self.page["watch"]
        known = self.store.videos(self.provider, show)
        video = known.get((watch.video["season"], watch.video["number"])) if watch else None
        self.setProperty("detail.progress", progress(video))
        text = tr("Resume") if progress(video) else tr("Watch")
        if not watch:
            text = tr("No episodes")
        elif show["type"] == "tv":
            text += " S%d E%d" % (watch.video["season"], watch.video["number"])
        elif text == tr("Watch"):
            text = tr("Watch now")
        self.setProperty("detail.watch", text)
        self.getControl(WATCH_BUTTON).setEnabled(watch is not None)

    def draw_season(self):
        page = self.page
        show, season = page["show"], page["season"]
        self.setProperty("title", "%s  •  %s" % (show["title"], tr("Season %d") % season))
        self.fill(EPISODES, [
            Card(show, episode_title(episode(season, e)), tr("Episode %d") % e["number"],
                 video=episode(season, e), poster=e.get("poster") or show.get("banner"), plot=e.get("overview") or "")
            for e in page["episodes"]])
        if not page["episodes"]:
            self.setProperty("empty", tr("No episodes available"))

    def draw_grid(self):
        page = self.page
        self.fill(GRID, [Card.of(s) for s in page["shows"]])
        if not page["shows"]:
            self.setProperty("empty", tr("No results"))

    def load_more(self, id):
        page = self.page
        if not page.get("more") or page.get("loading") or id != page.get("list", GRID):
            return
        grid = self.getControl(id)
        if grid.getSelectedPosition() < grid.size() - 18:
            return
        page["loading"] = True

        def run():
            try:
                shows = page["more"](page["number"] + 1)
            except backend.BackendError as e:
                xbmc.log("StreamFlix: %s" % e, xbmc.LOGWARNING)
                shows = []
            with self.lock:
                seen = {(s["type"], s["id"]) for s in page["shows"]}
                new = [s for s in shows if (s["type"], s["id"]) not in seen]
                page["number"] += 1
                page["loading"] = False
                if not new:  # Some providers repeat the last page forever.
                    page["more"] = None
                    return
                page["shows"] += new
                if self.page is page and not self.closed.is_set():
                    cards = [Card.of(s) for s in new]
                    self.cards[id] += cards
                    items = self.items(cards)
                    position = grid.getSelectedPosition()
                    grid.addItems(items)
                    grid.selectItem(position)  # Kodi goes back to the first one.

        threading.Thread(target=run, daemon=True).start()

    def draw_providers(self):
        self.setProperty("title", tr("Choose a provider"))
        items = []
        for p in self.providers:
            item = xbmcgui.ListItem(p["name"], p["language"], offscreen=True)
            item.setArt({"poster": p["logo"]})
            items.append(item)
        control = self.getControl(PROVIDERS)
        control.reset()
        control.addItems(items)
        names = [p["name"] for p in self.providers]
        if self.provider in names:
            self.page.setdefault("focus", (PROVIDERS, names.index(self.provider), {}))

    def fill_sidebar(self):
        control = self.getControl(SIDEBAR)
        position = max(control.getSelectedPosition(), 0) if control.size() else [s[0] for s in SECTIONS].index("home")
        logo = next((p["logo"] for p in self.providers if p["name"] == self.provider), "")
        items = []
        for section, label, icon in SECTIONS:
            item = xbmcgui.ListItem(label, offscreen=True)
            if section == "provider":
                label = self.provider or label
                item.setLabel(label)
                item.setProperty("logo", logo or backend.ADDON.getAddonInfo("icon"))
            elif section == "profile":
                item = xbmcgui.ListItem(self.profiles.current["name"], self.profiles.current["name"][0].upper(), offscreen=True)
                item.setProperty("color", self.profiles.current["color"])
            else:
                item.setArt({"icon": icon})
            items.append(item)
        control.reset()
        control.addItems(items)
        control.selectItem(position)

    def fill_rows(self, rows):
        rows = [r for r in rows if r[1]][:ROWS]
        for i in range(ROWS):
            self.fill_row(i, *(rows[i] if i < len(rows) else ("", [])))

    def fill_row(self, i, title, cards):
        self.setProperty("row.%d" % i, title)
        self.fill(FIRST_ROW + i, cards)

    def fill(self, id, cards):
        if not cards and not self.cards.get(id):
            return
        self.cards[id] = cards
        control = self.getControl(id)
        control.reset()
        control.addItems(self.items(cards))

    def items(self, cards):
        provider = cards and cards[0].provider or self.provider  # The same for a whole row.
        favorites, watched, positions = self.store.badges(provider)
        known = {}
        items = []
        for card in cards:
            show = card.show
            item = xbmcgui.ListItem(card.label, card.label2, offscreen=True)
            item.setArt({"poster": backend.image(card.poster)})
            if self.skin == "cinema" and card.season is None:
                item.setArt({"banner": backend.thumbnail(show.get("banner"))})
            item.setProperty("plot", card.plot)
            if card.video:
                key = (show["type"], show["id"])
                if key not in known:
                    known[key] = self.store.videos(provider, show)
                state = known[key].get((card.video["season"], card.video["number"]))
                item.setProperty("progress", progress(state))
                item.setProperty("watched", "1" if state and state["watched_at"] else "")
            elif card.season is None:
                item.setProperty("favorite", "1" if (show["type"], show["id"]) in favorites else "")
                if show["type"] == "movie":
                    item.setProperty("watched", "1" if show["id"] in watched else "")
                    item.setProperty("progress", bar(positions.get(show["id"])))
            items.append(item)
        return items

    # Focus

    def focus(self, id):
        # A control that just became visible can only take the focus after Kodi draws a frame.
        for _ in range(20):
            self.setFocusId(id)
            if self.getFocusId() == id or self.closed.wait(0.03):
                return

    def remember_focus(self):
        if self.pages and self.getFocusId() not in (SIDEBAR, TO_CONTENT):
            positions = {id: self.getControl(id).getSelectedPosition() for id, cards in self.cards.items() if cards}
            id = self.getFocusId()
            self.page["focus"] = (id, self.getControl(id).getSelectedPosition() if id in positions or id in (PROVIDERS, PROFILES) else 0, positions)

    def focus_content(self):
        with self.lock:
            page = self.page
            view = page["view"]
            id, position, positions = page.get("focus", (0, 0, {}))
            for other, selected in positions.items():
                if self.cards.get(other) and selected > 0:
                    self.getControl(other).selectItem(min(selected, len(self.cards[other]) - 1))
            if id in self.cards and not self.cards[id]:
                id = 0
            if not id:
                rows = FIRST_ROW if self.cards.get(FIRST_ROW) else SIDEBAR
                id = {
                    "home": HERO_BUTTON if page.get("hero") else rows,
                    "detail": WATCH_BUTTON if page.get("watch") else rows if "person" in page else FAVORITE_BUTTON,
                    "season": EPISODES if self.cards.get(EPISODES) else SIDEBAR,
                    "grid": GRID if self.cards.get(GRID) else SIDEBAR,
                    "providers": PROVIDERS if self.providers else SIDEBAR,
                    "profiles": PROFILES,
                }.get(view, SIDEBAR)
                if view == "season":
                    position = self.first_unwatched()
            if position > 0 and id >= GRID:
                self.getControl(id).selectItem(position)
            self.focus(id)

    def first_unwatched(self):
        known = self.store.videos(self.provider, self.page["show"])
        for index, card in enumerate(self.cards.get(EPISODES, [])):
            state = known.get((card.video["season"], card.video["number"]))
            if not state or not state["watched_at"]:
                return index
        return 0

    def selected(self, id):
        cards = self.cards.get(id)
        position = self.getControl(id).getSelectedPosition() if cards else -1
        return cards[position] if cards and 0 <= position < len(cards) else None

    # Settings

    def settings(self):
        position = 0
        while position >= 0:
            addon = xbmcaddon.Addon(backend.ID)
            switch = lambda id: (tr("On") if addon.getSettingBool(id) else tr("Off"),
                                 lambda: addon.setSettingBool(id, not addon.getSettingBool(id)))
            theme = self.store.pref("theme")
            playback_choices = [  # The menu stays open after these.
                (tr("Play the next episode automatically"), *switch("autoplay")),
                (tr("Seconds before the end to switch"), str(addon.getSettingInt("autoplay_buffer")), self.choose_buffer),
                (tr("Skip intro"), tr(SKIP_INTRO[addon.getSettingInt("skip_intro")]), self.choose_skip_intro),
                (tr("Show Recently watched in the home page"), *switch("recently_watched")),
                (tr("Skin"), tr(dict(SKINS)[self.skin]), self.choose_skin),
                (tr("Color theme"), theme if theme in list(themes.available())[1:] else tr("Default"), self.choose_theme),
            ]
            choices = playback_choices + [
                (tr("Clear Recently watched history"), "", self.clear_recent),
                ("DNS over HTTPS (DoH)", "", lambda: self.load(lambda: backend.api("settings/dns"), self.dns)),
                (tr("Custom TMDb API key"), "", self.tmdb_key),
                (tr("Save a backup"), "", self.save_backup),
                (tr("Restore a backup"), "", self.restore_backup),
            ]
            if self.provider:
                choices.append((tr("Address of %s") % self.provider, "", lambda: self.load(
                    lambda: backend.api("settings/provider-url", provider=self.provider), self.address)))
            position = select(tr("Settings"), [c[:2] for c in choices], position=position)
            if position >= 0:
                choices[position][2]()
            if position >= len(playback_choices):
                return
            if skin_of(self.store) != self.skin:
                return self.enter()
        self.restore()

    def choose_buffer(self):
        addon = xbmcaddon.Addon(backend.ID)
        current = addon.getSettingInt("autoplay_buffer")
        seconds = sorted({1, 3, 5, 10, 15, 20, 30, current})
        picked = select(tr("Seconds before the end to switch"), [str(s) for s in seconds], current=seconds.index(current))
        if picked >= 0:
            addon.setSettingInt("autoplay_buffer", seconds[picked])

    def choose_skip_intro(self):
        addon = xbmcaddon.Addon(backend.ID)
        picked = select(tr("Skip intro"), [tr(text) for text in SKIP_INTRO], current=addon.getSettingInt("skip_intro"))
        if picked >= 0:
            addon.setSettingInt("skip_intro", picked)

    def choose_skin(self):
        names = [name for name, _ in SKINS]
        picked = select(tr("Skin"), [tr(text) for _, text in SKINS], current=names.index(self.skin))
        if picked >= 0:
            self.store.set_pref("skin", names[picked])

    def choose_theme(self):
        names, installed = list(themes.available()), list(themes.installed())
        current = self.store.pref("theme")
        options = [tr("Default")] + names[1:] + [tr("Install from a file")] + ([tr("Remove a theme")] if installed else [])
        picked = select(tr("Color theme"), options, current=names.index(current) if current in names else 0)
        if picked == len(names):
            self.install_theme()
        elif picked > len(names):
            removed = select(tr("Remove a theme"), installed)
            if removed >= 0:
                themes.remove(installed[removed])
        elif picked >= 0:
            self.store.set_pref("theme", names[picked])
        self.draw_theme()

    def install_theme(self):
        source = xbmcgui.Dialog().browse(1, tr("Install from a file"), "files", ".json")
        if not source:
            return
        try:
            with xbmcvfs.File(source) as file:  # It may be in a network folder.
                name = themes.install(file.readBytes(themes.LARGEST_FILE))
        except backend.BackendError as e:
            xbmcgui.Dialog().ok(tr("Color theme"), str(e))
            return
        self.store.set_pref("theme", name)

    def save_backup(self):
        folder = xbmcgui.Dialog().browse(3, tr("Where to save the backup"), "files")
        if not folder:
            return
        name = time.strftime("streamflix-%Y-%m-%d-%H%M.zip")

        def work():
            self.profiles.save()
            with tempfile.TemporaryDirectory() as temp:
                backup.save(backend.PROFILE, os.path.join(temp, name))
                if not xbmcvfs.copy(os.path.join(temp, name), folder + name):  # It may be a network folder.
                    raise backend.BackendError(tr("The backup could not be saved there"))

        self.load(work, lambda _: self.inform(tr("Saved: %s") % name))

    def restore_backup(self):
        source = xbmcgui.Dialog().browse(1, tr("Restore a backup"), "files", ".zip")
        question = tr("Profiles, history, favorites and settings will be replaced by those of the backup. Continue?")
        if not source or not xbmcgui.Dialog().yesno(tr("Restore a backup"), question):
            return

        def work():
            with tempfile.TemporaryDirectory() as temp:
                copy = os.path.join(temp, "backup.zip")
                try:
                    if not xbmcvfs.copy(source, copy):
                        raise backup.BackupError(source)
                    settings = backup.restore(backend.PROFILE, copy)
                except backup.BackupError as e:
                    xbmc.log("StreamFlix: %s" % e, xbmc.LOGERROR)
                    raise backend.BackendError(tr("This backup cannot be used. Nothing was changed"))
            addon = xbmcaddon.Addon(backend.ID)
            for id, value in settings.items():
                addon.setSetting(id, value)
            xbmcgui.Window(10000).setProperty(backend.RESTART, "1")
            self.closed.wait(4)  # The backend that is about to close would still answer.
            return backend.api("providers")

        def done(providers):
            self.profiles = Profiles(backend.PROFILE, tr("Default"))
            self.open_profile()
            self.pages = []
            self.on_providers(providers)
            self.inform(tr("Backup restored"))

        self.load(work, done)

    def clear_recent(self):
        if xbmcgui.Dialog().yesno("StreamFlix", tr("Are you sure you want to clear all the Recently watched history?")):
            self.store.forget_played(self.provider)
            self.restore()

    def tmdb_key(self):
        def ask(state):
            custom = state["hasCustomKey"]
            if custom and xbmcgui.Dialog().yesno(tr("TMDb API key"), tr("You are using a custom API key."),
                                                 nolabel=tr("Change"), yeslabel=tr("Use the built-in one")):
                key = ""
            else:
                key = xbmcgui.Dialog().input(tr("TMDb API key")).strip()
                if not key:
                    return
            self.load(lambda: backend.api("settings/tmdb-key", {"apiKey": key}), lambda _: self.inform(
                tr("API key updated") if key else tr("Using the built-in API key")))

        self.load(lambda: backend.api("settings/tmdb-key"), ask)

    def dns(self, state):
        urls = [url for _, url in DNS]
        current = urls.index(state["url"]) if state["url"] in urls else -1
        picked = select("DNS over HTTPS (DoH)", [name for name, _ in DNS], current=current)
        if picked >= 0 and picked != current:
            self.load(lambda: backend.set_dns(self.provider, urls[picked]), lambda _: self.inform("DNS: " + DNS[picked][0]))

    def address(self, info):
        provider = self.provider
        if not info["editable"]:
            return self.inform(tr("The address of %s cannot be changed") % provider)
        choices = [tr("Change address")] + ([tr("Restore address")] if info["customHost"] else [])
        picked = select(tr("Address: %s") % info["effectiveHost"], choices)
        url = xbmcgui.Dialog().input(tr("Address of %s") % provider, info["effectiveHost"]).strip() if picked == 0 else None
        if picked == 1 or url and url != info["effectiveHost"]:
            def done(result):
                self.inform("%s: %s%s" % (provider, result["info"]["effectiveHost"],
                                                     " (%s)" % tr("not reachable") if result.get("reachable") is False else ""))
                self.open_section("home")

            self.load(lambda: backend.set_address(provider, url), done)

    def inform(self, message):
        xbmcgui.Dialog().notification("StreamFlix", message)

    # Options, like StreamFlix's long press

    def options(self):
        id = self.getFocusId()
        if id == PROFILES:
            return self.profile_options()
        page = self.page
        card = self.selected(id)
        if id == HERO_BUTTON:
            card = Card.of(page["hero"][self.hero])
        elif page["view"] == "detail" and "person" not in page and id in (WATCH_BUTTON, FAVORITE_BUTTON, TRAILER_BUTTON):
            card = Card.of(page["show"])
        if not card or card.season is not None or card.show["type"] == "person":
            return
        show, provider = card.show, card.provider or self.provider
        known = self.store.videos(provider, show)
        is_movie = show["type"] == "movie"
        video = movie(show) if is_movie else card.video
        state = known.get((video["season"], video["number"])) if video else None
        watched = bool(state and state["watched_at"])
        choices = []
        if card.video and page["view"] == "home":
            choices.append((tr("Go to the movie") if is_movie else tr("Go to the TV series"), lambda: self.open(Card.of(show))))
        if is_movie or not video:
            favorite = (show["type"], show["id"]) in self.store.badges(provider)[0]
            choices.append((tr("Remove from favorites") if favorite else tr("Add to favorites"),
                            lambda: self.change(lambda: self.store.toggle_favorite(provider, show))))
        others = [name for name in self.similar(provider) if name != provider]
        if others:
            title = re.sub(r"\s*[(\[].*?[)\]]", "", show["title"]) or show["title"]  # "Title (2020) [HD]"
            choices.append((tr("Search in the other providers"), lambda: self.search_all(title, others)))
        if video:
            choices.append((tr("Mark as not watched") if watched else tr("Mark as watched"),
                            lambda: self.change(lambda: self.store.mark(provider, show, [video], not watched))))
        if video and not is_movie:
            choices.append((tr("Mark as not watched up to here") if watched else tr("Mark as watched up to here"),
                            lambda: self.change(lambda: self.mark_until(show, video, not watched))))
        if any(v["engaged_at"] for v in known.values()):
            choices.append((tr("Remove from Continue watching"), lambda: self.change(lambda: self.store.forget(provider, show))))
        if card.recent:
            choices.append((tr("Remove from Recently watched"),
                            lambda: self.change(lambda: self.store.forget_played(provider, show))))
        if page.get("favorites"):
            def move():
                position = self.getControl(id).getSelectedPosition()
                self.moving = (id, show)
                self.draw_favorites()
                self.getControl(id).selectItem(position)

            def reverse():
                self.store.set_pref("favorites_reversed", "" if self.store.pref("favorites_reversed") else "1")
                self.restore()

            if (self.store.pref("favorites_sort") or "manual") == "manual":
                choices.append((tr("Rearrange favorite"), move))
            choices += [(tr("Sort favorites"), self.sort_favorites), (tr("Swap movies and series"), reverse)]
        picked = select(show["title"], [c[0] for c in choices])
        if picked >= 0:
            choices[picked][1]()

    def mark_until(self, show, video, watched):
        """Every episode up to this one, earlier seasons included."""
        seasons = show.get("seasons") or backend.show_details(self.provider, show)["seasons"]
        numbers = sorted({s["number"] for s in seasons if 0 < s["number"] < video["season"]} | {video["season"]})
        videos = [episode(n, e) for n in numbers for e in backend.episodes(self.provider, show, n)]
        self.store.mark(self.provider, show, [
            v for v in videos if (v["season"], v["number"]) <= (video["season"], video["number"])], watched)

    def change(self, work):
        self.load(work, lambda _: self.restore())

    # Playback

    def play_trailer(self, url):
        if not xbmc.getCondVisibility("System.AddonIsEnabled(plugin.video.youtube)"):
            if xbmcgui.Dialog().yesno("StreamFlix", tr("Trailers need the YouTube add-on. Install it?")):
                xbmc.executebuiltin("InstallAddon(plugin.video.youtube)")
            return
        self.remember_focus()
        xbmc.executebuiltin("PlayMedia(plugin://plugin.video.youtube/play/?video_id=%s)" % backend.youtube_id(url))

    def play(self, card):
        show, video = card.show, card.video

        def start(stream):
            self.remember_focus()
            playback.start(self.store, self.provider, show, video, stream)

        self.load(lambda: backend.resolve(self.provider, show, video), start)


def skin_of(store):
    skin = store.pref("skin") or ""
    return skin if skin in dict(SKINS) else ""


def main():
    home = xbmcgui.Window(10000)
    if home.getProperty(backend.RUNNING):
        return
    home.setProperty(backend.RUNNING, backend.VERSION)
    try:
        again, unlocked = True, False
        while again:
            skin = skin_of(Store(Profiles(backend.PROFILE).database()))
            window = App("streamflix%s.xml" % (skin and "-" + skin), backend.PATH, "Default", "1080i")
            again, unlocked = window.start(skin, unlocked), True
    finally:
        home.clearProperty(backend.RUNNING)


if __name__ == "__main__":
    main()
