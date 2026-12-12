# JSON Builder, an accessible JSON viewer and editor.
# License: GNU General Public License v3 (GPL-3.0)

"""Settings and recent files, kept in the "data" folder next to the program (or %APPDATA%\\JSONBuilder)."""

import json
import os
import sys
from pathlib import Path

dataDir = None
settings = None

DEFAULTS = {
    "language": "auto",
    "indent": "2",            # "2", "4", "tab" or "none"
    "sortKeysOnSave": False,
    "asciiOnly": False,
    "speakColumn": True,      # say the column name when moving with Left and Right
    "recent": [],
}


def programDir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _writable(folder):
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".write-test"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


class Settings(dict):
    def __init__(self, folder):
        super().__init__(DEFAULTS)
        self.path = Path(folder) / "settings.json"
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                self.update(stored)
        except (OSError, ValueError):
            pass

    def option(self, key):
        return self.get(key, DEFAULTS.get(key))

    def save(self):
        try:
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(self, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(self.path)
        except OSError:
            pass

    def addRecent(self, path):
        recent = [p for p in self.option("recent") if os.path.normcase(p) != os.path.normcase(path)]
        self["recent"] = ([path] + recent)[:12]
        self.save()


def init(dataFolder=None):
    global dataDir, settings
    if dataFolder:
        dataDir = Path(dataFolder)
    else:
        dataDir = programDir() / "data"
        if not _writable(dataDir):
            dataDir = Path(os.environ.get("APPDATA") or Path.home()) / "JSONBuilder"
    dataDir.mkdir(parents=True, exist_ok=True)
    settings = Settings(dataDir)


def logError(text):
    """Add a dated line to errors.log in the data folder (never raises)."""
    try:
        import datetime
        folder = dataDir or (programDir() / "data")
        with open(Path(folder) / "errors.log", "a", encoding="utf-8") as stream:
            stream.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {text}\n")
    except Exception:
        pass


def indentValue():
    value = settings.option("indent")
    if value == "none":
        return None
    if value == "tab":
        return "tab"
    try:
        return int(value)
    except ValueError:
        return 2
