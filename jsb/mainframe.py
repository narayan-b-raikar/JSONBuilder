# JSON Builder, an accessible JSON viewer and editor.
# License: GNU General Public License v3 (GPL-3.0)

"""The main window: one table (the current part of the document), a details box and the menus.

Keys in the table: Up and Down move between rows, Left and Right between columns (the column name and value
are spoken), Enter opens an object or list in the cell (or edits a plain value), Backspace goes back up,
F2 edits the cell, Insert adds, Delete deletes. Everything is also in the menus and on the Applications key,
which opens a menu for the cell, for the cell details, in the tree and in the big text window.
"""

import copy
import os

import ui
import wx

from . import APP_NAME, VERSION, appstate, ctxmenu, model, texteditor, winfix
from .forms import FormDialog, askText, askYesNoCancel, confirm, pickOne, showError, showInfo
from .model import JsonError, NO_VALUE, VALUE_COLUMN

TYPE_CHOICES = ("auto", "string", "number", "boolean", "null", "object", "array")


def typeChoiceNames():
    return [_("Automatic (guess from the text)"), _("Text"), _("Number"), _("True or false"), _("Null (empty)"),
            _("Object (JSON with { })"), _("List (JSON with [ ])")]


def copyText(text):
    if wx.TheClipboard.Open():
        try:
            wx.TheClipboard.SetData(wx.TextDataObject(text))
        finally:
            wx.TheClipboard.Close()
        ui.message(_("Copied."))
    else:
        ui.message(_("The clipboard is busy. Try again."))


