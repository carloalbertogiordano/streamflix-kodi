"""Generates the window XML and its textures from StreamFlix's TV layout (1dp = 2px).
Run after changing it: python3 tools/make_skin.py  (needs Pillow and rsvg-convert)"""
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).parent.parent
RES = ROOT / "streamflix/app/src/main/res"
OUT = ROOT / "plugin.video.streamflix/resources/skins/Default"
ROWS = 24  # Kodi cannot create lists at runtime: this is the most rows a page can show.
DOTS = 10
STEPS = 20
ACCENT = "FFFEFEFE"  # White, but not the same as the white that stays white in every theme.
X = 150  # Left edge of the content, right of the sidebar.


GENRES = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#FFFFFF">%s</svg>""" % "".join(
    '<rect x="%s" y="%s" width="6.6" height="6.6" rx="1.4"/>' % (x, y) for x in (4.6, 12.8) for y in (4.6, 12.8))


def textures():
    media = OUT / "media"
    media.mkdir(parents=True, exist_ok=True)
    for name in ("ic_menu_search", "ic_menu_home", "ic_menu_movie", "ic_menu_tv", "ic_menu_settings", "ic_favorite_enable",
                 "ic_favorite_disable", "ic_watched", "ic_favorite_badge"):
        svg = (RES / "drawable" / (name + ".xml")).read_text()
        svg = re.sub(r"<group[^>]*>", '<g transform="translate(12 12) scale(0.68) translate(-12 -12)">', svg).replace("</group>", "</g>")
        svg = svg.replace("<vector", '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"').replace("</vector>", "</svg>")
        svg = svg.replace("android:pathData", "d").replace("#D91A1A1A", "#1A1A1A").replace("?attr/colorAccent", "#FFFFFF")
        svg = svg.replace("@android:color/white", "#FFFFFF").replace("android:fillColor", "fill")
        svg = re.sub(r'\s(xmlns:)?android(:\w+)?="[^"]*"', "", svg)
        subprocess.run(["rsvg-convert", "-w", "96", "-h", "96", "-o", media / (name + ".png")], input=svg.encode(), check=True)

    subprocess.run(["rsvg-convert", "-w", "96", "-h", "96", "-o", media / "genres.png"], input=GENRES.encode(), check=True)

    def shape(name, size, draw):
        big = Image.new("RGBA", (size[0] * 4, size[1] * 4))
        draw(ImageDraw.Draw(big), big.width - 1, big.height - 1)
        big.resize(size, Image.LANCZOS).save(media / name)

    shape("pill.png", (74, 74), lambda d, w, h: d.ellipse((0, 0, w, h), "white"))
    shape("rounded.png", (24, 24), lambda d, w, h: d.rounded_rectangle((0, 0, w, h), 32, "white"))
    shape("dot.png", (16, 16), lambda d, w, h: d.ellipse((0, 0, w, h), "white"))
    shape("border.png", (32, 32), lambda d, w, h: d.rectangle((0, 0, w, h), outline="white", width=24))
    Image.new("RGBA", (8, 8), "white").save(media / "white.png")
    for step in range(1, STEPS + 1):
        bar = Image.new("RGBA", (STEPS * 10, 8), (100, 100, 100, 204))
        bar.paste((255, 255, 255, 255), (0, 0, step * 10, 8))
        bar.save(media / ("progress%d.png" % step))
    fade = Image.new("RGBA", (256, 144))
    for x in range(256):
        for y in range(144):
            # StreamFlix fades from the left; the bottom fade keeps the row titles readable.
            fade.putpixel((x, y), (255, 255, 255, int(255 * min(1, max(1 - (x / 170) ** 2, 0.15, (y - 80) / 64)))))
    fade.save(media / "gradient.png")
    fade = Image.new("RGBA", (224, 126))  # Cinema's picture is on the top right, and fades on the left and at the bottom.
    for x in range(224):
        for y in range(126):
            fade.putpixel((x, y), (255, 255, 255, int(255 * min(1, max(1 - (max(x - 35, 0) / 90) ** 2, (y - 60) / 62, 0)))))
    fade.save(media / "gradient-cinema.png")


