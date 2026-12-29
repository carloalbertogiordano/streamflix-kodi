"""Turns the packed addon into a Kodi repository, ready to be served as static files:
python3 tools/make_repo.py https://<owner>.github.io/<name>   ->   dist/repo"""
import hashlib
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
URL = sys.argv[1].rstrip("/")
OUT = ROOT / "dist/repo"
ADDON = ROOT / "plugin.video.streamflix"
REPOSITORY = """<addon id="repository.streamflix" name="StreamFlix Repository" version="1.0.0" provider-name="streamflix-kodi">
  <requires><import addon="xbmc.addon" version="12.0.0"/></requires>
  <extension point="xbmc.addon.repository" name="StreamFlix Repository">
    <dir>
      <info compressed="false">{url}/addons.xml</info>
      <checksum verify="sha256">{url}/addons.xml.sha256</checksum>
      <datadir zip="true">{url}</datadir>
      <hashes>sha256</hashes>
    </dir>
  </extension>
  <extension point="xbmc.addon.metadata">
    <summary lang="en_GB">Installs and updates StreamFlix</summary>
    <summary lang="it_IT">Installa e aggiorna StreamFlix</summary>
    <platform>all</platform>
    <license>GPL-3.0-only</license>
    <assets><icon>icon.png</icon></assets>
  </extension>
</addon>
""".format(url=URL)


def checksum(path):
    path.with_name(path.name + ".sha256").write_text(hashlib.sha256(path.read_bytes()).hexdigest())


shutil.rmtree(OUT, ignore_errors=True)
addon = ET.parse(ADDON / "addon.xml").getroot()
version = addon.get("version")
folder = OUT / "plugin.video.streamflix"
(folder / "resources").mkdir(parents=True)
package = folder / ("plugin.video.streamflix-%s.zip" % version)
shutil.copy(ROOT / "dist" / package.name, package)
shutil.copy(ADDON / "resources/icon.png", folder / "resources/icon.png")
checksum(package)

folder = OUT / "repository.streamflix"
folder.mkdir()
shutil.copy(ADDON / "resources/icon.png", folder / "icon.png")
repository = folder / "repository.streamflix-1.0.0.zip"
with zipfile.ZipFile(repository, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.writestr("repository.streamflix/addon.xml", REPOSITORY)
    archive.write(ADDON / "resources/icon.png", "repository.streamflix/icon.png")
checksum(repository)

addons = ET.Element("addons")
addons.extend([addon, ET.fromstring(REPOSITORY)])
ET.ElementTree(addons).write(OUT / "addons.xml", encoding="UTF-8", xml_declaration=True)
checksum(OUT / "addons.xml")
# Kodi's file manager browses the links of this page, but ignores those into subfolders. After that it takes a file missing
# from the page as not there, so without the last two the repository could not be read right after installing it.
shutil.copy(repository, OUT)
(OUT / "index.html").write_text("<!DOCTYPE html><title>StreamFlix for Kodi</title>\n" + "".join(
    '<a href="{0}">{0}</a><br>\n'.format(name) for name in (repository.name, "addons.xml", "addons.xml.sha256")))
print(OUT, version)
