# JSON Builder, an accessible JSON viewer and editor.
# License: GNU General Public License v3 (GPL-3.0)

"""Start JSON Builder.

Run:  python app.py [file.json]     (or JSONBuilder.exe after build_exe.bat; a file can be dropped on it)
"""

import sys

import wx

from jsb import appstate, i18n


def _logUncaught(kind, value, trace):
    """Errors that no handler caught go to errors.log (the built program has no console to show them)."""
    import traceback
    appstate.logError("Uncaught error:\n" + "".join(traceback.format_exception(kind, value, trace)))


def main():
    appstate.init()
    sys.excepthook = _logUncaught
    try:
        import faulthandler
        crashLog = open(appstate.dataDir / "crash.log", "a", encoding="utf-8")  # noqa: SIM115 (open for the run)
        faulthandler.enable(crashLog)
    except Exception:
        pass
    i18n.install(appstate.settings.option("language"))
    app = wx.App(False)
    from jsb import winfix
    from jsb.mainframe import MainFrame  # after _() is installed
    path = next((a for a in sys.argv[1:] if not a.startswith("-")), None)
    frame = MainFrame()
    winfix.keepOnScreen(frame)
    frame.Show()
    frame.Raise()
    frame.list.SetFocus()
    if path:
        # opened once the window is shown, so a message about the file is never hidden behind other windows
        wx.CallAfter(frame.openFile, path)
    winfix.startHangWatch(appstate.logError)
    app.MainLoop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