def tr(text):
    """A reference to a text of strings.po, which Kodi translates."""
    texts = (ROOT / "plugin.video.streamflix/resources/language/resource.language.en_gb/strings.po").read_text()
    return "$ADDON[plugin.video.streamflix %s]" % re.search(r'msgctxt "#(\d+)"\nmsgid "%s"' % re.escape(text), texts)[1]


def image(x, y, w, h, texture, extra=""):
    return ('<control type="image"><left>%s</left><top>%s</top><width>%s</width><height>%s</height>%s%s</control>'
            % (x, y, w, h, texture if texture.startswith("<") else "<texture>%s</texture>" % texture, extra))


def label(x, y, w, h, text, font="font27", color="FFFFFFFF", extra=""):
    return ('<control type="label"><left>%s</left><top>%s</top><width>%s</width><height>%s</height><font>%s</font>'
            '<textcolor>%s</textcolor><label>%s</label>%s</control>' % (x, y, w, h, font, color, text, extra))


def textbox(x, y, w, h, text, font="font27", color="B3FFFFFF"):
    """A line of font27 is 35 high, and the last one needs 8 more: other heights cut it."""
    return label(x, y, w, h, text, font, color, '<autoscroll delay="6000" time="2500" repeat="8000">true</autoscroll>').replace('type="label"', 'type="textbox"')


def button(id, x, y, w, text, nav, icon=""):
    colors = "<textcolor>FFFFFFFF</textcolor><focusedcolor>FF000000</focusedcolor>"
    # Kodi reads the color of a button's own texture only once, so a theme could not change it.
    return (image(x, y, w, 74, '<texture border="36">pill.png</texture>',
                  "<colordiffuse>%s</colordiffuse><visible>Control.HasFocus(%d)</visible>" % (ACCENT, id))
            + '<control type="button" id="%d"><left>%d</left><top>%d</top><width>%s</width><height>74</height>'
            '<texturefocus/>'
            '<texturenofocus border="36" colordiffuse="FF404040">pill.png</texturenofocus>'
            '<font>font32</font>%s<align>center</align><aligny>center</aligny><textoffsetx>36</textoffsetx><label>%s</label>%s</control>'
            % (id, x, y, w, colors, text, nav))


def prop(name):
    return "$INFO[Window.Property(%s)]" % name


def item(name):
    return "$INFO[ListItem.Property(%s)]" % name


def has(name):
    return "<visible>!String.IsEmpty(ListItem.Property(%s))</visible>" % name


def card(w, poster_w, poster_h, texts, focused, aspect="scale"):
    """One poster. The white frame is drawn around it when focused."""
    parts = [
        image(8, 8, poster_w, poster_h, "white.png", "<colordiffuse>FF262626</colordiffuse>"),
        label(20, 8, poster_w - 24, poster_h, "$INFO[ListItem.Label]", "font27", "80FFFFFF",
              "<align>center</align><aligny>center</aligny><wrapmultiline>true</wrapmultiline>"),
        image(8, 8, poster_w, poster_h, '<texture background="true">$INFO[ListItem.Art(poster)]</texture>',
              "<aspectratio>%s</aspectratio><fadetime>200</fadetime>" % aspect),
        image(20, 20, 48, 48, "ic_favorite_badge.png", has("favorite")),
        image(poster_w - 52, 20, 48, 48, "ic_watched.png", has("watched")),
        image(24, poster_h - 20, poster_w - 32, 8, item("progress"), has("progress")),
    ] + texts
    if focused:
        parts.append(image(2, 2, poster_w + 12, poster_h + 12, '<texture border="8">border.png</texture>', "<colordiffuse>%s</colordiffuse><visible>Control.HasFocus(@id)</visible>" % ACCENT))
    return "".join(parts)


