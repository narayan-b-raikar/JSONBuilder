# JSON Builder, an accessible JSON viewer and editor.
# License: GNU General Public License v3 (GPL-3.0)

"""Translations: installs _() for the whole program (gettext domain "jsonbuilder", folder locale)."""

import builtins
import gettext
import locale

LANGUAGES = (("auto", "Windows language"), ("en", "English"), ("kn", "à²•à²¨à³à²¨à²¡ (Kannada)"))
_current = "en"


def _windowsLanguage():
    try:
        import ctypes
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        name = locale.windows_locale.get(lcid, "")
    except Exception:
        name = (locale.getlocale()[0] or "")
    return name.split("_")[0].lower()


def install(choice="auto", localeDir=None):
    """Install _() for choice (auto, en or kn). Without a translation the English texts are used."""
    global _current
    from . import appstate
    lang = _windowsLanguage() if choice == "auto" else choice
    folder = localeDir or (appstate.programDir() / "locale")
    try:
        translation = gettext.translation("jsonbuilder", localedir=str(folder), languages=[lang])
        _current = lang
    except OSError:
        translation = gettext.NullTranslations()
        _current = "en"
    builtins.__dict__["_"] = translation.gettext
    return _current


def language():
    return _current


builtins.__dict__.setdefault("_", lambda text: text)
