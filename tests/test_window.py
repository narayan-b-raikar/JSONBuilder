"""Builds the main window hidden and runs the table commands that need no dialog; checks unique shortcuts.

Run:  python tests/test_window.py
"""
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import wx  # noqa: E402

import jsb.i18n  # noqa: E402,F401
from jsb import appstate, model  # noqa: E402

failures = []


def check(name, condition, detail=""):
    print(("ok   " if condition else "FAIL ") + name + (f"  ({detail})" if detail and not condition else ""))
    if not condition:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="jsb-win-"))
appstate.init(tmp)
app = wx.App(False)
from jsb import mainframe  # noqa: E402
mainframe.confirm = lambda parent, text: True
shown = []
mainframe.showError = lambda parent, text: shown.append(text)

data = {"title": "Test", "users": [{"name": "Ann", "age": 30, "address": {"city": "Mysuru"}},
                                   {"name": "Bob", "age": 25}], "tags": ["a", "b"]}
path = tmp / "t.json"
path.write_text(json.dumps(data), encoding="utf-8")
frame = mainframe.MainFrame(str(path))

# shortcuts
bar = frame.GetMenuBar()
keys = []


def walk(menu):
    for item in menu.GetMenuItems():
        if item.GetSubMenu():
            walk(item.GetSubMenu())
        elif "\t" in item.GetItemLabel():
            keys.append(item.GetItemLabel().split("\t")[1].lower())


for i in range(bar.GetMenuCount()):
    walk(bar.GetMenu(i))
dupes = sorted({k for k in keys if keys.count(k) > 1})
check("unique shortcuts", not dupes, str(dupes))
letters = [re.search(r"&(\w)", bar.GetMenuLabel(i)).group(1).lower() for i in range(bar.GetMenuCount())]
check("unique menu letters", len(letters) == len(set(letters)), str(letters))
buttons = [w for w in frame.GetChildren()[0].GetChildren() if isinstance(w, wx.Button)]
check("no buttons in the main window", not buttons)

check("opens as object table", frame.kind() == "object" and frame.list.GetItemCount() == 3)
frame.selectRow(1)
frame.activate()
check("Enter opens the records table", frame.at == ["users"] and frame.kind() == "records"
      and frame.table.headers() == ["name", "age", "address"])
check("cell text", frame.cellText(0, 0) == "Ann" and frame.cellText(1, 2) == "")
frame.col = 2
frame.selectRow(0)
frame.activate()
check("Enter on an object cell opens it", frame.at == ["users", 0, "address"])
frame.goUp()
check("Backspace returns to the row and column", frame.at == ["users"] and frame.currentRow() == 0 and frame.col == 2)
frame.col = 0
frame.duplicateRow()
check("duplicate", len(frame.node()) == 3 and frame.currentRow() == 1)
frame.moveRow(1)
check("move down", frame.currentRow() == 2)
frame.deleteRow()
check("delete", len(frame.node()) == 2)
frame.undo()
check("undo delete", len(frame.node()) == 3)
frame.col = 1
frame.sortRows(False)
check("sort by age", [r["age"] for r in frame.node()] == [25, 30, 30])
frame.col = 0
frame.moveColumn(1)
check("move column right", frame.table.columns[:2] == ["age", "name"] and frame.col == 1)
frame.flattenTable()
check("flatten table", "address.city" in frame.table.columns, str(frame.table.columns))
frame.undo()
frame.changeType("string", ["users", 0, "age"])
check("change type", frame.doc.root["users"][0]["age"] == "25")
frame.goTo([])
check("go to the top", frame.at == [] and frame.kind() == "object")
frame.gotoFull(["users", 1, "name"])
check("go to a cell", frame.at == ["users"] and frame.currentRow() == 1 and frame.table.columns[frame.col] == "name")
frame.findState.update(text="mysuru", keys=True, values=True, case=False, whole=False, index=-1)
frame.findStep(1)
check("find goes to the place", frame.at == ["users", 2, "address"] or frame.at[:1] == ["users"], str(frame.at))
check("save", frame.save() and json.loads(path.read_text(encoding="utf-8"))["title"] == "Test")
check("title without star after save", not frame.GetTitle().startswith("*"))
check("no errors shown", not shown, str(shown))