def container(kind, id, x, y, w, h, item_w, item_h, draw, nav, extra=""):
    size = 'width="%d" height="%d"' % (item_w, item_h)
    return ('<control type="%s" id="%d"><left>%d</left><top>%d</top><width>%d</width><height>%d</height>'
            '<scrolltime tween="cubic" easing="out">250</scrolltime><preloaditems>2</preloaditems>%s%s'
            '<itemlayout %s>%s</itemlayout><focusedlayout %s>%s</focusedlayout></control>'
            % (kind, id, x, y, w, h, extra, nav, size, draw(False), size, draw(True).replace("@id", str(id))))


def nav(left=10, right=None, up=None, down=None):
    return "".join("<on%s>%s</on%s>" % (k, v, k) for k, v in (("left", left), ("right", right), ("up", up), ("down", down)) if v)


def poster_card(focused):
    return card(286, 266, 400, [
        label(8, 418, 266, 36, "$INFO[ListItem.Label]", "font27", extra="<scroll>true</scroll>" if focused else ""),
        label(8, 454, 266, 36, "$INFO[ListItem.Label2]", "font27", "B3FFFFFF"),
    ], focused)


def wide_card(focused):
    """Cinema's: the wide picture, or the whole poster when there is none, as for people and seasons."""
    xml = card(340, 320, 180, [
        label(8, 192, 320, 36, "$INFO[ListItem.Label]", "font27", extra="<scroll>true</scroll>" if focused else ""),
        label(8, 224, 320, 36, "$INFO[ListItem.Label2]", "font27", "B3FFFFFF"),
    ], focused, "keep")
    xml = re.sub(r'<control type="label"><left>20</left>.*?</control>', "", xml)  # The name is below, and a poster would not cover it.
    poster = xml.index('<control type="image"><left>20</left><top>20</top>')  # The badges stay above the pictures.
    return xml[:poster] + image(8, 8, 320, 180, '<texture background="true">$INFO[ListItem.Art(banner)]</texture>',
                                "<aspectratio>scale</aspectratio><fadetime>200</fadetime>") + xml[poster:]


def episode_card(focused):
    return card(660, 640, 360, [
        label(8, 384, 640, 36, "$INFO[ListItem.Label2]", "font27", "B3FFFFFF"),
        label(8, 422, 640, 44, "$INFO[ListItem.Label]", "font32"),
        textbox(8, 476, 640, 183, item("plot")),
    ], focused)


def provider_card(focused):
    return card(286, 266, 200, [
        label(8, 218, 266, 40, "$INFO[ListItem.Label]", "font27", extra="<align>center</align>"),
        label(8, 254, 266, 32, "$INFO[ListItem.Label2]", "font20_title", "99FFFFFF", "<align>center</align>"),
    ], focused, "keep").replace("$INFO[ListItem.Label]</label><align>center</align><aligny>", "</label><align>center</align><aligny>")


def avatar(x, y, size, font):
    """A colored square with the initial in Label2."""
    return (image(x, y, size, size, '<texture border="8">rounded.png</texture>', "<colordiffuse>%s</colordiffuse>" % item("color"))
            + label(x, y, size, size, "$INFO[ListItem.Label2]", font,
                    extra="<align>center</align><aligny>center</aligny><selectedcolor>FFFFFFFF</selectedcolor>"))


def profile_card(focused):
    return (avatar(8, 8, 266, "font60") + label(8, 288, 266, 40, "$INFO[ListItem.Label]", "font27", extra="<align>center</align>")
            + (image(2, 2, 278, 278, '<texture border="8">border.png</texture>', "<colordiffuse>%s</colordiffuse><visible>Control.HasFocus(@id)</visible>" % ACCENT) if focused else ""))


