"""Windows overlay shortcuts, registered only while the overlay exists."""
import ctypes
from ctypes import wintypes
import queue
import sys
import threading


def set_passthrough(window, enabled):
    """Toggle WS_EX_TRANSPARENT on this layered Tk wrapper only."""
    if sys.platform != "win32":
        return False
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user.GetAncestor.restype = wintypes.HWND
    user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
    hwnd = user.GetAncestor(window.winfo_id(), 2)
    if not hwnd:
        return False
    style = user.GetWindowLongW(hwnd, -20)
    if enabled and not (style & 0x80000):  # WS_EX_LAYERED
        return False
    user.SetWindowLongW(hwnd, -20, style | 0x20 if enabled else style & ~0x20)
    return bool(user.GetWindowLongW(hwnd, -20) & 0x20) == enabled


class OverlayKeys:
    """A private Win32 queue; no keyboard hooks or background Tk calls."""
    def __init__(self, window, callback):
        self.events = queue.SimpleQueue()
        self.stop = threading.Event()
        self.available = set()
        self.window, self.callback = window, callback
        self.timer = None
        self.worker = None
        if sys.platform == "win32":
            self.worker = threading.Thread(target=self._listen, daemon=True)
            self.worker.start()
            self.timer = window.after(80, self._poll)

    def _listen(self):
        user = ctypes.WinDLL("user32")
        keys = {1: "H", 2: "P"}
        active = {}
        try:
            for num, key in keys.items():
                if user.RegisterHotKey(None, num, 0x4003, ord(key)):
                    active[num] = key
            self.events.put(set(active.values()))
            msg = wintypes.MSG()
            while not self.stop.is_set():
                while user.PeekMessageW(ctypes.byref(msg), None, 0x0312, 0x0312, 1):
                    if msg.wParam in active:
                        self.events.put(active[msg.wParam])
                self.stop.wait(0.06)
        finally:
            for num in active:
                user.UnregisterHotKey(None, num)

    def _poll(self):
        self.timer = self.window.after(80, self._poll)
        while not self.events.empty():
            key = self.events.get_nowait()
            if isinstance(key, set):
                self.available = key
                self.callback("ready")
            else:
                self.callback(key)
        if self.available and not self.worker.is_alive():
            self.available.clear()
            self.callback("recover")

    def close(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        self.stop.set()
        if self.worker:
            self.worker.join(timeout=0.25)
