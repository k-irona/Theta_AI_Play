"""Upload native BGRA frames once and scale them on the GPU in the HUD child window."""
import ctypes as c
from ctypes import wintypes as w


class PixelFormat(c.Structure):
    _fields_ = [("size", w.WORD), ("version", w.WORD), ("flags", w.DWORD),
                ("type", c.c_byte), ("color_bits", c.c_byte), ("channels", c.c_byte * 18),
                ("layer_mask", w.DWORD), ("visible_mask", w.DWORD), ("damage_mask", w.DWORD)]


gdi, gl = c.windll.gdi32, c.windll.opengl32
gl.wglCreateContext.argtypes = [w.HDC]
gl.wglCreateContext.restype = w.HANDLE
gl.wglMakeCurrent.argtypes = [w.HDC, w.HANDLE]
gl.wglDeleteContext.argtypes = [w.HANDLE]
gl.wglGetProcAddress.argtypes = [c.c_char_p]
gl.wglGetProcAddress.restype = c.c_void_p
gdi.ChoosePixelFormat.argtypes = [w.HDC, c.POINTER(PixelFormat)]
gdi.SetPixelFormat.argtypes = [w.HDC, c.c_int, c.POINTER(PixelFormat)]
gdi.GetPixelFormat.argtypes = [w.HDC]
gdi.SwapBuffers.argtypes = [w.HDC]
gl.glTexSubImage2D.argtypes = [c.c_uint, c.c_int, c.c_int, c.c_int, c.c_int, c.c_int,
                               c.c_uint, c.c_uint, c.c_void_p]
gl.glTexImage2D.argtypes = [c.c_uint, c.c_int, c.c_int, c.c_int, c.c_int, c.c_int,
                            c.c_uint, c.c_uint, c.c_void_p]


class TexturePreview:
    def __init__(self, dc):
        self.dc = dc
        fmt = PixelFormat(c.sizeof(PixelFormat), 1, 0x25, 0, 32)
        if not gdi.GetPixelFormat(dc):
            index = gdi.ChoosePixelFormat(dc, c.byref(fmt))
            if not index or not gdi.SetPixelFormat(dc, index, c.byref(fmt)):
                raise OSError("Pixel format unavailable")
        self.context = gl.wglCreateContext(dc)
        if not self.context or not gl.wglMakeCurrent(dc, self.context):
            self.close()
            raise OSError("OpenGL context unavailable")
        swap_interval = gl.wglGetProcAddress(b"wglSwapIntervalEXT")
        if swap_interval and swap_interval not in (1, 2, 3, c.c_void_p(-1).value):
            c.WINFUNCTYPE(c.c_int,c.c_int)(swap_interval)(0)
        gl.glEnable(0x0DE1)  # GL_TEXTURE_2D
        for param in (0x2800, 0x2801):  # magnification and minification filters
            gl.glTexParameteri(0x0DE1, param, 0x2601)
        self.texture_size = None

    def paint(self, frame, size):
        width, height = frame.width, frame.height
        scale = min(size[0] / width, size[1] / height)
        dw, dh = max(1, round(scale * width)), max(1, round(scale * height))
        gl.glViewport((size[0]-dw)//2, (size[1]-dh)//2, dw, dh)
        gl.glClear(0x4000)
        gl.glPixelStorei(0x0CF2, frame.frame_buffer.strides[0] // 4)  # GL_UNPACK_ROW_LENGTH
        pixels = frame.frame_buffer.ctypes.data
        if self.texture_size != (width,height):
            gl.glTexImage2D(0x0DE1,0,0x8058,width,height,0,0x80E1,0x1401,pixels)
            self.texture_size = width,height
        else:
            gl.glTexSubImage2D(0x0DE1,0,0,0,width,height,0x80E1,0x1401,pixels)
        gl.glBegin(0x0007)  # GL_QUADS; capture rows are top-down
        for u,v,x,y in ((0,1,-1,-1),(1,1,1,-1),(1,0,1,1),(0,0,-1,1)):
            gl.glTexCoord2i(u,v)
            gl.glVertex2i(x,y)
        gl.glEnd()
        return gdi.SwapBuffers(self.dc)

    def close(self):
        if self.context:
            gl.wglMakeCurrent(None,None)
            gl.wglDeleteContext(self.context)
            self.context = None