def sidebar_item(focused):
    back = ('<control type="image"><width>88</width><height>88</height><texture border="8">rounded.png</texture><colordiffuse>%s</colordiffuse>%s</control>')
    icon = lambda color, visible: image(22, 22, 44, 44, "$INFO[ListItem.Icon]", "<aspectratio>keep</aspectratio><colordiffuse>%s</colordiffuse>%s" % (color, visible))
    logo = (image(12, 12, 64, 64, item("logo"), "<aspectratio>keep</aspectratio>")
            + '<control type="group">%s%s</control>' % (has("color"), avatar(12, 12, 64, "font32")))
    if not focused:
        return back % ("FF303030", "<visible>ListItem.IsSelected</visible>") + icon("FFFFFFFF", "") + logo
    here = "<visible>Control.HasFocus(10)</visible>"
    away = "<visible>!Control.HasFocus(10)</visible>"
    return (back % (ACCENT, here) + back % ("FF303030", "<visible>!Control.HasFocus(10) + ListItem.IsSelected</visible>")
            + icon("FF000000", here) + icon("FFFFFFFF", away) + logo
            + '<control type="group"><visible>Control.HasFocus(10)</visible>'
            + image(100, 14, 280, 60, '<texture border="8" colordiffuse="F0303030">rounded.png</texture>')
            + label(120, 14, 250, 60, "$INFO[ListItem.Label]", "font27", extra="<aligny>center</aligny><selectedcolor>FFFFFFFF</selectedcolor>") + "</control>")


def view(name, body):
    return '<control type="group"><visible>String.IsEqual(Window.Property(view),%s)</visible><animation effect="fade" time="200">Visible</animation>%s</control>' % (name, body)


def page():
    """Hero or details on top, then the rows, scrolling together."""
    first = 2000
    dots = "".join(
        image(X + 300 + 24 * i, 635, 12, 12, "dot.png",
              "<colordiffuse>%s</colordiffuse><visible>Integer.IsGreater(Window.Property(hero.count),%d) + %sString.IsEqual(Window.Property(hero.index),%d)</visible>"
              % (color, i, no, i))
        for i in range(DOTS) for color, no in (("FFFFFFFF", ""), ("66FFFFFF", "!")))
    is_home = "String.IsEqual(Window.Property(view),home) + !String.IsEmpty(Window.Property(hero.count))"
    is_detail = "String.IsEqual(Window.Property(view),detail)"
    hero = ('<control type="group" id="200"><width>1920</width><height>800</height><visible>%s</visible>' % is_home
            # Many providers give no plot here: the title moves down, next to the button.
            + '<control type="group"><animation effect="slide" end="0,210" condition="String.IsEmpty(Window.Property(hero.plot))">Conditional</animation>'
            + label(X, 150, 1600, 90, prop("hero.title"), "font60")
            + label(X, 262, 1100, 40, prop("hero.meta"), "font27", "B3FFFFFF") + "</control>"
            + textbox(X, 350, 780, 218, prop("hero.plot"))
            + button(201, X, 604, 270, tr("Watch now"), nav(down=first)) + dots + "</control>")
    detail = ('<control type="group" id="300"><width>1920</width><height>800</height><visible>%s</visible>' % is_detail
              + image(X, 90, 400, 600, '<texture background="true">%s</texture>' % prop("detail.poster"), "<aspectratio>scale</aspectratio>")
              + label(630, 90, 1220, 90, prop("detail.title"), "font60", extra="<scroll>true</scroll>")
              + label(630, 196, 1220, 40, prop("detail.meta"), "font27", "FFFFFFFF")
              + label(630, 238, 1220, 40, prop("detail.genres"), "font27", "B3FFFFFF")
              + textbox(630, 310, 1100, 253, prop("detail.plot"))
              + button(301, 630, 604, 400, prop("detail.watch"), nav(right=302, down=first) + "<visible>!String.IsEmpty(Window.Property(detail.watch))</visible>")
              + button(302, 1050, 604, 420, prop("detail.favorite"), nav(left=301, right=303, down=first) + "<visible>!String.IsEmpty(Window.Property(detail.watch))</visible>")
              + button(303, 1490, 604, 220, tr("Trailer"), nav(left=302, down=first) + "<visible>!String.IsEmpty(Window.Property(detail.trailer))</visible>")
              + image(630, 690, 400, 8, prop("detail.progress"), "<visible>!String.IsEmpty(Window.Property(detail.progress))</visible>")
              + "</control>")
    return ('<control type="grouplist" id="100"><left>0</left><top>0</top><width>1920</width><height>1080</height>'
            '<orientation>vertical</orientation><itemgap>0</itemgap><scrolltime tween="cubic" easing="out">300</scrolltime>'
            '<visible>String.IsEqual(Window.Property(view),home) | %s</visible>%s</control>' % (is_detail, hero + detail
            + '<control type="group"><width>1920</width><height>70</height><visible>String.IsEqual(Window.Property(view),home) + String.IsEmpty(Window.Property(hero.count))</visible></control>'
            + rows(590, 60, 286, 530, poster_card, is_detail, is_home)))


