"""Moves to another StreamFlix Desktop commit and raises the addon version: python3 tools/bump.py <commit>
Prints the new version, or nothing if that commit is already in use."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
commit = sys.argv[1]
assert re.fullmatch("[0-9a-f]{40}", commit), "not a commit: %r" % commit
current = ROOT / "backend/upstream-commit"
if current.read_text().strip() != commit:
    current.write_text(commit + "\n")
    addon = ROOT / "plugin.video.streamflix/addon.xml"
    text, version = addon.read_text(), None

    def raised(match):
        global version
        version = "%s%d" % (match[2], int(match[3]) + 1)
        return match[1] + version

    text = re.sub(r'(<addon [^>]*\bversion=")(\d+\.\d+\.)(\d+)', raised, text, count=1)
    addon.write_text(text)
    print(version)