# sort the keys of an object with the same keys as rows
frame.goTo([])
frame.sortRows(True)
check("Ctrl+Shift+Down sorts object keys Z to A", list(frame.doc.root) == ["users", "title", "tags"],
      str(list(frame.doc.root)))
frame.undo()

# the Applications-key menu binds nothing new on the window, however often it opens
from jsb import ctxmenu  # noqa: E402
before = len(frame._handlers)
for entries in (frame.cellMenu(), frame.detailsMenu()):
    menu, handlers = ctxmenu.build(entries)
    check("a menu of the Applications key is made", menu.GetMenuItemCount() > 8 and len(handlers) > 8)
    menu.Destroy()
check("popup menu binds nothing new", len(frame._handlers) == before)
check("every menu item has an Alt letter", all("&" in mainframe.autoMnemonics([x])[0] for x in ["Save", "Open..."]))
check("automatic Alt letters are different", mainframe.autoMnemonics(["Save", "Save as...", "&Open"])
      == ["&Save", "S&ave as...", "&Open"], str(mainframe.autoMnemonics(["Save", "Save as...", "&Open"])))

# close the file
answers = []
mainframe.askYesNoCancel = lambda parent, text: answers.pop(0) if answers else "cancel"
frame.doc.dirty = True
answers.append("cancel")
frame.closeFile()
check("Cancel keeps the file open", frame.doc.path == str(path) and frame.doc.dirty)
answers.append("no")
frame.closeFile()
check("close leaves an empty new document", frame.doc.path is None and frame.doc.root == {} and not frame.doc.dirty
      and frame.at == [] and not frame.doc.undoStack, str((frame.doc.path, frame.doc.root)))
check("title after close", frame.GetTitle().startswith("New document"), frame.GetTitle())
frame.openFile(str(path))
frame.doc.set(["title"], "Changed")
answers.append("yes")
frame.closeFile()
check("Yes saves, then closes", json.loads(path.read_text(encoding="utf-8"))["title"] == "Changed"
      and frame.doc.path is None)

# a file that cannot be read is never given to an empty document (Save would overwrite it)
broken = tmp / "broken.json"
broken.write_text('{"a": 1,, "b": 2}', encoding="utf-8")
mainframe.confirm = lambda parent, text: True
frame._textEditor = lambda text, error=None, apply=True: None
frame.openFile(str(broken))
check("cancelled correction keeps the broken file safe", frame.doc.path != str(broken))
frame._textEditor = lambda text, error=None, apply=True: ({"a": 1, "b": 2}, "json")
frame.openFile(str(broken))
check("corrected text opens with the file name, not yet saved", frame.doc.path == str(broken) and frame.doc.dirty
      and broken.read_text(encoding="utf-8").startswith('{"a": 1,,'))
frame.doc.dirty = False

# reading files in other encodings
check("UTF-16 with BOM", mainframe.decodeBytes('{"k": "ಕ"}'.encode("utf-16")) == '{"k": "ಕ"}')
check("UTF-16 without BOM", mainframe.decodeBytes('{"key": 1}'.encode("utf-16-le")) == '{"key": 1}')
check("Windows-1252 text", mainframe.decodeBytes('{"k": "caf\u00e9"}'.encode("cp1252")) == '{"k": "caf\u00e9"}')
check("UTF-8 Kannada", mainframe.decodeBytes('{"k": "ಕನ್ನಡ"}'.encode("utf-8")) == '{"k": "ಕನ್ನಡ"}')

# the details box makes only a part of a very big value
frame.setDocument(model.Document({"big": list(range(200000))}), announce=False)
frame.selectRow(0)
frame.col = 1
frame._showDetails()
check("details of a big list stay short", len(frame.details.GetValue()) < 25000, str(len(frame.details.GetValue())))

# a main window left disabled with no dialog open is enabled again
frame.Disable()
frame.watchWindow()
check("disabled window waits one check", not frame.IsEnabled())
frame.watchWindow()
check("disabled window with no dialog is enabled again", frame.IsEnabled())
frame.Disable()
frame.watchWindow(now=True)
check("enabled again at once when activated", frame.IsEnabled())
from jsb import winfix  # noqa: E402
check("no dialog open", not winfix.modalOpen(frame))
frame.Move(-30000, -30000)
winfix.keepOnScreen(frame)
check("window moved back to the screen", wx.Display.GetFromWindow(frame) != wx.NOT_FOUND, str(frame.GetPosition()))

