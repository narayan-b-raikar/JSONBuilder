# JSON Builder

A portable Windows program to see, edit and build JSON files as tables, made for screen reader users
(NVDA, JAWS). Licence: GNU GPL version 3.

## How JSON is shown

Every part of a document is one table:

| Part | Rows | Columns |
|---|---|---|
| object `{ }` | its keys | Key, Value, Type |
| list of objects (records) | one row per object | one column per key (all keys of all rows) |
| other list `[ ]` | its items | #, Value, Type |

Up and Down move between rows, Left and Right between columns (the column name and value are spoken).
Enter opens an object or list in a cell; Backspace goes back up to the same row and column.

## What it does

- Open JSON, JSON Lines, JSON with comments and trailing commas; reading errors show line and column and
  open the text at the mistake.
- Edit any cell with its type (text, number, true/false, null, object, list); edit as JSON text; edit the
  whole document as text.
- Rows: add with a form of all columns, insert, duplicate, move, delete. Keys: add, rename, move, delete.
- Columns: add, rename, delete, move, fill, change type, sort, statistics.
- Find, find next, replace, go to a path (`$.users[2].name`), filter rows, tree of the whole document.
- Build new JSON: empty object or list, a table from column names, templates; paste JSON from the clipboard.
- CSV import and export, JSON Lines export, export one part.
- JSON Schema: make one from the data, check a document against a schema file.
- Compare two files, statistics, sort all keys, remove empty values, flatten and unflatten nested columns.
- Undo and redo for every change.

## Run and build

- From source: `run_from_source.bat` (Python 3.10 or later with `pip install -r requirements.txt`).
- Tests: `run_tests.bat`.
- Portable program: `build_exe.bat` makes `dist\JSONBuilder`. Installer: `build_installer.cmd` (NSIS 3).