def decodeBytes(raw):
    """The text of a file: UTF-8 (with or without BOM), UTF-16 (with BOM, or plainly so), else Windows-1252."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    # UTF-16 without a BOM: JSON text is mostly ASCII, so every second byte is zero
    if len(raw) >= 4 and len(raw) % 2 == 0 and raw.count(0) > len(raw) // 4:
        if raw[1::2].count(0) > len(raw) // 4:
            try:
                return raw.decode("utf-16-le")
            except UnicodeDecodeError:
                pass
        if raw[0::2].count(0) > len(raw) // 4:
            try:
                return raw.decode("utf-16-be")
            except UnicodeDecodeError:
                pass
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    return raw.decode("cp1252", "replace")


def readTextFile(path):
    with open(path, "rb") as stream:
        return decodeBytes(stream.read())


def autoMnemonics(labels):
    """Give every menu label without an & one on its first free letter, so each item has an Alt key."""
    used = set()
    for label in labels:
        index = label.find("&")
        if index >= 0 and index + 1 < len(label):
            used.add(label[index + 1].lower())
    result = []
    for label in labels:
        if "&" not in label:
            text = label.split("\t")[0]
            for index, char in enumerate(text):
                if char.isascii() and char.isalnum() and char.lower() not in used:
                    used.add(char.lower())
                    label = label[:index] + "&" + label[index:]
                    break
        result.append(label)
    return result


def clipboardText():
    text = ""
    if wx.TheClipboard.Open():
        try:
            data = wx.TextDataObject()
            if wx.TheClipboard.GetData(data):
                text = data.GetText()
        finally:
            wx.TheClipboard.Close()
    return text


class Cmd:
    """A menu item: handler(), accelerator key, enabled() check."""

    def __init__(self, label, handler, key="", enabled=None):
        self.label, self.handler, self.key, self.enabled = label, handler, key, enabled


SEP = None


class TableList(wx.ListCtrl):
    """A virtual report list: the frame gives the text of each cell."""

    def __init__(self, parent, frame):
        super().__init__(parent, style=wx.LC_REPORT | wx.LC_VIRTUAL | wx.LC_SINGLE_SEL | wx.LC_HRULES | wx.LC_VRULES
                         | wx.WANTS_CHARS)
        self.frame = frame

    def OnGetItemText(self, item, column):
        return self.frame.cellText(item, column)


class MainFrame(wx.Frame):
    def __init__(self, path=None):
        super().__init__(None, title=APP_NAME, size=(1100, 760))
        self.doc = model.Document({})
        self.at = []                 # the path of the part shown in the table
        self.col = 0                 # the column of the cell cursor
        self.table = None
        self.shown = []              # the table rows shown (all, or those that pass the filter)
        self.filter = None           # (description, predicate(rowIndex)) or None
        self.findState = {"text": "", "keys": True, "values": True, "case": False, "whole": False, "hits": [],
                          "index": -1}
        self._handlers = {}

        panel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.label = wx.StaticText(panel, label="")
        sizer.Add(self.label, 0, wx.LEFT | wx.TOP | wx.RIGHT, 8)
        self.list = winfix.fastText(TableList(panel, self))
        sizer.Add(self.list, 3, wx.EXPAND | wx.ALL, 8)
        sizer.Add(wx.StaticText(panel, label=_("Cell details")), 0, wx.LEFT, 8)
        self.details = winfix.fastText(
            wx.TextCtrl(panel, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2 | wx.HSCROLL))
        sizer.Add(self.details, 2, wx.EXPAND | wx.ALL, 8)
        panel.SetSizer(sizer)
        self.CreateStatusBar()
        self._buildMenus()

        self.list.Bind(wx.EVT_KEY_DOWN, self._onListKey)
        self.list.Bind(wx.EVT_LIST_ITEM_SELECTED, lambda e: self._showDetails())
        self.list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda e: self.activate())
        self.list.Bind(wx.EVT_CONTEXT_MENU, self._onContextMenu)
        ctxmenu.bind(self.details, self.detailsMenu, run=self.runAction)
        self.list.Bind(wx.EVT_LIST_COL_CLICK, self._onColumnClick)
        self.Bind(wx.EVT_MENU_OPEN, self._onMenuOpen)
        self.Bind(wx.EVT_CLOSE, self._onClose)
        self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)
        self.Bind(wx.EVT_ACTIVATE, self._onActivate)
        # every 2 seconds: a main window left disabled with no dialog open is enabled again
        self._disabledSeen = 0
        self._watch = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self.watchWindow(), self._watch)
        self._watch.Start(2000)
        if path:
            self.openFile(path)
        else:
            self.refresh()

    # ===== menus =====

    def _menuSpec(self):
        records = lambda: self.kind() == "records"  # noqa: E731
        obj = lambda: self.kind() == "object"  # noqa: E731
        listLike = lambda: self.kind() in ("records", "array")  # noqa: E731
        hasRow = lambda: self.currentRow() is not None  # noqa: E731
        rowInList = lambda: hasRow() and listLike()  # noqa: E731
        hasValue = lambda: self.cellPath() is not None  # noqa: E731
        return [
            (_("&File"), [
                (_("&New"), [
                    Cmd(_("Empty object { }"), lambda: self.newDocument({}), "Ctrl+N"),
                    Cmd(_("Empty list [ ]"), lambda: self.newDocument([])),
                    Cmd(_("Table from column names..."), self.newTable, "Ctrl+Shift+N"),
                    Cmd(_("From a template..."), self.newFromTemplate),
                ]),
                Cmd(_("Open..."), self.askOpen, "Ctrl+O"),
                Cmd(_("Open JSON from the clipboard"), self.openClipboard, "Ctrl+Shift+V"),
                Cmd(_("Recent files..."), self.openRecent, "Ctrl+Shift+O"),
                Cmd(_("Close the file"), self.closeFile, "Ctrl+W"),
                SEP,
                Cmd(_("Save"), self.save, "Ctrl+S"),
                Cmd(_("Save as..."), self.saveAs, "Ctrl+Shift+S"),
                SEP,
                Cmd(_("Import a CSV or tab-separated file..."), self.importCsv, "Ctrl+I"),
                Cmd(_("Export this table as CSV..."), self.exportCsv, "Ctrl+Shift+X"),
                Cmd(_("Export as JSON Lines (one record per line)..."), self.exportJsonl),
                Cmd(_("Export this part as a JSON file..."), self.exportPart),
                SEP,
                Cmd(_("E&xit"), self.Close, "Alt+F4"),
            ]),
            (_("&Edit"), [
                Cmd(_("Undo"), self.undo, "Ctrl+Z", lambda: bool(self.doc.undoStack)),
                Cmd(_("Redo"), self.redo, "Ctrl+Y", lambda: bool(self.doc.redoStack)),
                SEP,
                Cmd(_("Edit the cell..."), self.editCell, "F2", hasRow),
                Cmd(_("Edit the text in a big window..."), self.editLongText, "Shift+F2", self.canEditText),
                Cmd(_("Edit the value as JSON text..."), self.editAsJson, "Ctrl+E", hasValue),
                Cmd(_("Edit the whole document as text..."), self.editDocumentText, "Ctrl+Shift+E"),
                SEP,
                Cmd(_("Copy the cell value"), self.copyCell, "Ctrl+C", hasRow),
                Cmd(_("Copy the row as JSON"), self.copyRow, "Ctrl+Shift+C", hasRow),
                Cmd(_("Copy the path of the cell"), self.copyPath, "Ctrl+Shift+P", hasRow),
                Cmd(_("Paste JSON into the cell"), self.pasteCell, "Ctrl+V", hasValue),
                Cmd(_("Paste JSON as a new row"), self.pasteRow, "Ctrl+Shift+Ins", listLike),
                SEP,
                Cmd(_("Find..."), self.askFind, "Ctrl+F"),
                Cmd(_("Find next"), lambda: self.findStep(1), "F3"),
                Cmd(_("Find previous"), lambda: self.findStep(-1), "Shift+F3"),
                Cmd(_("Replace text..."), self.askReplace, "Ctrl+H"),
                Cmd(_("Go to path..."), self.askGoTo, "Ctrl+G"),
            ]),
            (_("&View"), [
                Cmd(_("Open the value in the cell (Enter)"), self.activate, "", hasRow),
                Cmd(_("Go up (Backspace)"), self.goUp, "", lambda: bool(self.at)),
                Cmd(_("Go to the top"), lambda: self.goTo([]), "Alt+Home", lambda: bool(self.at)),
                Cmd(_("Tree of the whole document..."), self.showTree, "Ctrl+T"),
                Cmd(_("Show this part as text"), self.showText, "F4"),
                SEP,
                Cmd(_("Filter the rows..."), self.askFilter, "Ctrl+Shift+F", lambda: self.kind() != "scalar"),
                Cmd(_("Show all rows (Escape)"), self.clearFilter, "", lambda: bool(self.filter)),
                Cmd(_("Go to column..."), self.askColumn, "Ctrl+J"),
                Cmd(_("Say the cell"), self.sayCell, "Ctrl+K", hasRow),
                Cmd(_("Say where I am"), self.sayWhere, "Ctrl+Shift+W"),
                Cmd(_("Move between the table and the cell details"), self.switchPane, "F6"),
            ]),
            (_("&Row"), [
                Cmd(_("Add..."), self.addRow, "Ins", lambda: self.kind() != "scalar"),
                Cmd(_("Insert before the selected row..."), self.insertRow, "Ctrl+Ins", rowInList),
                Cmd(_("Duplicate the row"), self.duplicateRow, "Ctrl+D", rowInList),
                Cmd(_("Rename the key..."), self.renameKey, "Ctrl+R", lambda: hasRow() and obj()),
                SEP,
                Cmd(_("Move up"), lambda: self.moveRow(-1), "Alt+Up", lambda: hasRow() and self.kind() != "scalar"),
                Cmd(_("Move down"), lambda: self.moveRow(1), "Alt+Down", lambda: hasRow() and self.kind() != "scalar"),
                Cmd(_("Move to position..."), self.moveRowTo, "Ctrl+M", rowInList),
                SEP,
                Cmd(_("Delete the row"), self.deleteRow, "Del", lambda: hasRow() and self.kind() != "scalar"),
                Cmd(_("Delete the rows shown by the filter..."), self.deleteFiltered, "",
                    lambda: bool(self.filter) and listLike()),
            ]),
            (_("&Column"), [
                Cmd(_("Add a column..."), self.addColumn, "Ctrl+Alt+Ins", records),
                Cmd(_("Rename the column..."), self.renameColumn, "Ctrl+F2", lambda: records() and self._column()),
                Cmd(_("Delete the column..."), self.deleteColumn, "Ctrl+Shift+Del",
                    lambda: records() and self._column()),
                SEP,
                Cmd(_("Move the column left"), lambda: self.moveColumn(-1), "Alt+Left",
                    lambda: records() and self._column()),
                Cmd(_("Move the column right"), lambda: self.moveColumn(1), "Alt+Right",
                    lambda: records() and self._column()),
                SEP,
                Cmd(_("Fill the column with a value..."), self.fillColumn, "Ctrl+Shift+L",
                    lambda: records() and self._column()),
                Cmd(_("Change the type of the whole column..."), self.convertColumn, "",
                    lambda: records() and self._column()),
                Cmd(_("Sort rows A to Z by this column (keys of an object)"), lambda: self.sortRows(False),
                    "Ctrl+Shift+Up", lambda: self.kind() in ("records", "array", "object")),
                Cmd(_("Sort rows Z to A by this column (keys of an object)"), lambda: self.sortRows(True),
                    "Ctrl+Shift+Down", lambda: self.kind() in ("records", "array", "object")),
                SEP,
                Cmd(_("Column statistics"), self.columnStats, "Ctrl+Shift+T", records),
            ]),
            (_("Val&ue"), [
                (_("Change the type to"), [
                    Cmd(name, lambda k=kind: self.changeType(k), f"Ctrl+{number}", hasValue)
                    for number, (kind, name) in enumerate(zip(TYPE_CHOICES[1:], typeChoiceNames()[1:]), 1)
                ]),
                Cmd(_("Wrap in a list"), lambda: self.wrap("array"), "", hasValue),
                Cmd(_("Wrap in an object"), lambda: self.wrap("object"), "", hasValue),
                Cmd(_("Read JSON written inside a text"), self.expandText, "",
                    lambda: isinstance(self.cellValue(), str)),
                Cmd(_("Make the value empty (null)"), lambda: self.changeType("null"), "", hasValue),
            ]),
            (_("&Tools"), [
                Cmd(_("Check against a JSON Schema file..."), self.checkSchema, "F7"),
                Cmd(_("Make a JSON Schema from this document..."), self.makeSchema),
                Cmd(_("Compare with another file..."), self.compareFile),
                Cmd(_("Statistics"), self.documentStats, "Ctrl+Shift+I"),
                SEP,
                Cmd(_("Sort all keys A to Z (whole document)"), self.sortAllKeys),
                Cmd(_("Remove empty values (whole document)..."), self.removeEmpty),
                Cmd(_("Flatten nested objects in this table"), self.flattenTable, "", records),
                Cmd(_("Unflatten dotted column names"), self.unflattenTable, "", records),
                SEP,
                Cmd(_("Settings..."), self.settingsDialog),
                Cmd(_("Open the data folder"), lambda: os.startfile(str(appstate.dataDir))),
            ]),
            (_("&Help"), [
                Cmd(_("Keys"), self.showKeys, "F1"),
                Cmd(_("About JSON Builder"), lambda: showInfo(self, _(
                    "{name} {version}\nSee, edit and build JSON files as tables.\n"
                    "Licence: GNU General Public License version 3.").format(name=APP_NAME, version=VERSION))),
            ]),
        ]

    def _fill(self, menu, entries):
        labels = autoMnemonics([e[0] if isinstance(e, tuple) else e.label for e in entries if e is not SEP])
        names = iter(labels)
        for entry in entries:
            if entry is SEP:
                menu.AppendSeparator()
            elif isinstance(entry, tuple):
                sub = wx.Menu()
                self._fill(sub, entry[1])
                menu.AppendSubMenu(sub, next(names))
            else:
                label = next(names) + (f"\t{entry.key}" if entry.key else "")
                item = menu.Append(wx.ID_ANY, label)
                self._handlers[item.GetId()] = entry
                self.Bind(wx.EVT_MENU, lambda e, c=entry: self.run(c), item)
        return menu

    def _buildMenus(self):
        bar = wx.MenuBar()
        self._spec = self._menuSpec()
        for title, entries in self._spec:
            bar.Append(self._fill(wx.Menu(), entries), title)
        self.SetMenuBar(bar)

    def _walk(self, menu):
        for item in menu.GetMenuItems():
            yield item
            if item.GetSubMenu():
                yield from self._walk(item.GetSubMenu())

    def _onMenuOpen(self, event):
        menu = event.GetMenu()
        if not menu:
            return
        for item in self._walk(menu):
            cmd = self._handlers.get(item.GetId())
            if cmd is not None and cmd.enabled is not None:
                try:
                    item.Enable(bool(cmd.enabled()))
                except Exception:
                    item.Enable(True)

    def runAction(self, handler):
        """Run handler() with the same error handling as a menu command."""
        self.run(Cmd("", handler))

    def run(self, cmd):
        try:
            allowed = cmd.enabled is None or cmd.enabled()
        except Exception:
            allowed = True
        if not allowed:
            ui.message(_("Not available here."))
            return
        try:
            cmd.handler()
        except JsonError as error:
            showError(self, str(error))
        except OSError as error:
            showError(self, _("File problem: {err}").format(err=error))
        except Exception as error:  # never fail silently
            self._log(error)
            showError(self, _("Unexpected error: {err}").format(err=error))

    def _log(self, error):
        import traceback
        appstate.logError(f"{error}\n{traceback.format_exc()}")

    # ----- the menus of the Applications key -----

    def _onContextMenu(self, event):
        if event.GetPosition() != wx.DefaultPosition:  # a right click: the menu is about the cell clicked
            column = self.list.HitTestSubItem(self.list.ScreenToClient(event.GetPosition()))[2]
            if self.table and 0 <= column < len(self.table.headers()):
                self.col = column
                self._showDetails()
        ctxmenu.show(self.list, event, self.cellMenu, onSelect=self._showDetails, run=self.runAction)

    def _command(self, handler):
        """The menu command that runs handler, as an entry of a menu of the Applications key."""
        def find(entries):
            for entry in entries:
                if isinstance(entry, tuple):
                    found = find(entry[1])
                    if found:
                        return found
                elif entry is not SEP and entry.handler == handler:
                    return entry
            return None
        return self._entry(find(self._spec))

    def _entry(self, cmd):
        try:
            enabled = cmd.enabled is None or bool(cmd.enabled())
        except Exception:
            enabled = True
        return (cmd.label + (f"\t{cmd.key}" if cmd.key else ""), lambda: self.run(cmd), enabled)

    def _entries(self, entries):
        return [None if entry is SEP else (entry[0], self._entries(entry[1])) if isinstance(entry, tuple)
                else self._entry(entry) for entry in entries]

    def cellMenu(self):
        """The menu of the table: first what is done most with a cell, then the menus that work on it."""
        do = self._command
        menu = [do(self.activate), do(self.editCell)] + ([do(self.editLongText)] if self.canEditText() else [])
        menu += [None, do(self.copyCell), do(self.pasteCell), None, do(self.addRow), do(self.deleteRow), None,
                 do(self.goUp), None]
        wanted = (_("&Edit"), _("&View"), _("&Row"), _("&Column"), _("Val&ue"))
        return menu + [(title, self._entries(entries)) for title, entries in self._spec if title in wanted]

    def detailsMenu(self):
        """The menu of the cell details: their text, and the cell they are about."""
        do = self._command
        selected, whole = self.details.GetStringSelection(), self.details.GetValue()
        return [(_("Copy the selected text") + "\tCtrl+C", lambda: copyText(selected), bool(selected)),
                (_("Copy all the details"), lambda: copyText(whole), bool(whole)),
                (_("Select all") + "\tCtrl+A", self.details.SelectAll, bool(whole)), None,
                do(self.editCell), do(self.editLongText), do(self.editAsJson), None,
                do(self.copyPath), do(self.showText), None,
                (_("Back to the table") + "\tF6", self.list.SetFocus)]

    # ===== the table =====

    def kind(self):
        return self.table.kind if self.table else "scalar"

    def node(self):
        return self.doc.node(self.at)

    def refresh(self, row=None, col=None, keepFilter=True):
        """Rebuild the table of the current part; select row (a table row index) and col."""
        try:
            node = self.node()
        except (KeyError, IndexError, TypeError):
            self.at = []
            node = self.node()
        old = self.currentRow() if row is None else row
        self.table = model.tableOf(node)
        if self.filter and keepFilter:
            self.shown = [r for r in range(len(self.table.rows)) if self.filter[1](r)]
        else:
            self.filter = None
            self.shown = list(range(len(self.table.rows)))
        headers = self.table.headers()
        self.list.Freeze()
        try:
            self.list.DeleteAllColumns()
            for index, header in enumerate(headers):
                width = 70 if self.table.kind in ("object", "array") and index == 0 and header == _("#") else (
                    110 if self.table.kind in ("object", "array") and index == 2 else 220)
                self.list.InsertColumn(index, header, width=width)
            self.list.SetItemCount(len(self.shown))
        finally:
            self.list.Thaw()
        if col is not None:
            self.col = col
        self.col = max(0, min(self.col, len(headers) - 1))
        if self.shown:
            target = old if old is not None and old in self.shown else (self.shown[0] if old is None else None)
            if target is None:
                target = self.shown[min(len(self.shown) - 1, max(0, self._shownIndexNear(old)))]
            self.selectRow(target)
        self.list.Refresh()
        self._updateLabels()
        self._showDetails()

    def _shownIndexNear(self, row):
        for index, r in enumerate(self.shown):
            if r >= (row or 0):
                return index
        return len(self.shown) - 1

    def cellText(self, item, column):
        if not self.table or item >= len(self.shown):
            return ""
        try:
            return self.table.text(self.shown[item], column)
        except (KeyError, IndexError, TypeError):
            return ""

    def currentRow(self):
        """The table row index of the selection (not the list line), or None."""
        index = self.list.GetFirstSelected()
        if index < 0 or index >= len(self.shown):
            return None
        return self.shown[index]

    def selectRow(self, row):
        if row in self.shown:
            line = self.shown.index(row)
            current = self.list.GetFirstSelected()
            if current >= 0 and current != line:
                self.list.Select(current, False)
            self.list.Select(line)
            self.list.Focus(line)
            self.list.EnsureVisible(line)

    def _column(self):
        """The record key of the cell cursor's column (records only), or None."""
        if self.kind() != "records" or not self.table.columns:
            return None
        column = self.table.columns[self.col]
        return None if column == VALUE_COLUMN else column

    def cellPath(self):
        """The full path of the value in the cell, or None (Key, #, Type cells, missing record keys)."""
        row = self.currentRow()
        if row is None:
            return None
        relative = self.table.valuePath(row, self.col)
        if relative is None:
            if self.kind() in ("object", "array"):
                return self.at + [self.table.rows[row]]
            return None
        full = self.at + relative
        try:
            self.doc.node(full)
        except (KeyError, IndexError, TypeError):
            return None
        return full

    def rowPath(self):
        row = self.currentRow()
        if row is None:
            return None
        return self.at if self.kind() == "scalar" else self.at + [self.table.rows[row]]

    def cellValue(self):
        path = self.cellPath()
        return NO_VALUE if path is None else self.doc.node(path)

    def _updateLabels(self):
        where = model.pathString(self.at)
        text = f"{where}: {model.describeNode(self.node())}"
        if self.filter:
            text += " " + _("(filter {what}: {n} shown)").format(what=self.filter[0], n=len(self.shown))
        self.label.SetLabel(text)
        self.SetStatusText(text)
        name = os.path.basename(self.doc.path) if self.doc.path else _("New document")
        self.SetTitle(f"{'*' if self.doc.dirty else ''}{name} - {APP_NAME}")

    def _showDetails(self):
        row = self.currentRow()
        if row is None:
            if self.kind() == "scalar":
                self.details.SetValue("")
            elif not self.doc.path and not self.at:
                self.details.SetValue(_("Empty. Insert adds a row, Ctrl+O opens a file, F1 lists the keys."))
            else:
                self.details.SetValue(_("Empty. Insert adds a row."))
            return
        headers = self.table.headers()
        lines = []
        for col, header in enumerate(headers):
            lines.append(f"{header}: {self.table.text(row, col)}")
        path = self.cellPath()
        value = self.cellValue()
        lines.append("")
        lines.append(_("Cell: {header}").format(header=headers[self.col]))
        if path is not None:
            lines.append(_("Path: {path}").format(path=model.pathString(path)))
            lines.append(_("Type: {kind}").format(kind=model.typeName(model.kindOf(value))))
            # at most 20000 characters are made, so a very big object or list never slows down the arrow keys
            text = model.jsonPreview(value, 20000) if model.isContainer(value) else (
                value if isinstance(value, str) else model.toJsonText(value))
            if len(text) > 20000:
                text = text[:20000] + "\n..."
            lines += [_("Value:"), text]
        elif self.kind() == "records":
            lines.append(_("This record has no {column}. F2 adds it.").format(column=headers[self.col]))
        self.details.SetValue("\n".join(lines))

    def _cellSpeech(self):
        row = self.currentRow()
        if row is None:
            return _("No rows.")
        header = self.table.headers()[self.col]
        text = self.table.text(row, self.col)
        return f"{header}: {text if text != '' else _('blank')}"

    def sayCell(self):
        ui.message(self._cellSpeech())

    def sayWhere(self):
        ui.message(self.label.GetLabel())

    # ===== keys =====

    def _onListKey(self, event):
        key = event.GetKeyCode()
        mods = event.HasAnyModifiers()
        if key in (wx.WXK_LEFT, wx.WXK_RIGHT) and not mods:
            columns = len(self.table.headers()) if self.table else 1
            step = -1 if key == wx.WXK_LEFT else 1
            if 0 <= self.col + step < columns:
                self.col += step
                self._showDetails()
                self.sayCell()
            else:
                ui.message(_("First column.") if step < 0 else _("Last column."))
            return
        if key in (wx.WXK_HOME, wx.WXK_END) and event.ShiftDown() and not event.ControlDown():
            columns = len(self.table.headers()) if self.table else 1
            self.col = 0 if key == wx.WXK_HOME else columns - 1
            self._showDetails()
            self.sayCell()
            return
        if key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not mods:
            self.activate()
            return
        if key == wx.WXK_BACK and not mods:
            self.goUp()
            return
        if key == wx.WXK_TAB and not event.ControlDown() and not event.AltDown():
            # the list takes all keys (for Enter and the arrows), so Tab is passed on to the next control here
            self.list.Navigate(wx.NavigationKeyEvent.IsBackward if event.ShiftDown()
                               else wx.NavigationKeyEvent.IsForward)
            return
        event.Skip()

    def _onCharHook(self, event):
        key = event.GetKeyCode()
        if key == wx.WXK_ESCAPE and not event.HasAnyModifiers() and self.filter:
            self.clearFilter()
            return
        if key == wx.WXK_F4 and event.GetModifiers() == wx.MOD_CONTROL:
            self.runAction(self.closeFile)  # Ctrl+F4 closes the file too, as in other Windows programs
            return
        if wx.Window.FindFocus() is self.details and event.GetModifiers() == wx.MOD_CONTROL and key in (
                wx.WXK_INSERT, wx.WXK_NUMPAD_INSERT):
            self.runAction(self.copyCell)  # Ctrl+Insert copies here, as in every text box
            return
        if wx.Window.FindFocus() is self.details and not event.HasAnyModifiers() and key in (
                wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE, wx.WXK_INSERT, wx.WXK_NUMPAD_INSERT):
            # these keys work on the table; in the read-only details box they must not delete or add rows
            ui.message(_("The cell details are read-only. F2 edits the cell, F6 goes back to the table."))
            return
        event.Skip()

    def _onActivate(self, event):
        event.Skip()
        if not event.GetActive():
            return
        # a dialog that opened while another program was in front: show it again instead of a locked window
        wx.CallAfter(self._afterActivate)

    def _afterActivate(self):
        if not self or not self.IsShown():
            return
        winfix.keepOnScreen(self)
        if winfix.bringDialogForward(self):
            return
        if not winfix.isEnabled(self):
            self.watchWindow()  # counts as one check; a second check enables the window again
        from . import forms
        forms.showPendingSoon()
        focus = wx.Window.FindFocus()
        if focus is None or focus is self or wx.GetTopLevelParent(focus) is not self:
            if self.IsEnabled():
                self.list.SetFocus()

    def watchWindow(self, now=False):
        """The main window must never stay disabled when no dialog is open (it could not be used at all)."""
        if not self:
            return
        if winfix.isEnabled(self) or winfix.modalOpen(self):
            self._disabledSeen = 0
            return
        self._disabledSeen += 1
        if now or self._disabledSeen >= 2:
            self._disabledSeen = 0
            winfix.enable(self)
            appstate.logError("The main window was disabled with no dialog open; it was enabled again.")
            if winfix.appActive():
                self.list.SetFocus()

    def switchPane(self):
        if wx.Window.FindFocus() is self.details:
            self.list.SetFocus()
            ui.message(_("Table"))
        else:
            self.details.SetFocus()
            self.details.SetInsertionPoint(0)
            ui.message(_("Cell details"))

    def _onColumnClick(self, event):
        self.col = event.GetColumn()
        self._showDetails()
        self.sayCell()

    # ===== moving around =====

    def activate(self):
        row = self.currentRow()
        if row is None:
            ui.message(_("No rows. Insert adds one."))
            return
        path = self.cellPath()
        value = self.cellValue()
        if path is None and self.kind() in ("object", "array"):
            path = self.rowPath()
            value = self.doc.node(path)
        if path is not None and model.isContainer(value):
            self.goTo(path)
        else:
            self.editCell()

    def goTo(self, path, row=None, col=None):
        self.at = list(path)
        self.filter = None
        node = self.node()
        table = model.tableOf(node)
        if col is None:
            col = 1 if table.kind in ("object", "array") else 0
        self.refresh(row=row if row is not None else (0 if table.rows else None), col=col, keepFilter=False)
        self.list.SetFocus()
        name = model.pathString(self.at)
        ui.message(f"{name}, {model.describeNode(node)}")

    def goUp(self):
        if not self.at:
            ui.message(_("Already at the top."))
            return
        came = self.at
        parent = self.at[:-1]
        parentTable = model.tableOf(self.doc.node(parent))
        if (len(came) >= 2 and isinstance(came[-2], int)
                and model.tableOf(self.doc.node(came[:-2])).kind == "records"):
            # from a record's cell back to the table: the row of the record, the column of the key
            grand = came[:-2]
            table = model.tableOf(self.doc.node(grand))
            col = table.columns.index(came[-1]) if came[-1] in table.columns else 0
            self.goTo(grand, row=came[-2], col=col)
            return
        if parentTable.kind == "records":
            self.goTo(parent, row=came[-1], col=0)
            return
        row = parentTable.rows.index(came[-1]) if came[-1] in parentTable.rows else 0
        self.goTo(parent, row=row, col=1)

    def gotoFull(self, path):
        """Show the place of path: its container, its row and its column."""
        if not path:
            self.goTo([])
            return
        if len(path) >= 2 and isinstance(path[-2], int):
            grand = path[:-2]
            table = model.tableOf(self.doc.node(grand))
            if table.kind == "records" and path[-1] in table.columns:
                self.goTo(grand, row=path[-2], col=table.columns.index(path[-1]))
                self.sayCell()
                return
        parent = path[:-1]
        table = model.tableOf(self.doc.node(parent))
        if table.kind == "records":
            self.goTo(parent, row=path[-1], col=0)
        else:
            self.goTo(parent, row=table.rows.index(path[-1]) if path[-1] in table.rows else 0, col=1)
        self.sayCell()

    def askGoTo(self):
        text = askText(self, _("Path, for example $.users[2].name or users/2/name"), _("Go to path"),
                       default=model.pathString(self.at))
        if text is None:
            return
        path = model.parsePath(text, self.doc.root)
        if path and model.isContainer(self.doc.node(path)):
            self.goTo(path)
        else:
            self.gotoFull(path)

    def askColumn(self):
        headers = self.table.headers() if self.table else []
        index = pickOne(self, _("Go to which column?"), headers, self.col)
        if index is not None:
            self.col = index
            self._showDetails()
            self.list.SetFocus()
            self.sayCell()

    # ===== files =====

    def _confirmDiscard(self):
        if not self.doc.dirty:
            return True
        name = os.path.basename(self.doc.path) if self.doc.path else _("New document")
        answer = askYesNoCancel(self, _("{name} has changes. Save them first?").format(name=name))
        if answer == "cancel":
            return False
        if answer == "yes":
            return bool(self.save())
        return True

    def closeFile(self):
        """Close the open file (asking to save changes) and leave an empty new document."""
        if not self.doc.path and not self.doc.dirty and not self.doc.root:
            ui.message(_("No file is open."))
            return
        name = os.path.basename(self.doc.path) if self.doc.path else _("New document")
        if not self._confirmDiscard():
            return
        self.findState["text"] = ""
        self.setDocument(model.Document({}), announce=False)
        ui.message(_("{name} closed. A new empty document is open; Ctrl+O opens a file.").format(name=name))

    def setDocument(self, doc, announce=True):
        self.doc = doc
        self.at, self.col, self.filter = [], 0, None
        self.findState["hits"] = []
        table = model.tableOf(doc.root)
        self.refresh(row=0 if table.rows else None, col=1 if table.kind in ("object", "array") else 0,
                     keepFilter=False)
        self.list.SetFocus()
        if announce:
            ui.message(self.label.GetLabel())

    def newDocument(self, root):
        if self._confirmDiscard():
            self.setDocument(model.Document(root))

    def newTable(self):
        if not self._confirmDiscard():
            return
        with FormDialog(self, _("New table"), [
            ("columns", "multiline", _("&Column names, one per line. Optional type after a colon, for example "
                                       "age: number (text, number, true/false, null, object, list)"), "name\nvalue"),
            ("rows", "text", _("Number of empty &rows to start with"), "1"),
        ], validate=lambda v: None if v["columns"].strip() and v["rows"].strip().isdigit() else
                _("Give at least one column name and a number of rows.")) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            values = dlg.values()
        words = {"text": "string", "string": "string", "number": "number", "true/false": "boolean",
                 "boolean": "boolean", "bool": "boolean", "null": "null", "object": "object", "list": "array",
                 "array": "array"}
        record = {}
        for line in values["columns"].splitlines():
            if not line.strip():
                continue
            name, _sep, kind = line.partition(":")
            record[name.strip()] = model.defaultFor(words.get(kind.strip().lower(), "string"))
        rows = [copy.deepcopy(record) for _i in range(int(values["rows"].strip()))]
        self.setDocument(model.Document(rows))
        self.doc.dirty = True
        self._updateLabels()

    def newFromTemplate(self):
        names = {"object": _("Empty object"), "array": _("Empty list"), "table": _("Table with two columns"),
                 "settings": _("Program settings (name, version, options)"),
                 "person": _("Contact list (name, e-mail, phone, city)"),
                 "translation": _("Translations (language, then words)")}
        keys = list(names)
        index = pickOne(self, _("Which template?"), [names[k] for k in keys])
        if index is not None and self._confirmDiscard():
            self.setDocument(model.Document(model.TEMPLATES[keys[index]]()))

    def askOpen(self):
        if not self._confirmDiscard():
            return
        with wx.FileDialog(self, _("Open a JSON file"), wildcard=_(
                "JSON files|*.json;*.jsonl;*.ndjson;*.jsonc;*.json5;*.geojson;*.har;*.ipynb;*.webmanifest|"
                "All files|*.*"), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        self.openFile(path)

    def openFile(self, path):
        try:
            text = readTextFile(path)
        except OSError as error:
            showError(self, _("Could not open {name}: {err}").format(name=path, err=error.strerror or error))
            return False
        try:
            value, fmt = model.parse(text)
        except JsonError as error:
            name = os.path.basename(path)
            if error.line and confirm(self, _("{name} could not be read. {err}\n\nOpen it as text to correct "
                                              "it?").format(name=name, err=error)):
                corrected = self._textEditor(text, error, apply=False)
                if corrected is not None:
                    # the file gets its name only when the text was corrected, so Save never writes an empty
                    # document over it
                    self.setDocument(model.Document(corrected[0], path, corrected[1]), announce=False)
                    self.doc.dirty = True
                    self._updateLabels()
                    appstate.settings.addRecent(path)
                    ui.message(_("Corrected. Ctrl+S saves it to {name}.").format(name=name))
                    return True
            elif not error.line:
                showError(self, _("{name} could not be read. {err}").format(name=name, err=error))
            return False
        self.setDocument(model.Document(value, path, fmt), announce=False)
        appstate.settings.addRecent(path)
        notes = {"jsonl": _("JSON Lines: one record per line; saved the same way."),
                 "jsonc": _("Comments and trailing commas were removed; saving writes plain JSON.")}
        ui.message(f"{os.path.basename(path)}. {self.label.GetLabel()}. {notes.get(fmt, '')}")
        return True

    def openClipboard(self):
        text = clipboardText()
        if not text.strip():
            ui.message(_("The clipboard has no text."))
            return
        value, fmt = model.parse(text)
        if self._confirmDiscard():
            self.setDocument(model.Document(value, None, fmt))
            self.doc.dirty = True
            self._updateLabels()

    def openRecent(self):
        recent = [p for p in appstate.settings.option("recent") if os.path.exists(p)]
        if not recent:
            ui.message(_("No recent files."))
            return
        index = pickOne(self, _("Open which file?"), recent)
        if index is not None and self._confirmDiscard():
            self.openFile(recent[index])

    def _text(self, value=None, fmt=None):
        return model.dumps(self.doc.root if value is None else value, appstate.indentValue(),
                           appstate.settings.option("sortKeysOnSave"), appstate.settings.option("asciiOnly"),
                           fmt or ("jsonl" if self.doc.format == "jsonl" else "json"))

    def save(self):
        if not self.doc.path:
            return self.saveAs()
        return self._write(self.doc.path, self._text())

    def saveAs(self):
        name = os.path.basename(self.doc.path) if self.doc.path else "data.json"
        with wx.FileDialog(self, _("Save as"), defaultFile=name, wildcard=_(
                "JSON (*.json)|*.json|JSON Lines (*.jsonl)|*.jsonl|All files|*.*"),
                style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return False
            path = dlg.GetPath()
        fmt = "jsonl" if path.lower().endswith((".jsonl", ".ndjson")) else "json"
        if fmt == "jsonl" and not isinstance(self.doc.root, list):
            showError(self, _("JSON Lines needs a list at the top. Saved as normal JSON instead."))
            fmt = "json"
        self.doc.format = fmt
        if self._write(path, self._text(fmt=fmt)):
            self.doc.path = path
            appstate.settings.addRecent(path)
            self._updateLabels()
            return True
        return False

    def _write(self, path, text):
        try:
            temp = path + ".tmp"
            with open(temp, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(text)
            os.replace(temp, path)
        except OSError as error:
            showError(self, _("Could not save {name}: {err}").format(name=path, err=error.strerror or error))
            return False
        self.doc.dirty = False
        self._updateLabels()
        ui.message(_("Saved {name}.").format(name=os.path.basename(path)))
        return True

    def importCsv(self):
        with wx.FileDialog(self, _("Import a CSV file"), wildcard=_("CSV and text files|*.csv;*.tsv;*.txt|All files|*.*"),
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        with FormDialog(self, _("Import CSV"), [
            ("delimiter", "choice", _("&Separator"), 0, [_("Find out"), _("Comma"), _("Semicolon"), _("Tab"),
                                                          _("Vertical bar")]),
            ("guess", "check", _("Turn numbers, true, false and null into their types"), True),
            ("where", "choice", _("&Put the rows"), 0, [_("In a new document"), _("At the end of this table")]),
        ]) as form:
            if form.ShowModal() != wx.ID_OK:
                return
            values = form.values()
        text = readTextFile(path)
        delimiter = [None, ",", ";", "\t", "|"][values["delimiter"]]
        records = model.fromCsv(text, delimiter, values["guess"])
        if values["where"] == 1:
            node = self.node()
            if not isinstance(node, list):
                showError(self, _("This part is not a list. Go to a list first, or import into a new document."))
                return
            self.doc.remember(_("import"), self.at)
            node.extend(records)
            self.refresh()
        elif self._confirmDiscard():
            self.setDocument(model.Document(records))
            self.doc.dirty = True
            self._updateLabels()
        else:
            return
        ui.message(_("{n} rows imported.").format(n=len(records)))

    def exportCsv(self):
        if self.kind() == "scalar":
            ui.message(_("A single value has no table."))
            return
        with wx.FileDialog(self, _("Export as CSV"), defaultFile="table.csv", wildcard="CSV (*.csv)|*.csv",
                           style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        with open(path, "w", encoding="utf-8-sig", newline="") as stream:
            stream.write(model.toCsv(self.node()))
        ui.message(_("Saved {name}. Excel opens it.").format(name=os.path.basename(path)))

    def exportJsonl(self):
        node = self.node()
        if not isinstance(node, list):
            showError(self, _("JSON Lines needs a list. Go to a list first."))
            return
        self._exportText(model.dumps(node, fmt="jsonl"), "data.jsonl", "JSON Lines (*.jsonl)|*.jsonl")

    def exportPart(self):
        self._exportText(self._text(self.node(), "json"), "part.json", "JSON (*.json)|*.json")

    def _exportText(self, text, name, wildcard):
        with wx.FileDialog(self, _("Export"), defaultFile=name, wildcard=wildcard,
                           style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        with open(path, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        ui.message(_("Saved {name}.").format(name=os.path.basename(path)))

    # ===== editing =====

    def _changed(self, row=None, col=None, say=None):
        self.refresh(row=row, col=col)
        if say:
            ui.message(say)

    def undo(self):
        done = self.doc.undo()
        if done:
            self._afterHistory(done, _("Undone: {what}"))
        else:
            ui.message(_("Nothing to undo."))

    def redo(self):
        done = self.doc.redo()
        if done:
            self._afterHistory(done, _("Redone: {what}"))
        else:
            ui.message(_("Nothing to redo."))

    def _afterHistory(self, done, text):
        label, at = done
        try:
            self.doc.node(self.at)
        except (KeyError, IndexError, TypeError):
            self.at = at
        self.refresh()
        ui.message(text.format(what=label))

    def askValue(self, title, value=NO_VALUE, kind=None, extra=()):
        """Ask for a value and its type. Returns the JSON value or NO_VALUE when cancelled."""
        if value is NO_VALUE:
            text, index = "", 0
        else:
            current = model.kindOf(value)
            index = TYPE_CHOICES.index(kind or current) if (kind or current) in TYPE_CHOICES else 0
            text = (model.toJsonText(value, indent=2) if model.isContainer(value) else
                    value if isinstance(value, str) else "" if value is None else model.toJsonText(value))
        long = "\n" in text or len(text) > 60 or index in (5, 6)
        fields = list(extra) + [
            ("value", "multiline" if long else "text", _("&Value"), text),
            ("type", "choice", _("&Type"), index, typeChoiceNames()),
        ]
        result = {}

        def validate(values):
            try:
                result["value"] = model.convertText(values["value"], TYPE_CHOICES[values["type"]])
            except JsonError as error:
                return str(error)
            return None
        with FormDialog(self, title, fields, validate=validate) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return NO_VALUE
            result["form"] = dlg.values()
        return result

    def editCell(self):
        row = self.currentRow()
        if row is None:
            return
        kind = self.kind()
        if kind == "object" and self.col == 0:
            self.renameKey()
            return
        if kind in ("object", "array") and self.col == 2 or kind == "scalar" and self.col == 1:
            names = typeChoiceNames()[1:]
            current = model.kindOf(self.doc.node(self.rowPath()))
            index = pickOne(self, _("New type"), names, TYPE_CHOICES[1:].index(current))
            if index is not None:
                self.changeType(TYPE_CHOICES[1:][index], self.rowPath())
            return
        if kind == "array" and self.col == 0:
            self.moveRowTo()
            return
        path = self.cellPath()
        if kind == "records" and path is None:
            column = self._column()
            if column is None:
                ui.message(_("This row is not an object."))
                return
            answer = self.askValue(_("Add {column} to this record").format(column=column),
                                   kind="auto")
            if answer is NO_VALUE:
                return
            record = self.doc.node(self.at + [row])
            self.doc.remember(_("edit"), self.at + [row])
            record[column] = answer["value"]
            self._changed(row, say=_("Saved."))
            return
        value = self.doc.node(path)
        if texteditor.isLongText(value):  # a long text is easier to edit in the big text window
            self.editLongText()
            return
        header = self.table.headers()[self.col]
        answer = self.askValue(_("Edit {name}").format(name=header if kind == "records" else model.pathString(path)),
                               value)
        if answer is NO_VALUE:
            return
        self.doc.set(path, answer["value"], _("edit"))
        self._changed(row, say=_("Saved."))

    def editAsJson(self):
        path = self.cellPath()
        if path is None:
            return
        value = self.doc.node(path)
        text = askText(self, _("JSON text of {path}").format(path=model.pathString(path)), _("Edit as JSON"),
                       default=model.toJsonText(value, indent=2), multiline=True)
        if text is None:
            return
        new = model.convertText(text, "auto" if text.strip()[:1] not in "{[" else (
            "object" if text.strip().startswith("{") else "array"))
        self.doc.set(path, new, _("edit"))
        self._changed(say=_("Saved."))

    def editDocumentText(self):
        self._textEditor(self._text(fmt="json"))

    def _textEditor(self, text, error=None, apply=True):
        """The whole document as text in the big text window; keeping checks it and shows where a mistake is.

        apply: put the result in the document (undo keeps the old one). Without apply the (value, format) is
        returned. Returns None when nothing was kept.
        """
        result = {}

        def keep(newText):
            try:
                value, fmt = model.parse(newText)
            except JsonError as err:
                return err
            result["value"], result["fmt"] = value, fmt
            if apply:
                self.doc.replaceNode([], value, _("edit as text"))
                self.at = []
                self.refresh(row=0, keepFilter=False)
            return None
        texteditor.editText(self, _("Edit the whole document as text"), text, keep, wrap=False, error=error)
        if "value" not in result:
            return None
        if apply:
            ui.message(_("Saved."))
        return result["value"], result["fmt"]

    def canEditText(self):
        """The cell holds a text, is empty (null) or is a missing value of a record."""
        if self.currentRow() is None:
            return False
        kind = self.kind()
        if kind in ("object", "array") and self.col != 1 or kind == "scalar" and self.col != 0:
            return False
        path = self.cellPath()
        if path is None:
            return kind == "records" and self._column() is not None
        value = self.doc.node(path)
        return isinstance(value, str) or value is None

    def editLongText(self):
        """The text of the cell in the big text window."""
        if not self.canEditText():
            ui.message(_("This cell is not a text. F2 edits it."))
            return
        row = self.currentRow()
        path = self.cellPath()
        if path is None:  # a record without this key: the text is added to it
            path = self.at + [self.table.rows[row], self._column()]
            text = ""
        else:
            value = self.doc.node(path)
            text = value if isinstance(value, str) else ""
        name = self.table.headers()[self.col] if self.kind() == "records" else model.pathString(path)

        def keep(newText):
            self.doc.set(path, newText, _("edit"))
            self._changed(row)
            return None
        if texteditor.editText(self, _("Text of {name}").format(name=name), text, keep):
            ui.message(_("Saved."))
        self.list.SetFocus()

    def copyCell(self):
        if wx.Window.FindFocus() is self.details:
            selected = self.details.GetStringSelection()
            copyText(selected or self.details.GetValue())
            return
        value = self.cellValue()
        if value is NO_VALUE:
            row = self.currentRow()
            copyText(self.table.text(row, self.col) if row is not None else "")
            return
        copyText(value if isinstance(value, str) else model.toJsonText(value, indent=2))

    def copyRow(self):
        path = self.rowPath()
        if path is not None:
            copyText(model.toJsonText(self.doc.node(path), indent=2))

    def copyPath(self):
        path = self.cellPath() or self.rowPath()
        if path is not None:
            copyText(model.pathString(path))

    def pasteCell(self):
        path = self.cellPath()
        text = clipboardText()
        if path is None or not text:
            ui.message(_("Nothing to paste."))
            return
        try:
            value = model.parse(text)[0]
        except JsonError:
            value = model.guessValue(text)
        self.doc.set(path, value, _("paste"))
        self._changed(say=_("Pasted."))

    def pasteRow(self):
        text = clipboardText()
        if not text.strip():
            ui.message(_("Nothing to paste."))
            return
        try:
            value = model.parse(text)[0]
        except JsonError:
            value = model.guessValue(text)
        node = self.node()
        if not isinstance(node, list):
            return
        items = value if isinstance(value, list) and self.kind() == "records" and all(
            isinstance(v, dict) for v in value) else [value]
        self.doc.remember(_("paste"), self.at)
        node.extend(items)
        self._changed(row=len(node) - 1, say=_("{n} rows pasted.").format(n=len(items)))

    # rows

    def addRow(self, before=None):
        kind = self.kind()
        node = self.node()
        if kind == "object":
            answer = self.askValue(_("Add a key"), kind="auto", extra=[("key", "text", _("&Key (name)"), "")])
            if answer is NO_VALUE:
                return
            key = answer["form"]["key"].strip()
            if not key:
                showError(self, _("The key cannot be empty."))
                return
            row = self.currentRow()
            position = None if row is None else list(node).index(self.table.rows[row]) + 1
            self.doc.addKey(self.at, key, answer["value"], position)
            self._changed(row=list(self.node()).index(key), col=1, say=_("Added."))
            return
        if kind == "records":
            record = self._recordForm(_("New row"), self.doc.newRecord(self.at))
            if record is None:
                return
            value = record
        elif kind == "array" or (isinstance(node, list) and not node):
            answer = self.askValue(_("New item"), kind="auto")
            if answer is NO_VALUE:
                return
            value = answer["value"]
        else:
            ui.message(_("A single value cannot get rows. Use Value, Wrap in a list."))
            return
        index = len(node) if before is None else before
        self.doc.insertItem(self.at, index, value)
        self._changed(row=index, say=_("Added as row {n}.").format(n=index + 1))

    def _recordForm(self, title, record):
        """One field per column; each is read as the column's usual type."""
        node = self.node()
        fields, kinds = [], {}
        for key, value in record.items():
            kind = model.columnKind(node, key) if isinstance(node, list) else model.kindOf(value)
            kinds[key] = kind
            shown = "" if value in ("", None) else (value if isinstance(value, str) else model.toJsonText(value))
            fields.append((key, "text", f"{key} ({model.typeName(kind)})", shown))
        fields.append(("__more", "text", _("More keys, written as name=value; name=value (optional)"), ""))
        with FormDialog(self, title, fields) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return None
            values = dlg.values()
        result = {}
        for key in record:
            text = values[key]
            kind = kinds[key]
            if text == "" and kind != "string":
                result[key] = None if kind not in ("object", "array") else model.defaultFor(kind)
                continue
            try:
                result[key] = model.convertText(text, kind)
            except JsonError:
                result[key] = model.guessValue(text)
        for pair in values["__more"].split(";"):
            if "=" in pair:
                name, _eq, text = pair.partition("=")
                if name.strip():
                    result[name.strip()] = model.guessValue(text)
        return result

    def insertRow(self):
        row = self.currentRow()
        if row is not None:
            self.addRow(before=row)

    def duplicateRow(self):
        row = self.currentRow()
        if row is None:
            return
        node = self.node()
        self.doc.insertItem(self.at, row + 1, copy.deepcopy(node[row]), _("duplicate"))
        self._changed(row=row + 1, say=_("Copied to row {n}.").format(n=row + 2))

    def renameKey(self):
        row = self.currentRow()
        if row is None or self.kind() != "object":
            return
        old = self.table.rows[row]
        new = askText(self, _("New name of the key"), _("Rename key"), default=old)
        if new is None or not new.strip() or new == old:
            return
        self.doc.renameKey(self.at, old, new.strip())
        self._changed(row=list(self.node()).index(new.strip()), say=_("Renamed."))

    def moveRow(self, step):
        row = self.currentRow()
        if row is None:
            return
        if self.filter:
            ui.message(_("Show all rows first (Escape), then move."))
            return
        if self.kind() == "object":
            key = self.table.rows[row]
            if self.doc.moveKey(self.at, key, step):
                self._changed(row=row + step, say=_("Position {n}.").format(n=row + step + 1))
            else:
                ui.message(_("Already at the top.") if step < 0 else _("Already at the bottom."))
            return
        if self.doc.moveItem(self.at, row, step):
            self._changed(row=row + step, say=_("Position {n}.").format(n=row + step + 1))
        else:
            ui.message(_("Already at the top.") if step < 0 else _("Already at the bottom."))

    def moveRowTo(self):
        row = self.currentRow()
        if row is None or not isinstance(self.node(), list):
            return
        total = len(self.node())
        answer = askText(self, _("New position (1 to {n})").format(n=total), _("Move to position"))
        if not answer or not answer.strip().isdigit():
            return
        target = max(0, min(total - 1, int(answer.strip()) - 1))
        node = self.node()
        self.doc.remember(_("move"), self.at)
        node.insert(target, node.pop(row))
        self._changed(row=target, say=_("Position {n}.").format(n=target + 1))

    def deleteRow(self):
        row = self.currentRow()
        if row is None:
            return
        if self.kind() == "object":
            self.doc.deleteKey(self.at, self.table.rows[row])
        elif self.kind() == "scalar":
            return
        else:
            self.doc.deleteItems(self.at, [row])
        count = len(self.table.rows) - 1
        self._changed(row=min(row, count - 1) if count else None, say=_("Deleted. Ctrl+Z brings it back."))

    def deleteFiltered(self):
        if not self.filter or not confirm(self, _("Delete the {n} rows the filter shows?").format(n=len(self.shown))):
            return
        rows = list(self.shown)
        self.doc.deleteItems(self.at, rows)
        self.filter = None
        self._changed(row=0, say=_("{n} rows deleted. Ctrl+Z brings them back.").format(n=len(rows)))

    # columns

    def addColumn(self):
        column = self._column()
        answer = self.askValue(_("Add a column"), kind="auto", extra=[
            ("name", "text", _("Column &name"), ""),
            ("where", "choice", _("&Place"), 0, [_("After the current column"), _("At the end")])])
        if answer is NO_VALUE:
            return
        name = answer["form"]["name"].strip()
        if not name:
            showError(self, _("The column needs a name."))
            return
        after = column if answer["form"]["where"] == 0 else None
        self.doc.addColumn(self.at, name, answer["value"], after)
        table = model.tableOf(self.node())
        self._changed(col=table.columns.index(name), say=_("Column {name} added.").format(name=name))

    def renameColumn(self):
        column = self._column()
        new = askText(self, _("New name of the column"), _("Rename column"), default=column)
        if new and new.strip() and new != column:
            self.doc.renameColumn(self.at, column, new.strip())
            self._changed(say=_("Renamed."))

    def deleteColumn(self):
        column = self._column()
        if confirm(self, _("Delete the column {name} from every row?").format(name=column)):
            self.doc.deleteColumn(self.at, column)
            self._changed(col=max(0, self.col - 1), say=_("Column deleted. Ctrl+Z brings it back."))

    def moveColumn(self, step):
        column = self._column()
        if self.doc.moveColumn(self.at, column, step):
            self._changed(col=self.col + step, say=_("Column {name} is number {n}.").format(
                name=column, n=self.col + step + 1))
        else:
            ui.message(_("First column.") if step < 0 else _("Last column."))

    def fillColumn(self):
        column = self._column()
        answer = self.askValue(_("Fill {name}").format(name=column), kind="auto", extra=[
            ("only", "check", _("Only &empty cells (missing, null or empty text)"), True)])
        if answer is NO_VALUE:
            return
        count = self.doc.fillColumn(self.at, column, answer["value"], answer["form"]["only"])
        self._changed(say=_("{n} cells filled.").format(n=count))

    def convertColumn(self):
        column = self._column()
        names = typeChoiceNames()[1:]
        index = pickOne(self, _("New type of every value in {name}").format(name=column), names)
        if index is None:
            return
        failed = self.doc.convertColumn(self.at, column, TYPE_CHOICES[1:][index])
        self._changed(say=_("Changed.") + (" " + _("{n} values could not be changed and were left.").format(
            n=failed) if failed else ""))

    def sortRows(self, descending):
        if self.kind() == "object":
            self.doc.replaceNode(self.at, model.sortKeys(self.node(), recursive=False, descending=descending),
                                 _("sort keys"))
            self._changed(row=0, say=_("Keys sorted."))
            return
        if self.kind() == "array":
            node = self.node()
            self.doc.remember(_("sort"), self.at)
            node[:] = model.sortRows([{"v": v} for v in node], "v", descending)
            node[:] = [item["v"] for item in node]
        else:
            column = self.table.columns[self.col]
            self.doc.sortRows(self.at, column, descending)
        self._changed(row=0, say=_("Sorted."))

    def columnStats(self):
        column = self.table.columns[self.col]
        stats = model.columnStatistics(self.node(), column)
        lines = [_("Column: {name}").format(name=self.table.headers()[self.col]),
                 _("Values: {n}").format(n=stats["count"]), _("Missing: {n}").format(n=stats["missing"]),
                 _("Empty (null or empty text): {n}").format(n=stats["empty"]),
                 _("Different values: {n}").format(n=stats["distinct"]),
                 _("Types: {list}").format(list=", ".join(f"{model.typeName(k)} {n}" for k, n in stats["kinds"].items()))]
        if "total" in stats:
            lines += [_("Smallest: {v}").format(v=stats["minimum"]), _("Largest: {v}").format(v=stats["maximum"]),
                      _("Total: {v}").format(v=stats["total"]), _("Average: {v:.4g}").format(v=stats["average"])]
        self._showTextWindow(_("Column statistics"), "\n".join(lines))

    # values

    def changeType(self, kind, path=None):
        path = path or self.cellPath()
        if path is None:
            return
        value = self.doc.node(path)
        new = model.convertValue(value, kind)
        self.doc.set(path, new, _("change type"))
        self._changed(say=_("Now {kind}.").format(kind=model.typeName(kind)))

    def wrap(self, kind):
        path = self.cellPath()
        if path is None:
            return
        value = self.doc.node(path)
        if kind == "array":
            new = [value]
        else:
            key = askText(self, _("Key for the value inside the new object"), _("Wrap in an object"), "value")
            if not key:
                return
            new = {key: value}
        self.doc.set(path, new, _("wrap"))
        self._changed(say=_("Wrapped."))

    def expandText(self):
        path = self.cellPath()
        value = self.doc.node(path)
        try:
            new, _fmt = model.parse(value)
        except JsonError as error:
            showError(self, str(error))
            return
        self.doc.set(path, new, _("read JSON in text"))
        self._changed(say=model.describeNode(new))

    # ===== find, filter =====

    def askFind(self):
        state = self.findState
        with FormDialog(self, _("Find"), [
            ("text", "text", _("&Find"), state["text"]),
            ("keys", "check", _("In &keys (names)"), state["keys"]),
            ("values", "check", _("In &values"), state["values"]),
            ("case", "check", _("&Match case"), state["case"]),
            ("whole", "check", _("&Whole value only"), state["whole"]),
        ], okLabel=_("&Find"), validate=lambda v: None if v["text"] else _("Type what to find.")) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            values = dlg.values()
        state.update(values)
        state["hits"] = model.find(self.doc.root, values["text"], values["keys"], values["values"], values["case"],
                                   values["whole"])
        state["index"] = -1
        if not state["hits"]:
            ui.message(_("{text} not found.").format(text=values["text"]))
            return
        ui.message(_("{n} found.").format(n=len(state["hits"])))
        self.findStep(1)

    def findStep(self, step):
        state = self.findState
        if not state["text"]:
            self.askFind()
            return
        state["hits"] = model.find(self.doc.root, state["text"], state["keys"], state["values"], state["case"],
                                   state["whole"])
        if not state["hits"]:
            ui.message(_("{text} not found.").format(text=state["text"]))
            return
        state["index"] = (state["index"] + step) % len(state["hits"])
        self.filter = None
        self.gotoFull(state["hits"][state["index"]])
        self.SetStatusText(_("Found {n} of {total}").format(n=state["index"] + 1, total=len(state["hits"])))

    def askReplace(self):
        with FormDialog(self, _("Replace text"), [
            ("old", "text", _("&Find"), self.findState["text"]),
            ("new", "text", _("&Replace with"), ""),
            ("case", "check", _("&Match case"), False),
            ("info", "info", _("Where"), _("Replaces inside all text values of the whole document. Keys stay.")),
        ], okLabel=_("Replace &all"), validate=lambda v: None if v["old"] else _("Type what to find.")) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            values = dlg.values()
        new, count = model.replaceAll(self.doc.root, values["old"], values["new"], values["case"])
        if not count:
            ui.message(_("{text} not found.").format(text=values["old"]))
            return
        self.doc.replaceNode([], new, _("replace"))
        self._changed(say=_("{n} replaced.").format(n=count))

    def askFilter(self):
        headers = self.table.headers()
        operators = [_("contains"), _("is"), _("is not"), _("is more than"), _("is less than"), _("is empty"),
                     _("is not empty")]
        with FormDialog(self, _("Filter the rows"), [
            ("column", "choice", _("&Column"), self.col + 1, [_("Any column")] + headers),
            ("op", "choice", _("&Condition"), 0, operators),
            ("value", "text", _("&Value"), ""),
        ], okLabel=_("&Filter")) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            values = dlg.values()
        columns = list(range(len(headers))) if values["column"] == 0 else [values["column"] - 1]
        op, wanted = values["op"], values["value"]
        table = self.table

        def raw(row, col):
            value = table.cell(row, col)
            return value

        def test(row):
            for col in columns:
                value = raw(row, col)
                text = table.text(row, col)
                if op == 0 and wanted.lower() in text.lower():
                    return True
                if op == 1 and text == wanted:
                    return True
                if op == 2 and text != wanted:
                    return True
                if op in (3, 4):
                    try:
                        number = float(wanted)
                    except ValueError:
                        number = None
                    if isinstance(value, (int, float)) and not isinstance(value, bool) and number is not None:
                        if (op == 3 and value > number) or (op == 4 and value < number):
                            return True
                    elif number is None and isinstance(value, str):
                        if (op == 3 and value > wanted) or (op == 4 and value < wanted):
                            return True
                if op == 5 and (value is NO_VALUE or value in ("", None, [], {})):
                    return True
                if op == 6 and not (value is NO_VALUE or value in ("", None, [], {})):
                    return True
            return False
        name = headers[columns[0]] if len(columns) == 1 else _("any column")
        self.filter = (f"{name} {operators[op]} {wanted}".strip(), test)
        self.refresh(row=None)
        ui.message(_("{n} rows shown. Escape shows all.").format(n=len(self.shown)))

    def clearFilter(self):
        row = self.currentRow()
        self.filter = None
        self.refresh(row=row, keepFilter=False)
        ui.message(_("All {n} rows shown.").format(n=len(self.shown)))

    # ===== views =====

    def showText(self):
        self._showTextWindow(model.pathString(self.at), self._text(self.node(), "json"))

    def _showTextWindow(self, title, text):
        dlg = wx.Dialog(self, title=title, size=(820, 600), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        sizer = wx.BoxSizer(wx.VERTICAL)
        box = winfix.fastText(wx.TextCtrl(dlg, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2 | wx.HSCROLL))
        box.ChangeValue(text)
        sizer.Add(box, 1, wx.EXPAND | wx.ALL, 6)
        close = wx.Button(dlg, wx.ID_CANCEL, _("Close"))
        sizer.Add(close, 0, wx.ALL | wx.ALIGN_RIGHT, 6)
        dlg.SetSizer(sizer)
        dlg.SetEscapeId(wx.ID_CANCEL)
        box.SetFocus()
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def showTree(self):
        dlg = TreeDialog(self, self.doc.root, self.cellPath() or self.at)
        try:
            chosen = dlg.chosen if dlg.ShowModal() == wx.ID_OK else None
        finally:
            dlg.Destroy()
        if chosen is not None:
            if model.isContainer(self.doc.node(chosen)):
                self.goTo(chosen)
            else:
                self.gotoFull(chosen)

    # ===== tools =====

    def checkSchema(self):
        with wx.FileDialog(self, _("Choose the JSON Schema file"), wildcard=_("JSON files|*.json|All files|*.*"),
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        schema, _fmt = model.parse(readTextFile(path))
        if not isinstance(schema, dict):
            showError(self, _("A JSON Schema file has an object {{ }} at the top."))
            return
        problems = model.validate(self.doc.root, schema)
        if not problems:
            showInfo(self, _("The document follows the schema."), _("Check against a schema"))
            return
        self._problemsDialog(_("{n} problems").format(n=len(problems)),
                             [(path_, f"{model.pathString(path_)} {message}") for path_, message in problems])

    def _problemsDialog(self, title, entries):
        """A list of (path, text); Enter goes to the place."""
        index = pickOne(self, title + "\n" + _("Enter goes to the selected place."), [t for _p, t in entries])
        if index is not None:
            path = entries[index][0]
            try:
                self.gotoFull(path)
            except (KeyError, IndexError, TypeError, ValueError):
                self.goTo(path[:-1] if path else [])

    def makeSchema(self):
        title = os.path.splitext(os.path.basename(self.doc.path))[0] if self.doc.path else ""
        schema = model.makeSchema(self.doc.root, title)
        if confirm(self, _("The schema is ready. Open it as a new document? (No: save it to a file.)")):
            if self._confirmDiscard():
                self.setDocument(model.Document(schema))
                self.doc.dirty = True
                self._updateLabels()
        else:
            self._exportText(model.dumps(schema), (title or "schema") + ".schema.json", "JSON (*.json)|*.json")

    def compareFile(self):
        with wx.FileDialog(self, _("Compare with which file?"), wildcard=_("JSON files|*.json;*.jsonl|All files|*.*"),
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        other, _fmt = model.parse(readTextFile(path))
        diffs = model.compare(self.doc.root, other)
        if not diffs:
            showInfo(self, _("The two documents are the same."), _("Compare"))
            return
        words = {"added": _("only in the other file"), "removed": _("only in this document"),
                 "changed": _("different")}
        entries = []
        for p, what, old, new in diffs:
            text = f"{model.pathString(p)}: {words[what]}"
            if what == "changed":
                text += f": {model.preview(old, 60)} / {model.preview(new, 60)}"
            entries.append((p if what != "added" else p[:-1], text))
        self._problemsDialog(_("{n} differences").format(n=len(diffs)), entries)

    def documentStats(self):
        stats = model.statistics(self.doc.root)
        lines = [_("Values in all: {n}").format(n=stats["values"]),
                 _("Deepest level: {n}").format(n=stats["depth"]),
                 _("Different key names: {n}").format(n=stats["keys"])]
        lines += [f"{model.typeName(kind)}: {count}" for kind, count in stats["counts"].items()]
        size = len(self._text().encode("utf-8"))
        lines.append(_("Size when saved: {n} bytes").format(n=f"{size:,}"))
        self._showTextWindow(_("Statistics"), "\n".join(lines))

    def sortAllKeys(self):
        self.doc.replaceNode([], model.sortKeys(self.doc.root), _("sort all keys"))
        self._changed(say=_("All keys sorted."))

    def removeEmpty(self):
        if confirm(self, _("Remove every null, empty text, empty object and empty list in the whole document?")):
            self.doc.replaceNode([], model.removeEmpty(self.doc.root), _("remove empty values"))
            self._changed(say=_("Done. Ctrl+Z brings them back."))

    def flattenTable(self):
        node = self.node()
        self.doc.replaceNode(self.at, [model.flatten(i) if isinstance(i, dict) else i for i in node], _("flatten"))
        self._changed(col=0, say=_("Nested objects are now columns such as address.city."))

    def unflattenTable(self):
        node = self.node()
        self.doc.replaceNode(self.at, [model.unflatten(i) if isinstance(i, dict) else i for i in node],
                             _("unflatten"))
        self._changed(col=0, say=_("Done."))

    def settingsDialog(self):
        s = appstate.settings
        from .i18n import LANGUAGES
        codes = [c for c, _n in LANGUAGES]
        indents = ["2", "4", "tab", "none"]
        with FormDialog(self, _("Settings"), [
            ("language", "choice", _("Program &language (after a restart)"),
             codes.index(s.option("language")) if s.option("language") in codes else 0, [n for _c, n in LANGUAGES]),
            ("indent", "choice", _("&Indent when saving"), indents.index(s.option("indent"))
             if s.option("indent") in indents else 0, [_("2 spaces"), _("4 spaces"), _("Tab"),
                                                       _("None (one line, smallest file)")]),
            ("sort", "check", _("&Sort keys A to Z when saving"), s.option("sortKeysOnSave")),
            ("ascii", "check", _("Write non-English letters as \\u codes (ASCII only)"), s.option("asciiOnly")),
        ]) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            v = dlg.values()
        s.update(language=codes[v["language"]], indent=indents[v["indent"]], sortKeysOnSave=v["sort"],
                 asciiOnly=v["ascii"])
        s.save()
        ui.message(_("Settings saved."))

    def showKeys(self):
        self._showTextWindow(_("Keys"), _(
            "In the table:\n"
            "Up, Down: rows. Left, Right: columns (the column name and the value are spoken).\n"
            "Shift+Home, Shift+End: first or last column. Ctrl+K: say the cell again.\n"
            "Enter: open the object or list in the cell, or edit a plain value. Backspace: go back up.\n"
            "F2: edit the cell (a long text opens in a big text window). Shift+F2: edit the text in the big window. "
            "Ctrl+E: edit as JSON text. Insert: add a row (a form with all columns) or a key.\n"
            "In the big text window: Ctrl+S keeps the text, Ctrl+Enter keeps it and closes, Escape closes, Ctrl+F "
            "finds, Ctrl+G goes to a line, Ctrl+I says where you are, F1 lists its keys.\n"
            "Ctrl+Insert: insert before. Ctrl+D: duplicate. Alt+Up, Alt+Down: move. Delete: delete. Ctrl+R: rename "
            "a key.\n"
            "Alt+Left, Alt+Right: move a column. Ctrl+F2: rename a column. Ctrl+Alt+Insert: add a column.\n"
            "Ctrl+Shift+Up, Ctrl+Shift+Down: sort by the column (in an object: sort the keys). Ctrl+Shift+F: filter "
            "rows, Escape: all rows.\n"
            "Ctrl+Shift+L: fill the column. Ctrl+1 to Ctrl+6: change the type of the value to text, number, "
            "true/false, null, object or list.\n"
            "Ctrl+F: find, F3 and Shift+F3: next and previous. Ctrl+H: replace. Ctrl+G: go to a path. Ctrl+J: go "
            "to a column.\n"
            "Ctrl+T: tree of the whole document. F4: this part as text. Ctrl+Shift+W: where am I. F6: move between "
            "the table and the cell details.\n"
            "Ctrl+Z: undo, Ctrl+Y: redo. Ctrl+S: save, Ctrl+Shift+S: save as. Ctrl+N: new. Ctrl+O: open, "
            "Ctrl+Shift+O: recent files. Ctrl+W or Ctrl+F4: close the file.\n"
            "Ctrl+I: import CSV, Ctrl+Shift+X: export the table as CSV. Ctrl+Shift+I: statistics. F7: check against a "
            "schema.\n"
            "Applications key, Shift+F10 or a right click: a menu for the cell (open, edit, copy, paste, add, delete, "
            "and the Edit, View, Row, Column and Value menus). There is one in the cell details, in the tree and in "
            "the big text window too."))

    def _onClose(self, event):
        if event.CanVeto() and not self._confirmDiscard():
            event.Veto()
            return
        self._watch.Stop()
        event.Skip()


class TreeDialog(wx.Dialog):
    """The whole document as a tree. Enter goes to the chosen place in the table."""

    def __init__(self, parent, root, start):
        super().__init__(parent, title=_("Tree of the document"), size=(700, 620),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.chosen = None
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label=_("&Document (Enter goes there)")), 0, wx.ALL, 6)
        self.tree = winfix.fastText(wx.TreeCtrl(self, style=wx.TR_DEFAULT_STYLE | wx.TR_HAS_BUTTONS | wx.TR_SINGLE))
        sizer.Add(self.tree, 1, wx.EXPAND | wx.ALL, 6)
        buttons = wx.StdDialogButtonSizer()
        go = wx.Button(self, wx.ID_OK, _("&Go there"))
        buttons.AddButton(go)
        buttons.AddButton(wx.Button(self, wx.ID_CANCEL, _("Cancel")))
        buttons.Realize()
        sizer.Add(buttons, 0, wx.ALL | wx.EXPAND, 6)
        self.SetSizer(sizer)
        self.root = root
        top = self.tree.AddRoot(self._label("$", root))
        self.tree.SetItemData(top, [])
        self._addChildren(top, root, [])
        self.tree.Expand(top)
        self.tree.Bind(wx.EVT_TREE_ITEM_EXPANDING, self._onExpand)
        self.tree.Bind(wx.EVT_TREE_ITEM_ACTIVATED, lambda e: self._choose())
        ctxmenu.bind(self.tree, self.itemMenu)
        go.Bind(wx.EVT_BUTTON, lambda e: self._choose())
        self.SetEscapeId(wx.ID_CANCEL)
        self._select(start)
        self.tree.SetFocus()

    def itemMenu(self):
        """The menu of the Applications key on the selected place."""
        item = self.tree.GetSelection()
        if not item.IsOk():
            return []
        path = self.tree.GetItemData(item)
        value = model.getAt(self.root, path)
        opened = self.tree.IsExpanded(item)
        return [(_("&Go there") + "\tEnter", self._choose),
                (_("Close this branch") + "\tLeft" if opened else _("Open this branch") + "\tRight",
                 lambda: self.tree.Toggle(item), self.tree.ItemHasChildren(item)), None,
                (_("Copy the path"), lambda: copyText(model.pathString(path))),
                (_("Copy the value"), lambda: copyText(value if isinstance(value, str)
                                                       else model.toJsonText(value, indent=2)))]

    def _label(self, name, value):
        kind = model.kindOf(value)
        return f"{name}: {model.preview(value, 80)}" if kind not in ("object", "array") else (
            f"{name} {model.preview(value)}")

    def _addChildren(self, item, value, path):
        if self.tree.GetChildrenCount(item, False):
            return
        pairs = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else []
        for key, child in pairs:
            name = str(key) if isinstance(value, dict) else f"[{key + 1}]"
            sub = self.tree.AppendItem(item, self._label(name, child))
            self.tree.SetItemData(sub, path + [key])
            if model.isContainer(child) and child:
                self.tree.SetItemHasChildren(sub, True)

    def _onExpand(self, event):
        item = event.GetItem()
        path = self.tree.GetItemData(item)
        self._addChildren(item, model.getAt(self.root, path), path)

    def _select(self, path):
        item = self.tree.GetRootItem()
        for depth in range(len(path)):
            self._addChildren(item, model.getAt(self.root, path[:depth]), path[:depth])
            self.tree.Expand(item)
            child, cookie = self.tree.GetFirstChild(item)
            while child.IsOk() and self.tree.GetItemData(child) != path[:depth + 1]:
                child, cookie = self.tree.GetNextChild(item, cookie)
            if not child.IsOk():
                break
            item = child
        self.tree.SelectItem(item)
        self.tree.EnsureVisible(item)

    def _choose(self):
        item = self.tree.GetSelection()
        if item.IsOk():
            self.chosen = self.tree.GetItemData(item)
            self.EndModal(wx.ID_OK)
