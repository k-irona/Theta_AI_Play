"""Display captured game frames in the HUD client area using a 32-bit Windows DIB."""
import ctypes as ct
from ctypes import wintypes
import time

import cv2
from windows_capture import WindowsCapture
from texture_preview import TexturePreview


class BitmapHeader(ct.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
                ("image_size", wintypes.DWORD), ("x_ppm", wintypes.LONG), ("y_ppm", wintypes.LONG),
                ("colors", wintypes.DWORD), ("important", wintypes.DWORD)]


user = ct.windll.user32
user.GetDC.argtypes = [wintypes.HWND]
user.GetDC.restype = wintypes.HDC
user.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
blit = ct.windll.gdi32.SetDIBitsToDevice
blit.argtypes = [wintypes.HDC, ct.c_int, ct.c_int, wintypes.DWORD, wintypes.DWORD,
                 ct.c_int, ct.c_int, wintypes.UINT, wintypes.UINT, ct.c_void_p,
                 ct.POINTER(BitmapHeader), wintypes.UINT]


TARGET_FPS = 60


class GamePreview:
    def __init__(self, root, surface):
        self.root, self.surface = root, surface
        self.hwnd = surface.winfo_id()
        self.dc = user.GetDC(self.hwnd)
        self.texture = None
        self.use_gpu = True
        self.control = None
        self.frame = None
        self.next_frame = 0.0
        self.size = (1, 1)
        self.next_attempt = 0
        surface.bind("<Expose>", self.expose, add="+")
        self.job = root.after(100, self.update)

    def expose(self, _):
        frame = self.frame
        if frame is not None:
            self.paint(frame)

    def start(self, hwnd):
        capture = WindowsCapture(window_hwnd=hwnd, cursor_capture=False,
                                 draw_border=False, minimum_update_interval=1000 // TARGET_FPS)

        @capture.event
        def on_frame_arrived(frame, control):
            now = time.perf_counter()
            if now < self.next_frame:
                return
            period = 1 / TARGET_FPS
            self.next_frame = max(self.next_frame + period, now)
            if self.use_gpu:
                if self.texture is None:
                    try:
                        self.texture = TexturePreview(self.dc)
                    except OSError:
                        self.use_gpu = False
                if self.texture is not None and self.texture.paint(frame, self.size):
                    return
            width, height = self.size
            scale = min(width / frame.width, height / frame.height)
            size = (max(1, round(frame.width * scale)), max(1, round(frame.height * scale)))
            # resize owns the new BGRA buffer after the capture callback returns.
            resized = cv2.resize(frame.frame_buffer, size, interpolation=cv2.INTER_LINEAR)
            self.frame = resized
            # Win32 painting can run on this thread. Tk widget calls stay on the UI thread.
            self.paint(resized)

        @capture.event
        def on_closed():
            self.frame = None
            if self.texture is not None:
                self.texture.close()
                self.texture = None

        self.control = capture.start_free_threaded()

    def paint(self, frame):
        height, width = frame.shape[:2]
        header = BitmapHeader(ct.sizeof(BitmapHeader), width, -height, 1, 32)
        dc = user.GetDC(self.hwnd)
        try:
            return blit(dc, (self.size[0]-width)//2, (self.size[1]-height)//2, width, height,
                        0, 0, 0, height, frame.ctypes.data, ct.byref(header), 0)
        finally:
            user.ReleaseDC(self.hwnd, dc)

    def update(self):
        try:
            self.size = (max(1, self.surface.winfo_width()), max(1, self.surface.winfo_height()))
            if self.control and self.control.is_finished():
                self.control = None
            if self.control is None and time.monotonic() >= self.next_attempt:
                self.next_attempt = time.monotonic() + 2
                hwnd = user.FindWindowW(None, "Theta and Paralldox on Worldlines")
                if hwnd:
                    self.start(hwnd)
            if self.frame is None and self.texture is None and self.surface.cget("text") != "等待游戏画面":
                self.surface.configure(text="等待游戏画面")
        except (RuntimeError, OSError) as error:
            self.surface.configure(text=f"等待游戏画面 · {error}")
        finally:
            self.job = self.root.after(150, self.update)

    def close(self):
        self.root.after_cancel(self.job)
        if self.control and not self.control.is_finished():
            self.control.stop()
        if self.texture is not None:
            self.texture.close()
            self.texture = None
        user.ReleaseDC(self.hwnd, self.dc)
