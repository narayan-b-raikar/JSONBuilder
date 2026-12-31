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
F6 moves between the table and the cell details. F1 lists all keys. Every menu item has an Alt letter. The
Applications key, Shift+F10 or a right click opens a menu for the cell, the cell details, the tree and the big text window.

## What it does

- Open JSON, JSON Lines, JSON with comments and trailing commas (UTF-8, UTF-16 or Windows-1252); reading
  errors show line and column and open the text at the mistake. Close the file with Ctrl+W or Ctrl+F4.
- Edit any cell with its type (text, number, true/false, null, object, list); edit as JSON text; edit the
  whole document as text.
- Long text: F2 on a long text (or Shift+F2 on any text) opens a big text window with word wrap. Ctrl+S keeps the
  text, Ctrl+Enter keeps it and closes, Escape closes and asks about changes that were not kept. Ctrl+F finds,
  Ctrl+G goes to a line, Ctrl+I says the line, column and word count, Ctrl+O reads a text file into the window,
  Ctrl+Shift+S writes the text to a file.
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
- Releases: publishing a release on GitHub (tag like `V1.6.0`) builds the portable zip and the installer on Windows
  and attaches both to the release. The workflow can also be run by hand for an existing tag.

## Changes

- 1.6.0: A big text window for long text: F2 on a long text opens it, Shift+F2 opens it for any text. Word wrap,
  find, go to line, word count, read from and write to a text file, and a question before changes are lost. Editing
  the whole document as text (Ctrl+Shift+E) uses the same window. F2 in the cell details edits the cell. An empty
  new document says which keys open a file and list the keys. Releases on GitHub get the portable zip and the
  installer automatically.
- 1.1.0: File, Close the file (Ctrl+W or Ctrl+F4) asks to save changes and leaves an empty document. Quick with
  long Kannada text (Nirmala UI font, Windows automatic font choice off). A message box opened while another program
  is in front no longer hides and locks the window; a file given at start opens after the window is shown. More
  shortcuts (Ctrl+Shift+O recent files, Ctrl+Shift+X export CSV, Ctrl+Shift+L fill column, Ctrl+1 to Ctrl+6 change
  type, Ctrl+Shift+I statistics, F6 cell details), Alt letters on every menu item, Ctrl+Shift+Up/Down sort the keys
  of an object. A file that could not be read is no longer overwritten by Save after a cancelled correction.
  Delete and Insert in the cell details no longer delete or add table rows. UTF-16 files without BOM open. The
  details of a very big value are made only in part, so the arrow keys stay quick. The build no longer stops
  without a locale folder. Errors that nothing caught and a window that stops answering are written to
  data\errors.log.
