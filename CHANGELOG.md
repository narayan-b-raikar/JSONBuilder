# Changelog

## 1.6.0 - unreleased
* The Applications key, Shift+F10 and a right click open a fuller menu in the table: open, edit, copy, paste,
  add, delete and go up come first, then the Edit, View, Row, Column and Value menus as before. A right click
  is about the cell under the pointer, and the menu opens at the selected row.
* The tree of the document had no such menu; now it has one (go there, open the branch, copy the path or the
  value). The cell details, the big text window and the lists to choose from have menus of their commands too.
* A big text window for long text. F2 on a long text opens it; Shift+F2 opens it for any text.
  Word wrap, Ctrl+F find, Ctrl+G go to line, Ctrl+I line, column and word count, Ctrl+O read a text file,
  Ctrl+Shift+S write a text file, Ctrl+S keep, Ctrl+Enter keep and close, Escape asks before changes are lost.
* Editing the whole document as text (Ctrl+Shift+E) uses the same window.
* F2 in the cell details edits the cell. An empty new document says how to open a file and list the keys.
* Each GitHub release gets the portable zip and the installer automatically.

## 1.5.0 - 2026-12-12
* Close file.
* Kannada text.
* The main window is never left disabled, hidden or off the screen (a dialog hidden behind
  another program no longer freezes it).
* Fixes from a full review.

## 1.0.0 - 2026-12-08
* First version: any JSON shown as a table of rows and columns. Left and Right speak "column: value";
  Enter opens a nested value, Backspace goes up.
* Build your own JSON: add, edit and remove rows, columns and values, with undo.
* JSON, JSON Lines and JSON with comments; CSV import and export.
* Find and replace, compare, schema make and check, flatten, statistics.
