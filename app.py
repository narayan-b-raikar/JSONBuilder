# JSON Builder, an accessible JSON viewer and editor.
# License: GNU General Public License v3 (GPL-3.0)

"""Start JSON Builder.

Run:  python app.py [file.json]     (or JSONBuilder.exe after build_exe.bat; a file can be dropped on it)
"""

import sys

import wx

from jsb import appstate, i18n


def main():
    appstate.init()
    i18n.install(appstate.settings.option("language"))
    app = wx.App(False)
    from jsb.mainframe import MainFrame  # after _() is installed
    path = next((a for a in sys.argv[1:] if not a.startswith("-")), None)
    frame = MainFrame(path)
    frame.Show()
    frame.Raise()
    frame.list.SetFocus()
    app.MainLoop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
