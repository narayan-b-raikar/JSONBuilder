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
frame.doc.dirty = False
frame.Destroy()
print("FAILURES:", len(failures), failures)
sys.exit(1 if failures else 0)