def rows(height, top, item_w, item_h, draw, is_detail, is_home):
    first = 2000
    xml = ""
    for i in range(ROWS):
        id = first + i
        visible = "<visible>!String.IsEmpty(Window.Property(row.%d))</visible>" % i
        up = id - 1 if i else 201
        extra_up = "" if i else "<onup condition=\"%s\">301</onup><onup condition=\"%s\">201</onup>" % (is_detail, is_home)
        xml += ('<control type="group" id="%d"><width>1920</width><height>%d</height>%s' % (3000 + i, height, visible)
                + label(X, 0, 1700, 48, prop("row.%d" % i), "font40_title")
                + container("list", id, X - 8, top, 1770, item_h, item_w, item_h, draw,
                            nav(up=id - 1 if i else None, down=id + 1) + extra_up, "<orientation>horizontal</orientation>" + visible)
                + "</control>")
    return xml


def cinema_page():
    """What is selected, or the open title, stays on top while the rows scroll below."""
    is_home = "String.IsEqual(Window.Property(view),home)"
    is_detail = "String.IsEqual(Window.Property(view),detail)"
    top = ""
    for name, visible in (("hero", is_home), ("detail", is_detail)):
        logo = prop(name + ".logo")
        top += ('<control type="group"><visible>%s</visible>' % visible
                + image(X, 50, 620, 150, '<texture background="true">%s</texture>' % logo,
                        '<aspectratio align="left" aligny="bottom">keep</aspectratio>')
                + label(X, 110, 1100, 90, prop(name + ".title"), "font60",
                        extra="<scroll>true</scroll><visible>String.IsEmpty(Window.Property(%s.logo))</visible>" % name)
                + label(X, 216, 1100, 40, prop(name + ".meta"), "font27", "B3FFFFFF")
                + textbox(X, 266, 900, 148, prop(name + ".plot")) + "</control>")
    # People have no wide picture.
    top += image(1500, 50, 270, 364, '<texture background="true">%s</texture>' % prop("detail.poster"),
                 "<aspectratio>keep</aspectratio><visible>%s + String.IsEmpty(Window.Property(background))</visible>" % is_detail)
    watch = "<visible>!String.IsEmpty(Window.Property(detail.watch))</visible>"
    buttons = ('<control type="group" id="300"><width>1920</width><height>104</height><visible>%s + !String.IsEmpty(Window.Property(detail.watch))</visible>' % is_detail
               + button(301, X, 4, 400, prop("detail.watch"), nav(right=302, down=2000) + watch)
               + button(302, X + 420, 4, 420, prop("detail.favorite"), nav(left=301, right=303, down=2000) + watch)
               + button(303, X + 860, 4, 220, tr("Trailer"), nav(left=302, down=2000) + "<visible>!String.IsEmpty(Window.Property(detail.trailer))</visible>")
               + image(X, 88, 400, 8, prop("detail.progress"), "<visible>!String.IsEmpty(Window.Property(detail.progress))</visible>")
               + "</control>")
    return top + ('<control type="grouplist" id="100"><left>0</left><top>440</top><width>1920</width><height>640</height>'
                  '<orientation>vertical</orientation><itemgap>0</itemgap><scrolltime tween="cubic" easing="out">300</scrolltime>'
                  '<visible>%s | %s</visible>%s</control>'
                  % (is_home, is_detail, buttons + rows(320, 58, 340, 262, wide_card, is_detail, "false")))


