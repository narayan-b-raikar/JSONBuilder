# JSON Builder, an accessible JSON viewer and editor.
# License: GNU General Public License v3 (GPL-3.0)

"""Guards against the two causes of a "frozen" window seen in the other programs of this group.

1. Kannada (and other Indian) text in a rich text box: Windows' automatic font choice (IMF_AUTOFONT) makes the
   box lay out the text very slowly, so the window stops answering. fastText() gives the box a font that has the
   Indian scripts (Nirmala UI) and turns the automatic font choice off.
2. A message box or dialog that opens while another program is in front can stay hidden behind it and lock the
   main window. bringDialogForward() shows such a dialog again when the main window is activated.

startHangWatch() writes where the program is stuck to errors.log when the window does not answer for a while.
Nothing here is needed outside Windows; there every function does nothing.
"""

import sys
import threading
import time

import wx

IS_WINDOWS = sys.platform == "win32"
_FACE = "Nirmala UI"
_faceOk = None

EM_SETLANGOPTIONS = 0x0400 + 120
EM_GETLANGOPTIONS = 0x0400 + 121
IMF_AUTOFONT = 0x0002


def _hasFace():
    global _faceOk
    if _faceOk is None:
        try:
            _faceOk = IS_WINDOWS and wx.FontEnumerator.IsValidFacename(_FACE)
        except Exception:
            _faceOk = False
    return _faceOk


def fastText(ctrl):
    """Make a text box quick with Kannada and other Indian text (see the module text). Returns ctrl.

    For other controls (lists, trees) only the font is set, so Indian text looks the same everywhere.
    """
    if not IS_WINDOWS:
        return ctrl
    try:
        if _hasFace():
            font = ctrl.GetFont()
            font.SetFaceName(_FACE)
            ctrl.SetFont(font)
        if isinstance(ctrl, wx.TextCtrl) and ctrl.GetWindowStyleFlag() & (wx.TE_RICH | wx.TE_RICH2):
            import ctypes
            send = ctypes.windll.user32.SendMessageW
            send.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)
            send.restype = ctypes.c_ssize_t
            handle = ctrl.GetHandle()
            options = send(handle, EM_GETLANGOPTIONS, 0, 0)
            send(handle, EM_SETLANGOPTIONS, 0, options & ~IMF_AUTOFONT)
    except Exception:
        pass
    return ctrl


def appActive():
    """True when a window of this program is in front (on Windows: asked from Windows itself)."""
    if IS_WINDOWS:
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return False
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            import os
            return pid.value == os.getpid()
        except Exception:
            pass
    app = wx.GetApp()
    try:
        return bool(app and app.IsActive())
    except Exception:
        return True


def _nativeDialogs():
    """Visible Windows dialogs (message boxes, file dialogs) of this program's own thread, the top one first."""
    if not IS_WINDOWS:
        return []
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        found = []
        name = ctypes.create_unicode_buffer(64)

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(hwnd, _param):
            user32.GetClassNameW(hwnd, name, 64)
            if name.value == "#32770" and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
            return True
        user32.EnumThreadWindows(ctypes.windll.kernel32.GetCurrentThreadId(), visit, 0)
        return found
    except Exception:
        return []


def _wxModal(frame):
    for window in wx.GetTopLevelWindows():
        try:
            if window is not frame and isinstance(window, wx.Dialog) and window.IsShown() and window.IsModal():
                return window
        except Exception:
            pass
    return None


def modalOpen(frame):
    """True while one of the program's dialogs is open (then the main window is rightly disabled)."""
    return _wxModal(frame) is not None or bool(_nativeDialogs())


def isEnabled(frame):
    if IS_WINDOWS:
        try:
            import ctypes
            return bool(ctypes.windll.user32.IsWindowEnabled(frame.GetHandle()))
        except Exception:
            pass
    return frame.IsEnabled()


def enable(frame):
    """Enable the main window again (in wx and in Windows itself)."""
    frame.Enable(True)
    if IS_WINDOWS:
        try:
            import ctypes
            ctypes.windll.user32.EnableWindow(frame.GetHandle(), True)
        except Exception:
            pass


def keepOnScreen(frame):
    """Move the window back to the screen when it is outside every monitor (for example after a monitor was
    removed). Returns True when it was moved."""
    try:
        if frame.IsIconized() or frame.IsMaximized():
            return False
        if wx.Display.GetFromWindow(frame) == wx.NOT_FOUND:
            area = wx.Display(0).GetClientArea()
            width, height = frame.GetSize()
            frame.SetSize(min(width, area.width), min(height, area.height))
            frame.Centre()
            return True
    except Exception:
        pass
    return False


def ownerFor(parent):
    """A shown window to own a message box: parent's top window if it is shown, else the main window, else None."""
    window = parent
    while window is not None and not window.IsTopLevel():
        window = window.GetParent()
    if window is not None and window.IsShown():
        return parent
    app = wx.GetApp()
    top = app.GetTopWindow() if app else None
    if top is not None and top.IsShown():
        return top
    return None


def bringDialogForward(frame):
    """When frame is activated while one of its dialogs is open, show that dialog in front and give it focus.

    Covers our own dialogs (wx) and the Windows ones (message boxes, file dialogs, class #32770).
    Returns True when a dialog was brought forward.
    """
    dialog = _wxModal(frame)
    if dialog is not None:
        try:
            if dialog.IsIconized():
                dialog.Iconize(False)
            dialog.Raise()
            return True
        except Exception:
            pass
    found = _nativeDialogs()
    if found:
        try:
            import ctypes
            ctypes.windll.user32.SetForegroundWindow(found[0])
            return True
        except Exception:
            pass
    return False


def startHangWatch(writeLog, seconds=15):
    """Write the stacks of all threads with writeLog(text) once, when the window has not answered for seconds."""
    state = {"answered": time.monotonic(), "written": False}

    def pong():
        state["answered"] = time.monotonic()
        state["written"] = False

    def watch():
        while True:
            time.sleep(5)
            app = wx.GetApp()
            if app is None:
                return
            try:
                wx.CallAfter(pong)
            except Exception:
                return
            if time.monotonic() - state["answered"] > seconds and not state["written"]:
                state["written"] = True
                try:
                    import traceback
                    frames = sys._current_frames()
                    text = "".join(f"Thread {ident}:\n" + "".join(traceback.format_stack(frame))
                                   for ident, frame in frames.items())
                    writeLog(f"The window did not answer for {seconds} seconds. Where the program was:\n{text}")
                except Exception:
                    pass
    threading.Thread(target=watch, name="hang-watch", daemon=True).start()
