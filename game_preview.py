"""Read-only Windows compositor preview of the game client."""
import ctypes as ct
from ctypes import wintypes as wt

class Properties(ct.Structure):
    _fields_ = [("flags", wt.DWORD), ("destination", wt.RECT), ("source", wt.RECT),
                ("opacity", wt.BYTE), ("visible", wt.BOOL), ("client_only", wt.BOOL)]

class GamePreview:
    def __init__(self, root, surface):
        self.root, self.surface = root, surface
        self.handle = wt.HANDLE()
        self.source = None
        self.dwm = ct.windll.dwmapi
        self.user = ct.windll.user32
        self.dwm.DwmRegisterThumbnail.argtypes = [wt.HWND, wt.HWND, ct.POINTER(wt.HANDLE)]
        self.dwm.DwmUpdateThumbnailProperties.argtypes = [wt.HANDLE, ct.POINTER(Properties)]
        self.dwm.DwmUnregisterThumbnail.argtypes = [wt.HANDLE]

    def update(self):
        source = self.user.FindWindowW(None, "Theta and Paralldox on Worldlines")
        if self.source != source:
            self.close()
        if not source or self.user.IsIconic(source):
            self.close()
            return False
        if not self.handle.value:
            destination = self.user.GetAncestor(self.root.winfo_id(), 2)
            if self.dwm.DwmRegisterThumbnail(destination, source, ct.byref(self.handle)):
                return False
            self.source = source
        size = wt.SIZE()
        if self.dwm.DwmQueryThumbnailSourceSize(self.handle, ct.byref(size)) or min(size.cx, size.cy) < 1:
            self.close()
            return False
        rect = wt.RECT()
        if not self.user.GetClientRect(source, ct.byref(rect)) or min(rect.right, rect.bottom) < 1:
            self.close()
            return False
        w, h = self.surface.winfo_width(), self.surface.winfo_height()
        scale = min(w / size.cx, h / size.cy)
        width, height = max(1, round(size.cx * scale)), max(1, round(size.cy * scale))
        x = self.surface.winfo_rootx() - self.root.winfo_rootx() + (w-width)//2
        y = self.surface.winfo_rooty() - self.root.winfo_rooty() + (h-height)//2
        props = Properties(flags=1|4|8|16, destination=wt.RECT(x,y,x+width,y+height),
                           opacity=255, visible=True, client_only=False)
        if self.dwm.DwmUpdateThumbnailProperties(self.handle, ct.byref(props)):
            self.close()
            return False
        return True

    def close(self):
        if self.handle.value:
            self.dwm.DwmUnregisterThumbnail(self.handle)
        self.handle = wt.HANDLE()
        self.source = None
