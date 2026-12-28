"""Run: python3 tests/test_translations.py   Checks every language, so also the ones sent by contributors."""
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
ADDON = ROOT / "plugin.video.streamflix"
FOLDER = ADDON / "resources/language"


def read(language):
    text = (FOLDER / language / "strings.po").read_text(encoding="utf-8")
    entries = re.findall(r'msgctxt "#(\d+)"\nmsgid "(.*)"\nmsgstr "(.*)"\n', text)
    assert len(entries) == text.count("msgctxt"), "%s: each entry needs msgctxt, msgid and msgstr on one line each" % language
    return {id: (english, translated) for id, english, translated in entries}


english = read("resource.language.en_gb")
texts = {text for text, _ in english.values()}
assert len(texts) == len(english), "the same text twice"

code = "".join(path.read_text() for path in [*ADDON.glob("*.py"), ROOT / "tools/make_skin.py"])
used = set(re.findall(r'\btr\("([^"]+)"\)', code))
assert used <= texts, "missing from strings.po: %s" % (used - texts)
used |= set(re.findall(r'\("\w*", "([^"]+)"\)', re.search(r"^SKINS = .*", code, re.M)[0]))
assert used <= texts, "missing from strings.po: %s" % (used - texts)
labels = {english[id][0] for id in re.findall(r'label="(\d+)"', (ADDON / "resources/settings.xml").read_text())}
assert texts == used | labels, "no longer used: %s" % (texts - used - labels)

placeholders = re.compile(r"%[sd]")
for folder in FOLDER.iterdir():
    for id, (text, translated) in read(folder.name).items():
        assert id in english and english[id][0] == text, "%s #%s: msgid must stay in English" % (folder.name, id)
        assert not translated or placeholders.findall(text) == placeholders.findall(translated), (
            "%s #%s: keep %s" % (folder.name, id, placeholders.findall(text)))
italian = read("resource.language.it_it")
assert italian.keys() == english.keys() and all(translated for _, translated in italian.values())
print("ok")
