"""Tests of the JSON model (no window). Run:  python tests/test_model.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import jsb.i18n  # noqa: E402,F401
from jsb import model  # noqa: E402

failures = []


def check(name, condition, detail=""):
    print(("ok   " if condition else "FAIL ") + name + (f"  ({detail})" if detail and not condition else ""))
    if not condition:
        failures.append(name)


data = {"users": [{"name": "Ann", "age": 30}, {"name": "Bob", "city": "Mysuru"}, 5], "ok": True, "n": None}
t = model.tableOf(data)
check("object table", t.kind == "object" and t.headers()[0] == "Key" and t.text(0, 1) == "[3 items]")
t = model.tableOf(data["users"])
check("records table with all columns and a value column",
      t.kind == "records" and t.columns[:3] == ["name", "age", "city"] and t.columns[-1] == model.VALUE_COLUMN
      and t.text(1, 1) == "" and t.text(2, 3) == "5", str(t.columns))
check("record cell path", t.valuePath(1, 2) == [1, "city"])
check("array table", model.tableOf([1, "a", [2]]).kind == "array" and model.tableOf([1, "a"]).text(1, 0) == "2")

path = ["users", 1, "first name"]
check("path text", model.pathString(path) == '$.users[1]["first name"]')
check("path parse", model.parsePath('$.users[1]["first name"]') == path
      and model.parsePath("users/1/name") == ["users", 1, "name"])
check("path parse against data", model.parsePath("users.0.name", data) == ["users", 0, "name"])

check("guess", [model.guessValue(x) for x in ["12", "1.5", "true", "null", "abc", "", "[1]", "007"]]
      == [12, 1.5, True, None, "abc", "", [1], "007"], str([model.guessValue(x) for x in ["007"]]))
check("convert text", model.convertText("12.5", "number") == 12.5 and model.convertText("yes", "boolean") is True)
check("convert value", model.convertValue("42", "number") == 42 and model.convertValue(3, "array") == [3]
      and model.convertValue({"a": 1}, "string") == '{"a": 1}')

value, fmt = model.parse('{"a": 1, // note\n "b": [1,2,],}')
check("JSON with comments and trailing commas", value == {"a": 1, "b": [1, 2]} and fmt == "jsonc")
value, fmt = model.parse('{"a":1}\n{"a":2}\n')
check("JSON Lines", value == [{"a": 1}, {"a": 2}] and fmt == "jsonl")
try:
    model.parse('{"a": }')
    check("error with line and column", False)
except model.JsonError as error:
    check("error with line and column", error.line == 1 and error.column > 0)
check("dumps", model.dumps({"a": [1]}, indent=None) == '{"a":[1]}'
      and model.dumps([{"a": 1}], fmt="jsonl") == '{"a":1}\n')

csvText = "name,age,active\nAnn,30,true\nBob,,false\n"
records = model.fromCsv(csvText)
check("CSV import", records == [{"name": "Ann", "age": 30, "active": True}, {"name": "Bob", "age": "",
                                                                               "active": False}], str(records))
check("CSV export", model.toCsv(records).splitlines()[1] == "Ann,30,true")

doc = model.Document({"items": [{"a": 1, "b": 2}, {"a": 3}]})
doc.addColumn(["items"], "c", "x", after="a")
check("add column after", list(doc.root["items"][0]) == ["a", "c", "b"] and doc.root["items"][1]["c"] == "x")
doc.renameColumn(["items"], "c", "see")
doc.moveColumn(["items"], "see", 1)
check("rename and move column", list(doc.root["items"][0]) == ["a", "b", "see"])
doc.sortRows(["items"], "a", descending=True)
check("sort rows", [r["a"] for r in doc.root["items"]] == [3, 1])
doc.undo()
check("undo sort", [r["a"] for r in doc.root["items"]] == [1, 3])
doc.redo()
check("redo sort", [r["a"] for r in doc.root["items"]] == [3, 1])
failed = doc.convertColumn(["items"], "see", "number")
check("convert column counts failures", failed == 2)
check("new record", doc.newRecord(["items"]) == {"a": 0, "see": "", "b": 0}, str(doc.newRecord(["items"])))
doc.renameKey([], "items", "rows")
doc.addKey([], "title", "T", 0)
check("object keys keep order", list(doc.root) == ["title", "rows"])
doc.set(["rows", 0, "a"], 99)
check("set and undo set", doc.root["rows"][0]["a"] == 99 and doc.undo() and doc.root["rows"][0]["a"] == 3)
doc.set([], [1, 2])
doc.undo()
check("undo of replacing the whole document", isinstance(doc.root, dict))

check("find", model.find(data, "bob") == [["users", 1, "name"]])
new, count = model.replaceAll(data, "Mysuru", "Bengaluru")
check("replace", count == 1 and new["users"][1]["city"] == "Bengaluru" and data["users"][1]["city"] == "Mysuru")
diff = model.compare({"a": 1, "b": [1]}, {"a": 2, "b": [1, 2], "c": 0})
check("compare", [(d[0], d[1]) for d in diff] == [(["a"], "changed"), (["b", 1], "added"), (["c"], "added")])
check("flatten", model.unflatten(model.flatten({"a": {"b": 1, "c": {"d": 2}}})) == {"a": {"b": 1, "c": {"d": 2}}})
schema = model.makeSchema(data["users"][:2])
check("schema required only in all records", schema["items"]["required"] == ["name"], str(schema["items"]))
check("valid against own schema", model.validate(data["users"][:2], schema) == [])
problems = model.validate([{"age": "x"}], schema)
check("schema problems", len(problems) == 2, str(problems))
stats = model.columnStatistics(data["users"], "age")
check("column statistics", stats["count"] == 1 and stats["missing"] == 2 and stats["average"] == 30)
check("remove empty", model.removeEmpty({"a": "", "b": [None, 1], "c": {}}) == {"b": [1]})

print("FAILURES:", len(failures), failures)
sys.exit(1 if failures else 0)
