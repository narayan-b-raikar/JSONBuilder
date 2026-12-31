# JSON Builder, an accessible JSON viewer and editor.
# License: GNU General Public License v3 (GPL-3.0)

"""A big window for editing a long text: the text of a cell, or the whole document as JSON.

Keys (also shown with F1 in the window):
    Ctrl+S keeps the text (the window stays open), Ctrl+Enter or OK keeps it and closes, Escape closes
    (and asks when there are changes that were not kept).
    Ctrl+F find, F3 and Shift+F3 next and previous, Ctrl+G go to a line, Ctrl+I say where the cursor is,
    Ctrl+O read a text file into the window, Ctrl+Shift+S write the text to a file.
    The Applications key, Shift+F10 or a right click opens a menu of these and of cut, copy and paste.
"""
import os

import ui
import wx

from . import ctxmenu, winfix
from .forms import askText, askYesNoCancel, showError, showInfo


# ===== text helpers (no window needed, so they can be tested) =====

def lineColumn(text, pos):
    """1-based line and column of the position pos in text."""
    pos = max(0, min(pos, len(text)))
    line = text.count("\n", 0, pos) + 1
    start = text.rfind("\n", 0, pos) + 1
    return line, pos - start + 1


def lineStart(text, line):
    """The position where the 1-based line starts; past the end the last line."""
    pos = 0
    for _number in range(max(1, line) - 1):
        found = text.find("\n", pos)
        if found < 0:
            break
        pos = found + 1
    return pos


def findText(text, query, start, forward=True):
    """Position of query in text from start (case is ignored), going round the end. -1 when it is not there."""
    if not query:
        return -1
    low, q = text.casefold(), query.casefold()
    if len(low) != len(text):  # casefold changed the length (rare letters): search as written
        low, q = text, query
    if forward:
        found = low.find(q, start)
        return found if found >= 0 else low.find(q)
    found = low.rfind(q, 0, max(0, start))
    return found if found >= 0 else low.rfind(q)


def counts(text):
    """(characters, words, lines)."""
    return len(text), len(text.split()), text.count("\n") + 1 if text else 0


def isLongText(value):
    """A text that is easier to edit in the big window than in a one-line box."""
    return isinstance(value, str) and ("\n" in value or len(value) > 100)


# ===== the window =====