THEME = {  # The default colors, which themes.py replaces. In Kodi's home window, as colors are not looked up in this one while a dialog is open.
    "<colordiffuse>FF181818": "background", "<colordiffuse>B8181818": "shade", "<colordiffuse>" + ACCENT: "accent",
    "<textcolor>FFFFFFFF": "text", "<selectedcolor>FFFFFFFF": "text", "<textcolor>B3FFFFFF": "secondary",
}


def themed(xml):
    for default, name in THEME.items():
        assert default in xml or name == "shade", default  # The light skin has no picture to shade.
        xml = xml.replace(default, default[:-8] + "$INFO[Window(home).Property(streamflix.theme.%s)]" % name)
    return xml


def save(name, body, attributes=""):
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<!-- Generated by tools/make_skin.py -->\n<window%s><coordinates><left>0</left>'
           '<top>0</top></coordinates><controls>\n%s\n</controls></window>\n' % (attributes, "\n".join(body)))
    target = OUT / "1080i"
    target.mkdir(parents=True, exist_ok=True)
    (target / name).write_text(xml)


def next_episode():
    """The "up next" box, bottom right."""
    x, y = 1240, 790
    save("streamflix-next.xml", [
        image(x, y, 632, 242, '<texture border="8" colordiffuse="F0181818">rounded.png</texture>'),
        image(x + 20, y + 20, 192, 108, prop("poster"), "<aspectratio>scale</aspectratio>"),
        label(x + 232, y + 16, 380, 30, tr("Up next"), "font25_title", "B3FFFFFF"),
        label(x + 232, y + 44, 380, 34, prop("episode"), "font27"),
        label(x + 232, y + 76, 380, 34, prop("title"), "font27", extra="<scroll>true</scroll>"),
        label(x + 232, y + 108, 380, 30, prop("countdown"), "font25_title", "B3FFFFFF"),
        button(10, x + 20, y + 150, 290, tr("Play now"), nav(left=None, right=11)),
        button(11, x + 326, y + 150, 286, prop("hide"), nav(left=10)),
    ])


def skip_intro():
    save("streamflix-intro.xml", [button(10, 1552, 940, 320, tr("Skip intro"), nav(left=None))])


def menu():
    """A list of choices on the right. Names have their value below, if any."""
    def row(focused):
        color = "FF000000" if focused else "FFFFFFFF"
        name = lambda y, visible: label(24, y, 590, 48, "$INFO[ListItem.Label]", "font32", color,
                                        "<selectedcolor>%s</selectedcolor><visible>%sString.IsEmpty(ListItem.Label2)</visible>%s"
                                        % (color, visible, "<scroll>true</scroll>" if focused else ""))
        return ((image(0, 0, 680, 92, '<texture border="8">rounded.png</texture>', "<colordiffuse>%s</colordiffuse>" % ACCENT) if focused else "")
                + name(22, "") + name(6, "!")
                + label(24, 50, 590, 36, "$INFO[ListItem.Label2]", "font27", "B3000000" if focused else "B3FFFFFF",
                        "<selectedcolor>%s</selectedcolor>" % ("B3000000" if focused else "B3FFFFFF"))
                + image(636, 38, 16, 16, "dot.png", "<colordiffuse>%s</colordiffuse><visible>ListItem.IsSelected</visible>" % (color if focused else ACCENT)))

    save("streamflix-menu.xml", [themed("\n".join([
        image(0, 0, 1920, 1080, "white.png", "<colordiffuse>B8181818</colordiffuse>"),
        image(1160, 0, 760, 1080, "white.png", "<colordiffuse>FF181818</colordiffuse>"),
        label(1224, 60, 640, 60, prop("heading"), "font45_title", extra="<scroll>true</scroll>"),
        container("list", 10, 1200, 150, 680, 900, 680, 96, row, nav(left=None), "<orientation>vertical</orientation>"),
    ]))])