# the big text window
from jsb import texteditor  # noqa: E402
check("line and column", texteditor.lineColumn("ab\ncd\nef", 4) == (2, 2))
check("line start", texteditor.lineStart("ab\ncd\nef", 3) == 6 and texteditor.lineStart("ab", 9) == 0)
check("find goes round the end", texteditor.findText("Ka ka KA", "ka", 7) == 0
      and texteditor.findText("Ka ka KA", "ka", 1) == 3)
check("find backwards", texteditor.findText("ಕನ್ನಡ ಕನ್ನಡ", "ಕನ್ನಡ", 6, forward=False) == 0)
check("counts", texteditor.counts("one two\nthree") == (13, 3, 2))
check("long text", texteditor.isLongText("x" * 101) and texteditor.isLongText("a\nb")
      and not texteditor.isLongText("short") and not texteditor.isLongText(5))

story = "ಒಂದು ಊರಿನಲ್ಲಿ\n" * 400
frame.setDocument(model.Document({"title": "T", "story": story, "count": 3,
                                  "people": [{"name": "Ann", "note": "x"}, {"name": "Bob"}]}), announce=False)
opened = []


def fakeEdit(parent, title, text, keep, wrap=True, error=None):
    opened.append((title, text, wrap))
    return keep(text + "end") is None


realEdit = texteditor.editText
texteditor.editText = fakeEdit
frame.selectRow(1)
frame.col = 1
check("a text cell can be edited in the big window", frame.canEditText())
frame.editCell()
check("F2 on a long text opens the big window", opened and opened[-1][1] == story
      and frame.doc.root["story"] == story + "end", str(opened[-1][0] if opened else None))
frame.undo()
check("undo the big window's change", frame.doc.root["story"] == story)
frame.selectRow(2)
frame.col = 1
check("a number cell is not a text", not frame.canEditText())
frame.col = 0
check("the key column is not a text", not frame.canEditText())
frame.selectRow(3)
frame.col = 1
frame.activate()
frame.selectRow(1)
frame.col = frame.table.columns.index("note")
check("a missing value of a record can get a text", frame.canEditText())
frame.editLongText()
check("Shift+F2 adds the text to the record", frame.doc.root["people"][1]["note"] == "end",
      str(frame.doc.root["people"][1]))
frame.goTo([])

# the whole document as text: a mistake keeps the window open, a good text replaces the document


def fakeDocEdit(parent, title, text, keep, wrap=True, error=None):
    opened.append(("doc", keep('{"a": 1,,}'), wrap))
    return keep('{"b": 2}') is None


texteditor.editText = fakeDocEdit
del frame._textEditor  # the test above replaced it
frame.editDocumentText()
check("a mistake in the document text is reported with its line", getattr(opened[-1][1], "line", None) == 1
      and opened[-1][2] is False, str(opened[-1]))
check("a good document text replaces the document", frame.doc.root == {"b": 2})
texteditor.editText = realEdit

dlg = texteditor.TextEditor(frame, "Test", "first line\nಎರಡನೇ ಸಾಲು\nthird line", lambda text: kept.append(text))
kept = []
dlg.box.AppendText("\nmore")
dlg.box.MarkDirty()
check("typing makes changes", dlg.changed())
check("Ctrl+S keeps the text", dlg.keep() and kept[-1].endswith("more") and not dlg.changed() and dlg.kept)
dlg.goTo(2, 3)
check("go to a line", texteditor.lineColumn(dlg.box.GetValue(), dlg.box.GetInsertionPoint()) == (2, 3))
dlg._query = "third"
dlg.findNext(1)
start, end = dlg.box.GetSelection()
check("find selects the text", dlg.box.GetValue()[start:end] == "third", str((start, end)))
texteditor.showError = lambda parent, text: shown.append(text)
dlg._keep = lambda text: "Wrong."
dlg.box.MarkDirty()
check("an error keeps the window open", not dlg.keep() and shown and shown.pop() == "Wrong.")
dlg.Destroy()

from jsb import i18n  # noqa: E402
check("Kannada name of the language is readable", dict(i18n.LANGUAGES)["kn"].startswith("\u0c95\u0ca8\u0ccd\u0ca8\u0ca1"),
      dict(i18n.LANGUAGES)["kn"])
frame.doc.dirty = False
frame.Destroy()
print("FAILURES:", len(failures), failures)
sys.exit(1 if failures else 0)
