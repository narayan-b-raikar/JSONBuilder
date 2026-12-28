"""Opens the menus of the Applications key, Shift+F10 and the right click, reads their lines and chooses some.

Run on Windows:  python tests/test_context_menus.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import wx  # noqa: E402

import jsb.i18n  # noqa: E402,F401
import menuprobe  # noqa: E402
from jsb import appstate, model  # noqa: E402
menuprobe.orLeaveOut()

failures = []


def check(condition, name):
    print(("ok   " if condition else "FAIL ") + name, flush=True)
    if not condition:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="jsb-menu-"))
appstate.init(tmp)
app = wx.App(False)
from jsb import forms, mainframe, texteditor  # noqa: E402

copied = []
mainframe.copyText = copied.append
path = tmp / "t.json"
path.write_text(json.dumps({"title": "Test", "users": [{"name": "Ann", "age": 30}, {"name": "Bob", "age": 25}]}),
                encoding="utf-8")
frame = mainframe.MainFrame(str(path))
frame.Show()


def steps():
    yield 0.8
    frame.Raise()
    three = menuprobe.threeWays
    frame.selectRow(1)
    rect = frame.list.GetItemRect(1)
    yield from three(check, "table", frame.list, ["Open the value in the cell", "Edit the cell", "Copy the cell value",
                                                   "Add...", "Delete the row", "Edit", "View", "Row", "Column", "Value"],
                     line=wx.Point(rect.x + 30, rect.y + rect.height // 2))
    yield from menuprobe.openMenu("apps", choose="Open the value in the cell")
    check(frame.at == ["users"], f"Open opens the list of users: {frame.at}")
    rect = frame.list.GetItemRect(1)
    menu = yield from menuprobe.openMenu("click", frame.list.ClientToScreen(rect.x + 240, rect.y + rect.height // 2))
    check(menu is not None and frame.currentRow() == 1 and frame.col == 1,
          f"a right click is about the cell under the pointer: row {frame.currentRow()}, column {frame.col}")
    menu = yield from menuprobe.openMenu("shift+f10", choose="Copy the cell value")
    top = frame.list.ClientToScreen(rect.TopLeft).y
    check(0 <= menu.rect.y - top <= 60, "the keyboard opens the menu under the row")
    check(copied[-1:] == ["25"], f"Copy the cell value: {copied}")
    yield from menuprobe.openMenu("apps", choose="Delete the row")
    check(len(frame.doc.root["users"]) == 1, "Delete the row")
    frame.undo()

    yield from three(check, "cell details", frame.details, ["Copy all the details", "Select all", "Edit the cell",
                                                             "Copy the path", "Back to the table"])
    frame.details.SelectAll()
    yield from menuprobe.openMenu("apps", choose="Copy the selected text")
    check(len(copied) == 2 and "Bob" in copied[-1] or "Ann" in copied[-1], f"Copy the selected text: {copied[-1:]}")
    yield from menuprobe.openMenu("apps", choose="Back to the table")
    check(wx.Window.FindFocus() is frame.list, "Back to the table")

    frame.setDocument(model.Document({}), announce=False)
    yield from three(check, "empty document", frame.list, ["Add..."],
                     line=wx.Point(60, 80))
    frame.openFile(str(path))

    tree = mainframe.TreeDialog(frame, frame.doc.root, ["users"])
    tree.Show()
    yield 0.4
    yield from three(check, "tree", tree.tree, ["Go there", "Copy the path", "Copy the value"])
    tree._select(["users"])
    yield from menuprobe.openMenu("apps", choose="Copy the path")
    check(copied[-1] == model.pathString(["users"]), f"Copy the path: {copied[-1]}")
    yield from menuprobe.openMenu("apps", choose="Open this branch")
    check(tree.tree.IsExpanded(tree.tree.GetSelection()), "Open this branch")
    tree.Destroy()

    kept = []
    window = texteditor.TextEditor(frame, "Test", "one\ntwo", kept.append)
    window.Show()
    yield 0.4
    yield from three(check, "big text window", window.box, ["Select all", "Find...", "Go to line", "Keep the text"])
    window.box.AppendText(" three")
    window.box.MarkDirty()
    yield from menuprobe.openMenu("apps", choose="Keep the text")
    check(bool(kept) and kept[-1].endswith("three"), f"Keep the text: {kept}")
    window.Destroy()

    results = []

    def choose():
        results.append(forms.pickOne(frame, "Which?", ["one", "two", "three"], 1))
    wx.CallLater(100, choose)
    yield 0.8
    menu = yield from menuprobe.openMenu("apps")
    check(menu is not None and menu.has("Choose this one", "Copy this line", "Copy all the lines"),
          f"a list to choose from: {menu!r}")
    yield from menuprobe.openMenu("apps", choose="Choose this one")
    yield 0.5
    check(results == [1], f"Choose this one chooses it: {results}")


def done(error):
    if error:
        print(error, flush=True)
        failures.append("stopped with an error")
    print("FAILURES:", len(failures), failures, flush=True)
    os._exit(1 if failures else 0)


wx.CallLater(300, menuprobe.run, steps(), done)
wx.CallLater(240_000, done, "timed out")
app.MainLoop()