class TextEditor(wx.Dialog):
    """keep(text) puts the text where it belongs and returns None, or returns an error (a text, or an error
    with .line and .column, where the cursor is then put); the window then stays open.
    error, when given, has .line and .column: the cursor starts there."""

    def __init__(self, parent, title, text, keep, wrap=True, error=None):
        super().__init__(parent, title=title, size=(960, 700),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
        self._keep = keep
        self._title = title
        self.kept = False
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(self, label=_("&Text (F1: keys)")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
        style = wx.TE_MULTILINE | wx.TE_RICH2 | wx.TE_NOHIDESEL | (0 if wrap else wx.HSCROLL)
        self.box = winfix.fastText(wx.TextCtrl(self, style=style))
        try:
            self.box.SetMaxLength(0)  # no 32 KB or 64 KB limit
        except Exception:
            pass
        self.box.ChangeValue(text)  # after the font is set, so a long Kannada text is laid out once
        self.box.SetInsertionPoint(0)
        sizer.Add(self.box, 1, wx.EXPAND | wx.ALL, 6)
        row = wx.BoxSizer(wx.HORIZONTAL)
        for label, handler in ((_("&Find... (Ctrl+F)"), self.askFind),
                               (_("Go to &line... (Ctrl+G)"), self.askLine),
                               (_("Read a text &file... (Ctrl+O)"), self.readFile),
                               (_("&Write to a text file... (Ctrl+Shift+S)"), self.writeFile)):
            button = wx.Button(self, label=label)
            button.Bind(wx.EVT_BUTTON, lambda e, h=handler: h())
            row.Add(button, 0, wx.RIGHT, 6)
        sizer.Add(row, 0, wx.LEFT | wx.RIGHT, 6)
        buttons = wx.StdDialogButtonSizer()
        ok = wx.Button(self, wx.ID_OK, _("OK"))
        buttons.AddButton(ok)
        buttons.AddButton(wx.Button(self, wx.ID_CANCEL, _("Close")))
        buttons.Realize()
        sizer.Add(buttons, 0, wx.ALL | wx.EXPAND, 6)
        self.SetSizer(sizer)
        self._query = ""
        ok.Bind(wx.EVT_BUTTON, lambda e: self.keepAndClose())
        self.Bind(wx.EVT_BUTTON, lambda e: self.close(), id=wx.ID_CANCEL)
        self.Bind(wx.EVT_CLOSE, lambda e: self.close() if e.CanVeto() else e.Skip())
        self.Bind(wx.EVT_CHAR_HOOK, self._onKey)
        ctxmenu.bind(self.box, self.textMenu)
        self.SetEscapeId(wx.ID_NONE)  # Escape is handled in _onKey, so unkept changes are never lost
        self.CentreOnParent()
        self.box.SetFocus()
        if error is not None and getattr(error, "line", None):
            wx.CallAfter(self.goTo, error.line, getattr(error, "column", 1) or 1)

    # ----- keys -----

    def _onKey(self, event):
        code, ctrl, shift = event.GetKeyCode(), event.ControlDown(), event.ShiftDown()
        alt = event.AltDown()
        if code == wx.WXK_ESCAPE:
            self.close()
        elif code in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and ctrl:
            self.keepAndClose()
        elif ctrl and not alt and code == ord("S") and shift:
            self.writeFile()
        elif ctrl and not alt and code == ord("S"):
            self.keep()
        elif ctrl and not alt and code == ord("F"):
            self.askFind()
        elif code == wx.WXK_F3 and not ctrl:
            self.findNext(-1 if shift else 1)
        elif ctrl and not alt and code == ord("G"):
            self.askLine()
        elif ctrl and not alt and code == ord("I"):
            self.sayPlace()
        elif ctrl and not alt and code == ord("O"):
            self.readFile()
        elif code == wx.WXK_F1:
            self.showKeys()
        else:
            event.Skip()

    def textMenu(self):
        """The menu of the Applications key."""
        box = self.box
        return [(_("Undo") + "\tCtrl+Z", box.Undo, box.CanUndo()), (_("Redo") + "\tCtrl+Y", box.Redo, box.CanRedo()),
                None,
                (_("Cut") + "\tCtrl+X", box.Cut, box.CanCut()), (_("Copy") + "\tCtrl+C", box.Copy, box.CanCopy()),
                (_("Paste") + "\tCtrl+V", box.Paste, box.CanPaste()),
                (_("Select all") + "\tCtrl+A", box.SelectAll, not box.IsEmpty()), None,
                (_("Find...") + "\tCtrl+F", self.askFind), (_("Find next") + "\tF3", self.findNext),
                (_("Go to line...") + "\tCtrl+G", self.askLine),
                (_("Say where the cursor is") + "\tCtrl+I", self.sayPlace), None,
                (_("Read a text file...") + "\tCtrl+O", self.readFile),
                (_("Write to a text file...") + "\tCtrl+Shift+S", self.writeFile), None,
                (_("Keep the text") + "\tCtrl+S", self.keep),
                (_("Keep the text and close") + "\tCtrl+Enter", self.keepAndClose)]

    def showKeys(self):
        showInfo(self, _(
            "Ctrl+S: keep the text (the window stays open).\n"
            "Ctrl+Enter or OK: keep the text and close.\n"
            "Escape or Close: close (you are asked when there are changes that were not kept).\n"
            "Ctrl+F: find. F3, Shift+F3: find next and previous.\n"
            "Ctrl+G: go to a line. Ctrl+I: say the line, column and the number of words.\n"
            "Ctrl+O: read a text file into the window (it replaces the text). Ctrl+Shift+S: write the text to "
            "a file.\n"
            "Ctrl+Z: undo typing. Ctrl+A: select all.\n"
            "Applications key: a menu of these commands and of cut, copy and paste."), self._title)

    # ----- keeping and closing -----

    def changed(self):
        return self.box.IsModified()

    def keep(self, announce=True):
        """Put the text where it belongs. True when it was kept."""
        error = self._keep(self.box.GetValue())
        if error:
            showError(self, str(error))
            if getattr(error, "line", None):
                self.goTo(error.line, getattr(error, "column", 1) or 1)
            self.box.SetFocus()
            return False
        self.box.DiscardEdits()
        self.kept = True
        if announce:
            ui.message(_("Kept."))
        return True

    def keepAndClose(self):
        if self.changed() and not self.keep(announce=False):
            return
        self.EndModal(wx.ID_OK)

    def close(self):
        if self.changed():
            answer = askYesNoCancel(self, _("The text has changes. Keep them?"))
            if answer == "cancel":
                self.box.SetFocus()
                return
            if answer == "yes" and not self.keep(announce=False):
                return
        self.EndModal(wx.ID_OK if self.kept else wx.ID_CANCEL)

    # ----- moving around -----

    def goTo(self, line, column=1):
        text = self.box.GetValue()
        start = lineStart(text, line)
        end = text.find("\n", start)
        end = len(text) if end < 0 else end
        self.box.SetInsertionPoint(min(start + max(0, column - 1), end))
        self.box.ShowPosition(self.box.GetInsertionPoint())
        self.box.SetFocus()

    def askLine(self):
        text = self.box.GetValue()
        total = counts(text)[2]
        answer = askText(self, _("Line number (1 to {n})").format(n=total), _("Go to line"))
        if answer is None:
            return
        try:
            line = int(answer.strip())
        except ValueError:
            showError(self, _("Type a number."))
            return
        self.goTo(max(1, min(line, total)))
        ui.message(_("Line {n}").format(n=max(1, min(line, total))))

    def sayPlace(self):
        text = self.box.GetValue()
        line, column = lineColumn(text, self.box.GetInsertionPoint())
        chars, words, lines = counts(text)
        ui.message(_("Line {line} of {lines}, column {column}. {words} words, {chars} characters.").format(
            line=line, lines=lines, column=column, words=words, chars=chars))

    def askFind(self):
        answer = askText(self, _("Find"), _("Find"), default=self._query)
        if answer is None or not answer:
            self.box.SetFocus()
            return
        self._query = answer
        self.findNext(1, fromStart=False)

    def findNext(self, step=1, fromStart=False):
        if not self._query:
            self.askFind()
            return
        text = self.box.GetValue()
        start, end = self.box.GetSelection()
        begin = (end if start != end else self.box.GetInsertionPoint()) if step > 0 else start
        found = findText(text, self._query, 0 if fromStart else begin, forward=step > 0)
        self.box.SetFocus()
        if found < 0:
            ui.message(_("{text} was not found.").format(text=self._query))
            return
        self.box.SetSelection(found, found + len(self._query))
        self.box.ShowPosition(found)
        line, _column = lineColumn(text, found)
        ui.message(_("Line {line}: {text}").format(line=line, text=text[lineStart(text, line):].split("\n")[0]))

    # ----- files -----

    def readFile(self):
        with wx.FileDialog(self, _("Read a text file"), wildcard=_("Text files|*.txt;*.md;*.json;*.csv|All files|*.*"),
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                self.box.SetFocus()
                return
            path = dlg.GetPath()
        from .mainframe import readTextFile
        try:
            text = readTextFile(path)
        except OSError as error:
            showError(self, str(error))
            return
        self.box.SetValue(text.replace("\r\n", "\n").replace("\r", "\n"))
        self.box.MarkDirty()
        self.box.SetInsertionPoint(0)
        self.box.SetFocus()
        ui.message(_("{name} read. Ctrl+S keeps it.").format(name=os.path.basename(path)))

    def writeFile(self):
        with wx.FileDialog(self, _("Write the text to a file"), defaultFile="text.txt",
                           wildcard=_("Text files|*.txt|All files|*.*"),
                           style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                self.box.SetFocus()
                return
            path = dlg.GetPath()
        try:
            with open(path, "w", encoding="utf-8", newline="\r\n") as stream:
                stream.write(self.box.GetValue())
        except OSError as error:
            showError(self, str(error))
            return
        self.box.SetFocus()
        ui.message(_("Written to {name}.").format(name=os.path.basename(path)))


def editText(parent, title, text, keep, wrap=True, error=None):
    """Show the window. True when the text was kept at least once."""
    dlg = TextEditor(parent, title, text, keep, wrap=wrap, error=error)
    try:
        dlg.ShowModal()
        return dlg.kept
    finally:
        dlg.Destroy()