def background(skin):
    """The picture of what is selected. The light skin has none."""
    if skin == "light":
        return ""
    place, fade = ((576, 0, 1344, 756), "gradient-cinema.png") if skin == "cinema" else ((0, 0, 1920, 1080), "gradient.png")
    shade = "String.IsEqual(Window.Property(view),season)" if skin == "cinema" else "!String.IsEqual(Window.Property(view),home) | Container(100).HasPrevious"
    return ('<control type="group"><visible>String.IsEqual(Window.Property(view),home) | String.IsEqual(Window.Property(view),detail) | String.IsEqual(Window.Property(view),season)</visible>'
        + image(*place, '<texture background="true">%s</texture>' % prop("background"), "<aspectratio>scale</aspectratio><fadetime>400</fadetime>")
        + image(*place, fade, "<colordiffuse>FF181818</colordiffuse>")
        # Details cover the whole width, and so do the rows when they scroll up: the picture has to be darker than behind the hero.
        + image(0, 0, 1920, 1080, "white.png", "<colordiffuse>B8181818</colordiffuse><visible>%s</visible>" % shade
                + '<animation effect="fade" time="300">VisibleChange</animation>')
        + "</control>")


def still(xml):
    """Without movement, for slow devices."""
    xml = re.sub(r"<animation .*?</animation>", "", xml)
    xml = re.sub(r"<fadetime>\d+</fadetime>", "<fadetime>0</fadetime>", xml)
    return re.sub(r"<scrolltime[^>]*>\d+</scrolltime>", "<scrolltime>0</scrolltime>", xml)


def window(skin=""):
    heading = label(X, 50, 1700, 60, prop("title"), "font45_title")
    body = [
        image(0, 0, 1920, 1080, "white.png", "<colordiffuse>FF181818</colordiffuse>"),
        background(skin),
        cinema_page() if skin == "cinema" else page(),
        view("grid", heading + container("panel", 400, X - 8, 130, 1730, 950, 286, 530, poster_card, nav(), "<orientation>vertical</orientation>")),
        view("providers", heading + container("panel", 600, X - 8, 130, 1730, 950, 286, 300, provider_card, nav(), "<orientation>vertical</orientation>")),
        view("profiles", heading + container("panel", 700, X - 8, 130, 1730, 950, 286, 340, profile_card, nav(), "<orientation>vertical</orientation>")),
        view("season", heading + container("fixedlist", 500, X - 8, 220, 1770, 700, 660, 700, episode_card, nav(),
                                           "<orientation>horizontal</orientation><focusposition>0</focusposition>")),
        label(X, 480, 1620, 60, prop("empty"), "font32", "B3FFFFFF", "<align>center</align>"),
        # Drawn last, so the names shown next to the icons stay on top.
        '<control type="group">' + container("list", 10, 20, 108, 400, 864, 400, 96, sidebar_item, nav(left=None, right=99)) + "</control>",
        '<control type="button" id="99"><left>-10</left><width>1</width><height>1</height><label></label><texturefocus/><texturenofocus/></control>',
        '<control type="group"><visible>!String.IsEmpty(Window.Property(busy))</visible><animation effect="fade" delay="300" time="200">Visible</animation>'
        + image(870, 450, 180, 180, '<texture border="8" colordiffuse="C0000000">rounded.png</texture>')
        + "".join(image(918 + 34 * i, 532, 16, 16, "dot.png",
                        '<animation effect="fade" start="20" end="100" time="450" delay="%d" pulse="true" condition="true">Conditional</animation>' % (150 * i))
                  for i in range(3)) + "</control>",
    ]
    xml = "\n".join(body)
    save("streamflix%s.xml" % (skin and "-" + skin), [still(themed(xml)) if skin == "light" else themed(xml)])


textures()
next_episode()
skip_intro()
menu()
for skin in ("", "cinema", "light"):  # SKINS in app.py.
    window(skin)
