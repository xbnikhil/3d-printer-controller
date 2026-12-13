"""
3D Printer Controller - Bluetooth
Modern Premium UI + Custom smooth 3D viewer
Unified Upload + 3D Preview + Print + Built-in Slicer
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser
import tkinter.font as tkfont
import threading
import sys
import os
import math
import ctypes
import zipfile
import xml.etree.ElementTree as ET


def _enable_hidpi():
    """Render at native pixels on Windows instead of a blurry bitmap upscale."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


_enable_hidpi()


def install_native_chrome(app):
    """Borderless window that keeps native move, resize, Aero Snap and
    Windows 11 Snap Layouts (via HTMAXBUTTON hit-testing)."""
    if sys.platform != "win32":
        return False
    root = app.root
    user32 = ctypes.windll.user32
    try:
        root.update_idletasks()
        hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
    except Exception:
        return False

    GWL_STYLE = -16
    GWLP_WNDPROC = -4
    WS_CAPTION = 0x00C00000
    WS_THICKFRAME = 0x00040000
    WS_MINIMIZEBOX = 0x00020000
    WS_MAXIMIZEBOX = 0x00010000
    WS_SYSMENU = 0x00080000
    SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_FRAMECHANGED = 0x1, 0x2, 0x4, 0x20
    WM_NCCALCSIZE, WM_NCHITTEST, WM_NCLBUTTONDOWN = 0x83, 0x84, 0xA1

    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                         ctypes.c_ssize_t]
    user32.CallWindowProcW.restype = ctypes.c_ssize_t
    user32.CallWindowProcW.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.c_uint, ctypes.c_size_t,
                                       ctypes.c_ssize_t]

    try:
        style = int(user32.GetWindowLongPtrW(hwnd, GWL_STYLE))
        style = ((style & ~WS_CAPTION) | WS_THICKFRAME | WS_MINIMIZEBOX
                 | WS_MAXIMIZEBOX | WS_SYSMENU)
        user32.SetWindowLongPtrW(hwnd, GWL_STYLE, style)
        user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0,
                            SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER
                            | SWP_FRAMECHANGED)
    except Exception:
        return False

    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p,
                                ctypes.c_uint, ctypes.c_size_t,
                                ctypes.c_ssize_t)

    def inside(x, y, w, h, sx, sy):
        return x <= sx < x + w and y <= sy < y + h

    def hit_test(sx, sy):
        rx, ry = root.winfo_rootx(), root.winfo_rooty()
        ww, wh = root.winfo_width(), root.winfo_height()
        b = s(6)
        x, y = sx - rx, sy - ry
        left, right = x < b, x >= ww - b
        top, bottom = y < b, y >= wh - b
        if top and left:
            return 13
        if top and right:
            return 14
        if bottom and left:
            return 16
        if bottom and right:
            return 17
        if left:
            return 10
        if right:
            return 11
        if top:
            return 12
        if bottom:
            return 15
        mb = app.title_bar.btn_maximize
        if inside(mb.winfo_rootx(), mb.winfo_rooty(),
                  mb.winfo_width(), mb.winfo_height(), sx, sy):
            return 9  # HTMAXBUTTON -> Win11 snap flyout
        for btn in (app.title_bar.btn_minimize, app.title_bar.btn_close):
            if inside(btn.winfo_rootx(), btn.winfo_rooty(),
                      btn.winfo_width(), btn.winfo_height(), sx, sy):
                return 1  # HTCLIENT, let Tk handle the click
        tb = app.title_bar
        if inside(tb.winfo_rootx(), tb.winfo_rooty(),
                  tb.winfo_width(), tb.winfo_height(), sx, sy):
            return 2  # HTCAPTION -> native move / Aero Snap
        return 1

    @WNDPROC
    def wndproc(h, msg, wp, lp):
        try:
            if msg == WM_NCCALCSIZE and wp:
                return 0
            if msg == WM_NCHITTEST:
                sx = ctypes.c_short(lp & 0xFFFF).value
                sy = ctypes.c_short((lp >> 16) & 0xFFFF).value
                return hit_test(sx, sy)
            if msg == WM_NCLBUTTONDOWN and wp == 9:
                root.after(0, app.title_bar._toggle_maximize)
                return 0
        except Exception:
            pass
        return user32.CallWindowProcW(old_proc, h, msg, wp, lp)

    old_proc = user32.SetWindowLongPtrW(
        hwnd, GWLP_WNDPROC, ctypes.cast(wndproc, ctypes.c_void_p).value)
    if not old_proc:
        return False
    app._native_proc = wndproc
    app._native_old = old_proc
    app._native_hwnd = hwnd
    app.title_bar._native = True
    root.bind("<Configure>", lambda e: app.title_bar._sync_maximized(),
              add="+")
    return True


# Add local folder to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from connection import PrinterConnection
from gcode_sender import GCodeSender

# Keep native math libraries from reserving large per-thread buffers.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

# Pillow / numpy are required for the modern viewer
from PIL import Image, ImageTk, ImageDraw, ImageFont
import numpy as np

try:
    import moderngl
    MODERNGL_AVAILABLE = True
except Exception:
    MODERNGL_AVAILABLE = False

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    DND_AVAILABLE = True
except Exception:
    DND_AVAILABLE = False

try:
    from stl import mesh
    STL_AVAILABLE = True
except ImportError:
    STL_AVAILABLE = False


# ======================================================================
# Mesh file loading — STL, OBJ and 3MF
# ======================================================================
_3MF_NS = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
_3MF_UNIT_MM = {
    "micron": 0.001,
    "millimeter": 1.0,
    "centimeter": 10.0,
    "inch": 25.4,
    "foot": 304.8,
    "meter": 1000.0,
}


class MeshVectors:
    """Small holder so the viewer/slicer work with STL, OBJ and 3MF alike."""

    def __init__(self, vectors):
        self.vectors = np.asarray(vectors, dtype=np.float32)


def _obj_vectors(path):
    verts = []
    tris = []
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith("v "):
                p = line.split()
                if len(p) >= 4:
                    verts.append((float(p[1]), float(p[2]), float(p[3])))
            elif line.startswith("f "):
                idx = []
                for token in line.split()[1:]:
                    i = int(token.split("/")[0])
                    idx.append(i - 1 if i > 0 else len(verts) + i)
                for k in range(1, len(idx) - 1):
                    tris.append((idx[0], idx[k], idx[k + 1]))
    if not verts or not tris:
        raise ValueError("OBJ file contains no triangles")
    v = np.asarray(verts, dtype=np.float32)
    t = np.asarray(tris, dtype=np.int64)
    return v[t.reshape(-1)].reshape(-1, 3, 3)


def _3mf_transform(text):
    if not text:
        return np.eye(4, dtype=np.float64)
    vals = [float(x) for x in text.replace(",", " ").split()]
    if len(vals) != 12:
        return np.eye(4, dtype=np.float64)
    # 3MF stores a 4x3 affine matrix in row-major order.
    return np.array([
        [vals[0], vals[1], vals[2], 0.0],
        [vals[3], vals[4], vals[5], 0.0],
        [vals[6], vals[7], vals[8], 0.0],
        [vals[9], vals[10], vals[11], 1.0],
    ], dtype=np.float64)


def _3mf_local(tag):
    return tag.rsplit("}", 1)[-1]


def _3mf_attr(element, name):
    for key, value in element.attrib.items():
        if key.rsplit("}", 1)[-1] == name:
            return value
    return None


def _3mf_parse_part(data):
    try:
        text = data.decode("utf-8-sig")
    except Exception:
        text = data.decode("utf-8", errors="ignore")
    root = ET.fromstring(text)
    scale = _3MF_UNIT_MM.get(
        (_3mf_attr(root, "unit") or "millimeter").lower(), 1.0)
    objects = {}
    for element in root.iter():
        if _3mf_local(element.tag) != "object":
            continue
        oid = _3mf_attr(element, "id")
        mesh_el = None
        comp_el = None
        for child in element:
            local = _3mf_local(child.tag)
            if local == "mesh":
                mesh_el = child
            elif local == "components":
                comp_el = child
        if mesh_el is not None:
            verts = []
            tris = []
            for node in mesh_el.iter():
                local = _3mf_local(node.tag)
                if local == "vertex":
                    verts.append((float(_3mf_attr(node, "x")),
                                  float(_3mf_attr(node, "y")),
                                  float(_3mf_attr(node, "z"))))
                elif local == "triangle":
                    tris.append((int(_3mf_attr(node, "v1")),
                                 int(_3mf_attr(node, "v2")),
                                 int(_3mf_attr(node, "v3"))))
            objects[oid] = ("mesh", np.asarray(verts, dtype=np.float64),
                            np.asarray(tris, dtype=np.int64))
        else:
            comps = []
            if comp_el is not None:
                for comp in comp_el:
                    if _3mf_local(comp.tag) != "component":
                        continue
                    comps.append((_3mf_attr(comp, "objectid"),
                                  _3mf_attr(comp, "transform"),
                                  _3mf_attr(comp, "path")))
            objects[oid] = ("components", comps)

    items = []
    for element in root.iter():
        if _3mf_local(element.tag) != "build":
            continue
        for item in element:
            if _3mf_local(item.tag) == "item":
                items.append((_3mf_attr(item, "objectid"),
                              _3mf_attr(item, "transform"),
                              _3mf_attr(item, "path")))
    return {"objects": objects, "items": items, "scale": scale}


def _3mf_mesh_world(obj, matrix, scale):
    verts, tris = obj[1], obj[2]
    if len(verts) == 0 or len(tris) == 0:
        return None
    valid = ((tris >= 0).all(axis=1) & (tris < len(verts)).all(axis=1))
    tris = tris[valid]
    if len(tris) == 0:
        return None
    v4 = np.hstack([verts, np.ones((len(verts), 1))])
    world = (v4 @ matrix)[:, :3] * scale
    return world[tris.reshape(-1)].reshape(-1, 3, 3)


def _3mf_vectors(path):
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        model_names = [n for n in names if n.lower().endswith(".model")]
        if not model_names:
            raise ValueError("3MF archive has no 3D model part")

        primary = None
        if "_rels/.rels" in names:
            try:
                rels = ET.fromstring(z.read("_rels/.rels"))
                for rel in rels:
                    target = (rel.get("Target", "") or "").lstrip("/")
                    if rel.get("Type", "").endswith("/3dmodel") and target in names:
                        primary = target
                        break
            except Exception:
                pass
        if primary is None:
            primary = ("3D/3dmodel.model" if "3D/3dmodel.model" in names
                       else model_names[0])

        parts = {}
        for name in set(model_names + [primary]):
            try:
                parts[name] = _3mf_parse_part(z.read(name))
            except Exception:
                continue

    def resolve_part(candidate, fallback):
        if not candidate:
            return fallback
        candidate = candidate.replace("\\", "/").lstrip("/")
        if candidate in parts:
            return candidate
        base = candidate.rsplit("/", 1)[-1]
        for key in parts:
            if key.rsplit("/", 1)[-1] == base:
                return key
        return fallback

    chunks = []

    def add_object(part, oid, matrix, depth=0):
        if depth > 24:
            return
        info = parts.get(part)
        if not info:
            return
        obj = info["objects"].get(oid)
        if not obj:
            return
        if obj[0] == "mesh":
            chunk = _3mf_mesh_world(obj, matrix, info["scale"])
            if chunk is not None:
                chunks.append(chunk)
            return
        for child, transform, comp_path in obj[1]:
            target = resolve_part(comp_path, part)
            add_object(target, child,
                       _3mf_transform(transform) @ matrix, depth + 1)

    info = parts.get(primary)
    if info:
        for oid, transform, item_path in info["items"]:
            target = resolve_part(item_path, primary)
            add_object(target, oid, _3mf_transform(transform))

    # Some project files keep meshes in sibling parts and do not list them in
    # the primary build. Flatten every mesh as a final fallback.
    if not chunks:
        for part, pinfo in parts.items():
            for obj in pinfo["objects"].values():
                if obj[0] == "mesh":
                    chunk = _3mf_mesh_world(obj, np.eye(4), pinfo["scale"])
                    if chunk is not None:
                        chunks.append(chunk)

    if not chunks:
        raise ValueError("3MF file contains no triangles")
    return np.concatenate(chunks, axis=0).astype(np.float32)


def load_mesh_vectors(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".stl":
        if not STL_AVAILABLE:
            raise RuntimeError("numpy-stl is not installed")
        return np.asarray(mesh.Mesh.from_file(path).vectors, dtype=np.float32)
    if ext == ".3mf":
        return _3mf_vectors(path)
    if ext == ".obj":
        return _obj_vectors(path)
    raise ValueError(f"Unsupported mesh format: {ext}")


# ======================================================================
# Design System — Light "Coastal" Theme (default) + dark fallback
# ======================================================================
class Design:
    # Light palette inspired by sky / sea / grass: white cards on soft blue,
    # a bright sky-blue primary and a sea-green accent.
    LIGHT = {
        "bg": "#eef5fb",
        "surface": "#ffffff",
        "card": "#f4f9fd",
        "card_hover": "#e3eef8",
        "primary": "#1d8cf8",
        "primary_hover": "#0b74d1",
        "primary_light": "#d9ecff",
        "text": "#0d2433",
        "text_soft": "#3f6076",
        "text_muted": "#7d97aa",
        "border": "#dbe9f4",
        "border_light": "#c6dbea",
        "success": "#1fa971",
        "danger": "#e5484d",
        "warning": "#d98a05",
        "console_bg": "#f3f9fd",
        "console_fg": "#176b5a",
        "header": "#ffffff",
        "header_text": "#0d2433",
        "shadow": "#d5e4ef",
        "disabled_bg": "#e6eff6",
        "disabled_fg": "#8ba3b4",
        "viewer_top": "#ffffff",
        "viewer_bottom": "#dceffb",
    }

    DARK = {
        "bg": "#0a0f1c",
        "surface": "#111a2e",
        "card": "#18233d",
        "card_hover": "#22304c",
        "primary": "#3b82f6",
        "primary_hover": "#60a5fa",
        "primary_light": "#1e3a8a",
        "text": "#f1f5f9",
        "text_soft": "#cbd5e1",
        "text_muted": "#8194ad",
        "border": "#1f2c44",
        "border_light": "#2d3d5c",
        "success": "#22c55e",
        "danger": "#ef4444",
        "warning": "#f59e0b",
        "console_bg": "#070c16",
        "console_fg": "#4ade80",
        "header": "#0a0f1c",
        "header_text": "#f1f5f9",
        "shadow": "#050912",
        "disabled_bg": "#24304a",
        "disabled_fg": "#6b7d99",
        "viewer_top": "#111a2e",
        "viewer_bottom": "#0a101d",
    }

    # Set by the app while building the UI so custom widgets follow the theme.
    ACTIVE = None
    # Pixel scale for high-DPI displays (1.0 at 96 DPI).
    SCALE = 1.0

    FONT_TITLE = ("Segoe UI", 18, "bold")
    FONT_H = ("Segoe UI", 14, "bold")
    FONT_BODY = ("Segoe UI", 10)
    FONT_BUTTON = ("Segoe UI", 10, "bold")
    FONT_SMALL = ("Segoe UI", 9)
    FONT_MONO = ("Consolas", 9)
    FONT_NAV = ("Segoe UI", 10, "bold")
    FONT_ICON = ("Segoe UI Symbol", 13)

    @staticmethod
    def palette():
        return Design.ACTIVE or Design.LIGHT

    @staticmethod
    def is_light(hex_color):
        h = hex_color.lstrip("#")
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        return (0.299 * r + 0.587 * g + 0.114 * b) > 140

    @staticmethod
    def mix(c1, c2, t):
        a = hex_to_rgb(c1)
        b = hex_to_rgb(c2)
        return "#{:02x}{:02x}{:02x}".format(
            *[int(round(a[i] * (1 - t) + b[i] * t)) for i in range(3)])

    @staticmethod
    def lighten(hex_color, amount):
        h = hex_color.lstrip("#")
        r = min(255, int(h[0:2], 16) + amount)
        g = min(255, int(h[2:4], 16) + amount)
        b = min(255, int(h[4:6], 16) + amount)
        return "#{:02x}{:02x}{:02x}".format(r, g, b)

    @staticmethod
    def darken(hex_color, amount):
        h = hex_color.lstrip("#")
        r = max(0, int(h[0:2], 16) - amount)
        g = max(0, int(h[2:4], 16) - amount)
        b = max(0, int(h[4:6], 16) - amount)
        return "#{:02x}{:02x}{:02x}".format(r, g, b)


def hex_to_rgb(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def s(value):
    """Scale a 96-DPI design pixel value to the current display DPI."""
    return int(round(value * Design.SCALE))


def resource_path(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def rounded_points(x1, y1, x2, y2, r=12):
    """Return a smooth rounded-rectangle point path."""
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    points = []
    corners = [
        (x2 - r, y1 + r, 270),
        (x2 - r, y2 - r, 0),
        (x1 + r, y2 - r, 90),
        (x1 + r, y1 + r, 180),
    ]
    for cx, cy, start in corners:
        for angle in range(start, start + 91, 15):
            rad = math.radians(angle)
            points.append((cx + r * math.cos(rad), cy + r * math.sin(rad)))
    points.append(points[0])
    return points


def round_rect(canvas, x1, y1, x2, y2, r=12, **kwargs):
    """Draw a smooth rounded rectangle polygon on a canvas."""
    return canvas.create_polygon(rounded_points(x1, y1, x2, y2, r),
                                 smooth=True, **kwargs)


# ======================================================================
# Rounded Button (custom drawn)
# ======================================================================
class RoundedButton(tk.Canvas):
    def __init__(self, parent, text="", command=None, bg=None, fg="#ffffff",
                 width=None, height=40, radius=8, font=None, icon="",
                 state="normal", padx=18, parent_bg=None, outline=None,
                 hover_bg=None):
        try:
            pbg = parent.cget("bg")
        except Exception:
            pbg = parent_bg or Design.palette()["bg"]
        super().__init__(parent, bg=pbg, bd=0, highlightthickness=0)
        self._bg = bg or Design.palette()["primary"]
        self._fg = fg
        self._outline = outline
        self._hover_bg = hover_bg
        self._icon = icon
        self._font = font or Design.FONT_BUTTON
        self._radius = s(radius)
        self._command = command
        self._disabled = (state == "disabled")
        self._hover = False
        self._active = False
        self._padx = s(padx)
        self._btn_height = s(height)
        height = self._btn_height

        display = text
        if icon and not display.startswith(icon):
            display = f"{icon}  {display}"
        self._display = display

        f = tkfont.Font(font=self._font)
        measured = f.measure(display) + self._padx * 2 + s(10)
        self._btn_width = s(width) if width else int(measured)
        self.configure(width=self._btn_width, height=self._btn_height)
        try:
            tk.Canvas.configure(self, cursor="hand2")
        except Exception:
            pass

        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 2 or h < 2:
            return
        if self._disabled:
            pal = Design.palette()
            bg, fg = pal["disabled_bg"], pal["disabled_fg"]
        elif self._hover:
            if self._hover_bg:
                bg = self._hover_bg
            elif Design.is_light(self._bg):
                bg = Design.darken(self._bg, 14)
            else:
                bg = Design.lighten(self._bg, 22)
            fg = self._fg
        else:
            bg, fg = self._bg, self._fg
        r = min(self._radius, h // 2)
        if self._outline:
            outline = self._outline
        elif Design.is_light(bg) and not self._disabled:
            outline = Design.darken(bg, 14)
        else:
            outline = bg
        round_rect(self, 1, 1, w - 1, h - 1, r, fill=bg,
                   outline=outline, width=1)
        self.create_text(w / 2, h / 2, text=self._display,
                         font=self._font, fill=fg)
        if self._active:
            self.create_line(w * 0.30, h - 3, w * 0.70, h - 3,
                             fill="#ffffff", width=3)

    def _enter(self, event):
        if self._disabled:
            return
        self._hover = True
        self._draw()

    def _leave(self, event):
        self._hover = False
        self._draw()

    def _click(self, event):
        if self._disabled:
            return
        if self._command:
            self._command()

    def configure(self, **kwargs):
        if "state" in kwargs:
            self._disabled = (kwargs.pop("state") == "disabled")
            self._draw()
            return
        if "icon" in kwargs:
            self._icon = kwargs.pop("icon")
        if "text" in kwargs:
            display = kwargs.pop("text")
            if self._icon and not display.startswith(self._icon):
                display = f"{self._icon}  {display}"
            self._display = display
        if "bg" in kwargs:
            self._bg = kwargs.pop("bg")
        if "fg" in kwargs:
            self._fg = kwargs.pop("fg")
        if "outline" in kwargs:
            self._outline = kwargs.pop("outline")
        if "hover_bg" in kwargs:
            self._hover_bg = kwargs.pop("hover_bg")
        tk.Canvas.configure(self, **kwargs)
        self._draw()

    def set_disabled(self, disabled):
        self._disabled = disabled
        self._draw()

    def set_active(self, active):
        self._active = active
        self._draw()


# ======================================================================
# Rounded Card (custom drawn, hosts tk children)
# ======================================================================
class RoundedCard(tk.Canvas):
    def __init__(self, parent, bg, parent_bg, radius=8, border=None, shadow=True):
        super().__init__(parent, bg=parent_bg, bd=0, highlightthickness=0)
        self._bg = bg
        self._radius = s(radius)
        self._pad = s(10)
        self._border = border or Design.lighten(bg, 12)
        self._shadow = Design.darken(parent_bg, 6) if shadow else parent_bg
        self.content = tk.Frame(self, bg=bg)
        self._win = self.create_window(self._pad, self._pad,
                                       window=self.content, anchor="nw")
        self.bind("<Configure>", self._resize)

    def _resize(self, event):
        w, h = event.width, event.height
        pad = self._pad
        self.itemconfigure(self._win, width=max(1, w - pad * 2),
                           height=max(1, h - pad * 2))
        self.delete("decor")
        if self._shadow != self.cget("bg"):
            round_rect(self, s(4), s(5), w - s(2), h - s(2), self._radius,
                       fill=self._shadow, outline=self._shadow, tags="decor")
        round_rect(self, s(2), s(2), w - s(4), h - s(4), self._radius,
                   fill=self._bg, outline=self._border, width=1, tags="decor")
        self.tag_lower("decor")


# ======================================================================
# Color swatch
# ======================================================================
class ColorSwatch(tk.Canvas):
    def __init__(self, parent, color, command, bg, size=28, radius=8):
        super().__init__(parent, width=s(size), height=s(size),
                         bg=bg, bd=0, highlightthickness=0)
        self._color = color
        self._command = command
        self._bg = bg
        self._radius = s(radius)
        self._selected = False
        self._over = False
        self.bind("<Button-1>", lambda e: self._command(self._color))
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Configure>", lambda e: self._draw())
        try:
            tk.Canvas.configure(self, cursor="hand2")
        except Exception:
            pass
        self._draw()

    def set_selected(self, selected):
        self._selected = selected
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4:
            return
        pal = Design.palette()
        fill = Design.lighten(self._color, 16) if self._over else self._color
        outline = pal["primary"] if self._selected else pal["border_light"]
        width = 3 if self._selected else 1
        round_rect(self, 2, 2, w - 2, h - 2, self._radius,
                   fill=fill, outline=outline, width=width)
        if self._selected:
            mark = "#ffffff" if not Design.is_light(self._color) else "#123044"
            self.create_line(w * 0.30, h * 0.52, w * 0.45, h * 0.68,
                             w * 0.72, h * 0.34, fill=mark,
                             width=max(2, s(2)), capstyle=tk.ROUND)

    def _enter(self, e):
        self._over = True
        self._draw()

    def _leave(self, e):
        self._over = False
        self._draw()


# ======================================================================
# Status pill (small rounded badge)
# ======================================================================
class StatusPill(tk.Canvas):
    def __init__(self, parent, text, bg, fg, dot_color, border,
                 height=28, padx=13):
        self._font = Design.FONT_SMALL
        f = tkfont.Font(font=self._font)
        self._text = text
        self._pad = s(padx)
        self._dot = s(3)
        width = f.measure(text) + self._pad * 2 + self._dot * 2 + s(8)
        super().__init__(parent, width=width, height=s(height),
                         bg=parent.cget("bg"), bd=0, highlightthickness=0)
        self._bg = bg
        self._fg = fg
        self._dot_color = dot_color
        self._border = border
        self._height = s(height)
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        round_rect(self, 1, 1, w - 1, h - 1, min(h // 2, s(14)),
                   fill=self._bg, outline=self._border, width=1)
        cy = h / 2
        x = self._pad + self._dot
        r = self._dot
        self.create_oval(x - r, cy - r, x + r, cy + r,
                         fill=self._dot_color, outline=self._dot_color)
        self.create_text(x + r + s(7), cy, text=self._text,
                         anchor="w", font=self._font, fill=self._fg)


# ======================================================================
# Port selector — explicit dropdown menu (reliable on Windows)
# ======================================================================
class PortSelector(tk.Frame):
    def __init__(self, parent, app, on_change, prefer=(), width=300):
        super().__init__(parent, bg=app.c["surface"])
        self.app = app
        self.c = app.c
        self.on_change = on_change
        self.prefer = tuple(k.lower() for k in prefer)
        self._map = {}
        self._selected = None
        self.btn = RoundedButton(
            self, text="Choose port  ▾", icon="🔌",
            command=self._show_menu, bg=self.c["card"], fg=self.c["text"],
            height=36, radius=8, padx=12, width=width)
        self.btn.pack(anchor="w")
        self.menu = tk.Menu(
            self, tearoff=0, bg=self.c["surface"], fg=self.c["text"],
            activebackground=self.c["primary"], activeforeground="#ffffff",
            font=Design.FONT_BODY)

    def set_ports(self, details):
        previous = self.selected_device
        self._map = {}
        self.menu.delete(0, "end")
        preferred = None
        previous_label = None
        for device, desc in details:
            desc = (desc or "Serial port").strip()
            label = f"{device} — {desc}"
            self._map[label] = (device, desc)
            self.menu.add_command(
                label=label, command=lambda l=label: self._select(l))
            if previous_label is None and device == previous:
                previous_label = label
            if preferred is None and any(k in desc.lower() for k in self.prefer):
                preferred = label
        best = previous_label or preferred
        if best is None and self._map:
            best = next(iter(self._map))
        if best:
            self._select(best)
        else:
            self._selected = None
            self.btn.configure(text="No ports found  ▾")
            self.on_change(None, "")

    def select_device(self, device):
        for label, (dev, desc) in self._map.items():
            if dev == device:
                self._select(label)
                return True
        return False

    def _select(self, label):
        self._selected = label
        device, desc = self._map.get(label, (label, ""))
        short = label if len(label) <= 36 else label[:35] + "…"
        self.btn.configure(text=f"{short}  ▾")
        self.on_change(device, desc)

    def _show_menu(self):
        if not self._map:
            self.on_change(None, "")
            return
        try:
            x = self.btn.winfo_rootx()
            y = self.btn.winfo_rooty() + self.btn.winfo_height()
            self.menu.tk_popup(x, y)
        finally:
            try:
                self.menu.grab_release()
            except Exception:
                pass

    @property
    def selected_device(self):
        if self._selected and self._selected in self._map:
            return self._map[self._selected][0]
        return self._selected or ""


# ======================================================================
# Connection window (Bluetooth / Wi-Fi / USB)
# ======================================================================
class ConnectionWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.c = app.c
        self.mode = "bluetooth"
        self.title("Printer Connection")
        self.configure(bg=self.c["bg"])
        self.resizable(False, False)
        try:
            self.transient(app.root)
        except Exception:
            pass
        try:
            self.iconbitmap(default=resource_path("icon.ico"))
        except Exception:
            pass
        w, h = s(600), s(600)
        self._center(w, h)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self.refresh_ports()
        self.sync_status()

    def _center(self, w, h):
        try:
            x = self.app.root.winfo_rootx() + (self.app.root.winfo_width() - w) // 2
            y = self.app.root.winfo_rooty() + (self.app.root.winfo_height() - h) // 2
        except Exception:
            x = y = 100
        self.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")

    def _entry(self, parent, width=18):
        e = tk.Entry(parent, width=width, font=Design.FONT_BODY,
                     bg=self.c["card"], fg=self.c["text"],
                     insertbackground=self.c["text"], relief="flat", bd=0,
                     highlightthickness=1,
                     highlightbackground=self.c["border"],
                     highlightcolor=self.c["primary"])
        return e

    def _build(self):
        outer = tk.Frame(self, bg=self.c["bg"])
        outer.pack(fill="both", expand=True, padx=s(20), pady=s(18))

        tk.Label(outer, text="Connect to printer", bg=self.c["bg"],
                 fg=self.c["text"], font=("Segoe UI", 16, "bold")).pack(anchor="w")
        tk.Label(outer,
                 text="Bluetooth, Wi-Fi or USB cable. Pick what is available.",
                 bg=self.c["bg"], fg=self.c["text_muted"],
                 font=Design.FONT_SMALL).pack(anchor="w", pady=(s(2), s(16)))

        tabs = tk.Frame(outer, bg=self.c["bg"])
        tabs.pack(anchor="w", pady=(0, s(14)))
        self.btn_bt = RoundedButton(
            tabs, text="Bluetooth", command=lambda: self._switch("bluetooth"),
            bg=self.c["primary"], fg="#ffffff", icon="🔵",
            height=38, radius=8, padx=16)
        self.btn_bt.pack(side="left", padx=(0, s(8)))
        self.btn_wifi = RoundedButton(
            tabs, text="Wi-Fi", command=lambda: self._switch("wifi"),
            bg=self.c["surface"], fg=self.c["text_soft"], icon="📶",
            height=38, radius=8, padx=16,
            outline=self.c["border_light"], hover_bg=self.c["card"])
        self.btn_wifi.pack(side="left", padx=(0, s(8)))
        self.btn_usb = RoundedButton(
            tabs, text="USB Cable", command=lambda: self._switch("usb"),
            bg=self.c["surface"], fg=self.c["text_soft"], icon="🔌",
            height=38, radius=8, padx=16,
            outline=self.c["border_light"], hover_bg=self.c["card"])
        self.btn_usb.pack(side="left")

        body = tk.Frame(outer, bg=self.c["surface"],
                        highlightbackground=self.c["border"],
                        highlightthickness=1, bd=0)
        body.pack(fill="both", expand=True)
        self.body = body

        # Bluetooth panel
        self.bt_frame = tk.Frame(body, bg=self.c["surface"])
        tk.Label(self.bt_frame, text="Bluetooth (SPP)", bg=self.c["surface"],
                 fg=self.c["text"], font=("Segoe UI", 12, "bold")).pack(
                     anchor="w", padx=s(20), pady=(s(18), s(2)))
        tk.Label(self.bt_frame,
                 text="Pair “3D_Printer_ESP32” in Windows, then choose the "
                      "Bluetooth SPP COM port. Do not use CP2102 here — that "
                      "is the USB tab.",
                 bg=self.c["surface"], fg=self.c["text_muted"],
                 font=Design.FONT_SMALL, wraplength=s(460),
                 justify="left").pack(anchor="w", padx=s(20), pady=(0, s(12)))

        row = tk.Frame(self.bt_frame, bg=self.c["surface"])
        row.pack(fill="x", padx=s(20))
        tk.Label(row, text="Port", bg=self.c["surface"],
                 fg=self.c["text_soft"], font=Design.FONT_BODY).pack(
                     side="left", padx=(0, s(10)))
        self.bt_ports = PortSelector(
            row, self.app, self._bt_port_selected,
            prefer=("bluetooth",), width=300)
        self.bt_ports.pack(side="left", padx=(0, s(8)))
        self.btn_refresh = RoundedButton(
            row, text="Refresh", command=self.refresh_ports,
            bg=self.c["card"], fg=self.c["text"], height=34, radius=8,
            padx=12)
        self.btn_refresh.pack(side="left")

        row2 = tk.Frame(self.bt_frame, bg=self.c["surface"])
        row2.pack(fill="x", padx=s(20), pady=(s(12), 0))
        tk.Label(row2, text="Baud rate", bg=self.c["surface"],
                 fg=self.c["text_soft"], font=Design.FONT_BODY).pack(side="left")
        self.entry_baud = self._entry(row2, width=10)
        self.entry_baud.insert(0, "115200")
        self.entry_baud.pack(side="left", padx=(s(10), 0))

        self.lbl_ports = tk.Label(self.bt_frame, text="", bg=self.c["surface"],
                                  fg=self.c["text_muted"],
                                  font=Design.FONT_SMALL, wraplength=s(460),
                                  justify="left")
        self.lbl_ports.pack(anchor="w", padx=s(20), pady=(s(8), 0), fill="x")

        self.btn_detect = RoundedButton(
            self.bt_frame, text="Auto-detect printer",
            command=self.detect_ports, bg=self.c["card"], fg=self.c["text"],
            icon="🔍", height=34, radius=8, padx=12)
        self.btn_detect.pack(anchor="w", padx=s(20), pady=(s(10), 0))

        self.btn_connect = RoundedButton(
            self.bt_frame, text="Connect Bluetooth",
            command=self.connect, bg=self.c["primary"], fg="#ffffff",
            icon="🔌", height=42, radius=8, padx=18)
        self.btn_connect.pack(anchor="w", padx=s(20), pady=(s(16), s(18)))

        # Wi-Fi panel
        self.wifi_frame = tk.Frame(body, bg=self.c["surface"])
        tk.Label(self.wifi_frame, text="Wi-Fi (TCP)", bg=self.c["surface"],
                 fg=self.c["text"], font=("Segoe UI", 12, "bold")).pack(
                     anchor="w", padx=s(20), pady=(s(18), s(2)))
        tk.Label(self.wifi_frame,
                 text="Join the ESP32 access point “3DPrinter-ESP32” "
                      "(password print12345), or use its router IP.",
                 bg=self.c["surface"], fg=self.c["text_muted"],
                 font=Design.FONT_SMALL, wraplength=s(460),
                 justify="left").pack(anchor="w", padx=s(20), pady=(0, s(12)))

        host_row = tk.Frame(self.wifi_frame, bg=self.c["surface"])
        host_row.pack(fill="x", padx=s(20))
        tk.Label(host_row, text="ESP32 IP", bg=self.c["surface"],
                 fg=self.c["text_soft"], font=Design.FONT_BODY).pack(side="left")
        self.entry_host = self._entry(host_row, width=18)
        self.entry_host.insert(0, "192.168.4.1")
        self.entry_host.pack(side="left", padx=(s(12), s(10)))
        tk.Label(host_row, text="Port", bg=self.c["surface"],
                 fg=self.c["text_soft"], font=Design.FONT_BODY).pack(side="left")
        self.entry_tcp_port = self._entry(host_row, width=7)
        self.entry_tcp_port.insert(0, "8888")
        self.entry_tcp_port.pack(side="left", padx=(s(8), 0))

        tk.Label(self.wifi_frame,
                 text="Access point IP is usually 192.168.4.1. In station mode "
                      "the IP is printed in the Arduino Serial Monitor.",
                 bg=self.c["surface"], fg=self.c["text_muted"],
                 font=Design.FONT_SMALL, wraplength=s(460),
                 justify="left").pack(anchor="w", padx=s(20), pady=(s(10), 0))

        self.btn_connect_wifi = RoundedButton(
            self.wifi_frame, text="Connect Wi-Fi",
            command=self.connect, bg=self.c["primary"], fg="#ffffff",
            icon="📶", height=42, radius=8, padx=18)
        self.btn_connect_wifi.pack(anchor="w", padx=s(20), pady=(s(16), s(18)))

        # USB cable panel
        self.usb_frame = tk.Frame(body, bg=self.c["surface"])
        tk.Label(self.usb_frame, text="USB Cable (CP2102)",
                 bg=self.c["surface"], fg=self.c["text"],
                 font=("Segoe UI", 12, "bold")).pack(
                     anchor="w", padx=s(20), pady=(s(18), s(2)))
        tk.Label(self.usb_frame,
                 text="Connect the ESP32 with a USB data cable and choose the "
                      "CP210x / USB serial port. Close Arduino Serial Monitor first.",
                 bg=self.c["surface"], fg=self.c["text_muted"],
                 font=Design.FONT_SMALL, wraplength=s(460),
                 justify="left").pack(anchor="w", padx=s(20), pady=(0, s(12)))

        usb_row = tk.Frame(self.usb_frame, bg=self.c["surface"])
        usb_row.pack(fill="x", padx=s(20))
        tk.Label(usb_row, text="Port", bg=self.c["surface"],
                 fg=self.c["text_soft"], font=Design.FONT_BODY).pack(
                     side="left", padx=(0, s(10)))
        self.usb_ports = PortSelector(
            usb_row, self.app, self._usb_port_selected,
            prefer=("cp210", "silicon labs", "ch340", "usb serial",
                    "usb-serial", "ftdi"), width=300)
        self.usb_ports.pack(side="left", padx=(0, s(8)))
        self.btn_usb_refresh = RoundedButton(
            usb_row, text="Refresh", command=self.refresh_ports,
            bg=self.c["card"], fg=self.c["text"], height=34, radius=8,
            padx=12)
        self.btn_usb_refresh.pack(side="left")

        usb_row2 = tk.Frame(self.usb_frame, bg=self.c["surface"])
        usb_row2.pack(fill="x", padx=s(20), pady=(s(12), 0))
        tk.Label(usb_row2, text="Baud rate", bg=self.c["surface"],
                 fg=self.c["text_soft"], font=Design.FONT_BODY).pack(side="left")
        self.entry_usb_baud = self._entry(usb_row2, width=10)
        self.entry_usb_baud.insert(0, "115200")
        self.entry_usb_baud.pack(side="left", padx=(s(10), 0))

        self.lbl_usb_ports = tk.Label(
            self.usb_frame, text="", bg=self.c["surface"],
            fg=self.c["text_muted"], font=Design.FONT_SMALL,
            wraplength=s(460), justify="left")
        self.lbl_usb_ports.pack(anchor="w", padx=s(20), pady=(s(8), 0),
                                fill="x")

        self.btn_connect_usb = RoundedButton(
            self.usb_frame, text="Connect USB",
            command=self.connect, bg=self.c["primary"], fg="#ffffff",
            icon="🔌", height=42, radius=8, padx=18)
        self.btn_connect_usb.pack(anchor="w", padx=s(20),
                                  pady=(s(16), s(18)))

        # Shared status
        status = tk.Frame(outer, bg=self.c["card"],
                          highlightbackground=self.c["border"],
                          highlightthickness=1, bd=0)
        status.pack(fill="x", pady=(s(14), s(10)))
        self.lbl_state = tk.Label(status, text="●  Disconnected",
                                  bg=self.c["card"], fg=self.c["danger"],
                                  font=("Segoe UI", 10, "bold"))
        self.lbl_state.pack(side="left", padx=s(14), pady=s(10))

        RoundedButton(outer, text="Close", command=self.close,
                      bg=self.c["card"], fg=self.c["text"], height=38,
                      radius=8, padx=22).pack(anchor="e")

        self._switch("bluetooth")

    def _switch(self, mode):
        self.mode = mode
        frames = {"bluetooth": self.bt_frame, "wifi": self.wifi_frame,
                  "usb": self.usb_frame}
        buttons = {"bluetooth": self.btn_bt, "wifi": self.btn_wifi,
                   "usb": self.btn_usb}
        for key, frame in frames.items():
            frame.pack_forget()
        frames[mode].pack(fill="both", expand=True)
        for key, btn in buttons.items():
            if key == mode:
                btn.configure(bg=self.c["primary"], fg="#ffffff",
                              outline=self.c["primary"],
                              hover_bg=self.c["primary_hover"])
            else:
                btn.configure(bg=self.c["surface"], fg=self.c["text_soft"],
                              outline=self.c["border_light"],
                              hover_bg=self.c["card"])

    def refresh_ports(self):
        details = self.app.connection.list_port_details()
        self.bt_ports.set_ports(details)
        self.usb_ports.set_ports(details)

    def _bt_port_selected(self, device, desc):
        low = (desc or "").lower()
        if not device:
            self.lbl_ports.configure(
                text="No serial ports. Pair “3D_Printer_ESP32” in Windows, "
                     "then refresh.", fg=self.c["text_muted"])
        elif any(k in low for k in ("cp210", "silicon labs", "ch340",
                                    "ftdi", "usb serial", "usb-serial")):
            self.lbl_ports.configure(
                text=f"{device} is the USB flashing port. Use the Bluetooth "
                     "SPP port for Bluetooth, or switch to the USB tab.",
                fg=self.c["warning"])
        elif "bluetooth" in low:
            self.lbl_ports.configure(
                text=f"{device} looks like the Bluetooth SPP port.",
                fg=self.c["success"])
        else:
            self.lbl_ports.configure(
                text=f"{device} selected. For Bluetooth use the SPP port.",
                fg=self.c["text_muted"])

    def _usb_port_selected(self, device, desc):
        low = (desc or "").lower()
        if not device:
            self.lbl_usb_ports.configure(
                text="No serial ports. Plug in the ESP32 with a USB data "
                     "cable, then refresh.", fg=self.c["text_muted"])
        elif "bluetooth" in low:
            self.lbl_usb_ports.configure(
                text=f"{device} is a Bluetooth SPP port. For USB pick the "
                     "CP210x / USB serial port.", fg=self.c["warning"])
        elif any(k in low for k in ("cp210", "silicon labs", "ch340",
                                    "ftdi", "usb serial", "usb-serial")):
            self.lbl_usb_ports.configure(
                text=f"{device} looks like the USB serial port. Close "
                     "Arduino Serial Monitor before connecting.",
                fg=self.c["success"])
        else:
            self.lbl_usb_ports.configure(
                text=f"{device} selected. If it fails, pick CP210x.",
                fg=self.c["text_muted"])

    def detect_ports(self):
        if self.app.connection.is_connected():
            return
        self.btn_detect.set_disabled(True)
        self.btn_connect.set_disabled(True)
        self.lbl_ports.configure(
            text="Scanning serial/Bluetooth ports for the ESP32...",
            fg=self.c["warning"])

        def work():
            try:
                found = self.app.connection.find_printer_ports(
                    bluetooth_only=True)
            except Exception:
                found = []
            self.app.ui_queue.append(("bt_found", found))

        threading.Thread(target=work, daemon=True).start()

    def on_ports_found(self, found):
        self.btn_detect.set_disabled(False)
        self.btn_connect.set_disabled(False)
        if not found:
            self.lbl_ports.configure(
                text="No ESP32 answered. Pair it, create an Outgoing SPP "
                     "port, then retry. PIN: 1234.", fg=self.c["danger"])
            return
        device, desc = found[0]
        if not self.bt_ports.select_device(device):
            self.refresh_ports()
            self.bt_ports.select_device(device)
        self.lbl_ports.configure(
            text=f"ESP32 found on {device}. Click Connect Bluetooth.",
            fg=self.c["success"])

    def connect(self):
        if self.app.connection.is_connected():
            self.app._disconnect()
            return
        if self.mode == "bluetooth":
            port = self.bt_ports.selected_device
            if not port:
                self.lbl_state.configure(text="●  Select a COM port",
                                         fg=self.c["danger"])
                return
            try:
                baud = int(self.entry_baud.get().strip())
            except ValueError:
                self.lbl_state.configure(text="●  Invalid baud rate",
                                         fg=self.c["danger"])
                return
            self.set_busy(True)
            self.app.connect_bluetooth(port, baud)
        elif self.mode == "usb":
            port = self.usb_ports.selected_device
            if not port:
                self.lbl_state.configure(text="●  Select the USB port",
                                         fg=self.c["danger"])
                return
            try:
                baud = int(self.entry_usb_baud.get().strip())
            except ValueError:
                self.lbl_state.configure(text="●  Invalid baud rate",
                                         fg=self.c["danger"])
                return
            self.set_busy(True)
            self.app.connect_usb(port, baud)
        else:
            host = self.entry_host.get().strip()
            try:
                port = int(self.entry_tcp_port.get().strip())
            except ValueError:
                self.lbl_state.configure(text="●  Invalid TCP port",
                                         fg=self.c["danger"])
                return
            self.set_busy(True)
            self.app.connect_wifi(host, port)

    def set_busy(self, busy):
        for btn in (self.btn_connect, self.btn_connect_wifi,
                    self.btn_connect_usb):
            btn.set_disabled(busy)
        if busy:
            self.lbl_state.configure(text="●  Connecting...",
                                     fg=self.c["warning"])

    def sync_status(self):
        conn = self.app.connection
        if conn.is_connected():
            transport = {"bluetooth": "Bluetooth", "wifi": "Wi-Fi",
                         "usb": "USB"}.get(conn.transport, conn.transport)
            self.lbl_state.configure(
                text=f"●  Connected · {transport} · {conn.port}",
                fg=self.c["success"])
            for btn in (self.btn_connect, self.btn_connect_wifi,
                        self.btn_connect_usb):
                btn.configure(text="Disconnect", bg=self.c["danger"])
        else:
            self.lbl_state.configure(text="●  Disconnected",
                                     fg=self.c["danger"])
            self.btn_connect.configure(text="Connect Bluetooth",
                                       bg=self.c["primary"])
            self.btn_connect_wifi.configure(text="Connect Wi-Fi",
                                            bg=self.c["primary"])
            self.btn_connect_usb.configure(text="Connect USB",
                                           bg=self.c["primary"])
        self.set_busy(False)

    def on_result(self, success, message):
        self.set_busy(False)
        if success:
            self.sync_status()
        else:
            self.lbl_state.configure(text=f"●  {message}",
                                     fg=self.c["danger"])

    def close(self):
        try:
            self.app.connection_window = None
            self.destroy()
        except Exception:
            pass


# ======================================================================
# Spinner
# ======================================================================
class Spinner(tk.Canvas):
    def __init__(self, parent, size=20, color="#3b82f6", bg="#111a2e"):
        size = s(size)
        super().__init__(parent, width=size, height=size,
                         highlightthickness=0, bd=0, bg=bg)
        self.size = size
        self.color = color
        self.bg = bg
        self.angle = 0
        self._running = False
        self._after_id = None

    def start(self):
        self._running = True
        self._spin()

    def stop(self):
        self._running = False
        if self._after_id:
            self.after_cancel(self._after_id)
        self.delete("all")

    def _spin(self):
        if not self._running:
            return
        self.delete("all")
        cx = cy = self.size // 2
        r = self.size // 2 - 2
        for i in range(8):
            a1 = self.angle + i * 45
            alpha = (8 - i) / 8
            col = Design.lighten(self.color, int(120 * alpha))
            self.create_arc(cx - r, cy - r, cx + r, cy + r,
                            start=a1, extent=25, outline=col,
                            width=2, style="arc")
        self.angle = (self.angle + 15) % 360
        self._after_id = self.after(30, self._spin)


# ======================================================================
# Window control button — flat, minimal, hand-drawn glyphs
# ======================================================================
class WindowButton(tk.Canvas):
    def __init__(self, parent, kind, command, bg, hover_bg, icon_color,
                 hover_icon=None, hover_radius=8, width=46, height=32):
        super().__init__(parent, width=s(width), height=s(height),
                         bg=bg, bd=0, highlightthickness=0)
        self._kind = kind            # "min" | "max" | "close"
        self._command = command
        self._bg = bg
        self._hover_bg = hover_bg
        self._icon = icon_color
        self._hover_icon = hover_icon or icon_color
        self._radius = s(hover_radius)
        self._maximized = False
        self._over = False
        try:
            tk.Canvas.configure(self, cursor="hand2")
        except Exception:
            pass
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", lambda e: self._command())
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 2 or h < 2:
            return
        bg = self._hover_bg if self._over else self._bg
        fg = self._hover_icon if self._over else self._icon
        round_rect(self, 1, 1, w - 1, h - 1, self._radius, fill=bg, outline=bg)
        cx, cy = w / 2, h / 2
        line = max(1, int(round(1.55 * Design.SCALE)))
        icon = s(5)
        if self._kind == "min":
            self.create_line(cx - icon, cy, cx + icon, cy,
                             fill=fg, width=line, capstyle=tk.ROUND)
        elif self._kind == "max":
            if self._maximized:
                off = s(2)
                self._square(cx - icon - off, cy - icon - off,
                             cx + icon - off - s(2), cy + icon - off - s(2),
                             fg, line)
            self._square(cx - icon + s(2), cy - icon + s(2),
                         cx + icon, cy + icon, fg, line)
        else:  # close
            self.create_line(cx - icon, cy - icon, cx + icon, cy + icon,
                             fill=fg, width=line, capstyle=tk.ROUND)
            self.create_line(cx + icon, cy - icon, cx - icon, cy + icon,
                             fill=fg, width=line, capstyle=tk.ROUND)

    def _square(self, x1, y1, x2, y2, color, line):
        round_rect(self, x1, y1, x2, y2, s(2), fill="",
                   outline=color, width=line)

    def set_maximized(self, maximized):
        self._maximized = maximized
        self._draw()

    def _enter(self, e):
        self._over = True
        self._draw()

    def _leave(self, e):
        self._over = False
        self._draw()

    def configure(self, **kwargs):
        if "bg" in kwargs:
            self._bg = kwargs.pop("bg")
            if "hover_bg" not in kwargs:
                self._hover_bg = (
                    Design.darken(self._bg, 12) if Design.is_light(self._bg)
                    else Design.lighten(self._bg, 16))
        if "hover_bg" in kwargs:
            self._hover_bg = kwargs.pop("hover_bg")
        if "fg" in kwargs:
            self._icon = kwargs.pop("fg")
            self._hover_icon = self._icon
        if "hover_fg" in kwargs:
            self._hover_icon = kwargs.pop("hover_fg")
        tk.Canvas.configure(self, **kwargs)
        self._draw()


# ======================================================================
# Custom smooth 3D Mesh Viewer (software-rendered with PIL)
# ======================================================================
class MeshViewer(tk.Frame):
    """Fast, smooth, solid-shaded STL viewer.

    - Drag (left mouse) to orbit
    - Scroll wheel to zoom
    - Right-drag to pan
    - Double-click to reset
    Supersampled anti-aliasing + painter's algorithm + Lambert shading.
    Low-detail while interacting, high-detail when idle.
    """

    DRAG_TRIS = 8000
    HQ_TRIS = 400000  # keep full detail up to this count; above it simplify
    SS = 2  # supersampling factor
    SS_MAX_TRIS = 30000  # above this, render at 1x to stay responsive
    PROGRESSIVE_MIN = 30000  # draw bigger idle meshes in timed chunks

    def __init__(self, parent, bg="#ffffff", accent=(44, 160, 122),
                 bg_bottom=None):
        super().__init__(parent, bg=bg)
        self.bg_hex = bg
        self.bg_rgb = np.array(hex_to_rgb(bg), dtype=np.float32)
        self.bg_bottom = np.array(
            hex_to_rgb(bg_bottom) if bg_bottom else hex_to_rgb(bg),
            dtype=np.float32)
        self.is_light = Design.is_light(bg)
        if bg_bottom is None and not self.is_light:
            self.bg_bottom = self.bg_rgb * 0.55
        elif bg_bottom is None:
            self.bg_bottom = self.bg_rgb * 0.9
        self.accent = np.array(accent, dtype=np.float32)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)

        self._photo = None
        self._img_id = None
        self._bg_cache = None
        self._bg_cache_key = None

        self.tris = None       # centered full mesh (N,3,3)
        self.drag = None       # decimated for interaction
        self.hq = None         # decimated for idle
        self.drag_n = None     # cached face normals for drag set
        self.hq_n = None       # cached face normals for idle set
        self.center = np.zeros(3, dtype=np.float32)
        self.radius = 1.0

        self.rot = self._default_rot()
        self.zoom = 1.0
        self.pan = [0.0, 0.0]
        self.wireframe = False
        self.spin = False

        self._drag_mode = None
        self._px = self._py = 0
        self._interacting = False
        self._spin_job = None
        self._render_job = None
        self._prog = None
        self._prog_job = None
        self._want_hq = True
        self._empty = True

        # GPU renderer state (moderngl). Falls back to PIL if unavailable.
        self._gpu = None
        self._gpu_ok = False
        self._gpu_size = None
        self._gpu_vao = None
        self._gpu_vbo = None

        light = np.array([-0.35, -0.55, 0.76], dtype=np.float32)
        self.light = light / np.linalg.norm(light)
        if self.is_light:
            self.rim = np.clip(self.accent + 95, 0, 255).astype(np.float32)
        else:
            self.rim = np.array([150, 200, 255], dtype=np.float32)

        c = self.canvas
        c.bind("<Configure>", self._on_configure)
        c.bind("<ButtonPress-1>", self._on_press)
        c.bind("<B1-Motion>", self._on_drag)
        c.bind("<ButtonRelease-1>", self._on_release)
        c.bind("<ButtonPress-3>", self._on_rpress)
        c.bind("<B3-Motion>", self._on_rdrag)
        c.bind("<ButtonRelease-3>", self._on_rrelease)
        c.bind("<MouseWheel>", self._on_wheel)
        c.bind("<Double-Button-1>", lambda e: self.reset())
        self.bind("<Destroy>", self._on_destroy)

        self._try_init_gpu()

    def _on_destroy(self, event):
        if event.widget is not self:
            return
        self._cancel_progressive()
        try:
            self._gpu_release_mesh()
            if self._gpu:
                self._gpu["ctx"].release()
        except Exception:
            pass
        self._gpu = None
        self._gpu_ok = False

    # ---------------- public API ----------------
    def load_vectors(self, vectors):
        arr = np.asarray(vectors, dtype=np.float32)
        if arr.ndim != 3 or arr.shape[1] != 3 or len(arr) == 0:
            self.clear()
            return
        pts = arr.reshape(-1, 3)
        # Bounding-box centre frames every model evenly, even when triangle
        # density is uneven (a flat relief with a dense front face).
        self.center = (pts.min(axis=0) + pts.max(axis=0)) * 0.5
        centered = arr - self.center
        r = np.sqrt((centered.reshape(-1, 3) ** 2).sum(axis=1)).max()
        self.radius = float(r) if r > 1e-6 else 1.0
        self.tris = centered

        # The GPU path renders the full mesh every frame, so no decimation is
        # needed. The PIL fallback decimates with vertex clustering, which
        # keeps dense models solid instead of turning them into speckle.
        if self._gpu_ok and self._gpu_upload(centered):
            self.hq = self.drag = None
            self.hq_n = self.drag_n = None
        else:
            target_hq = (250000 if len(centered) > 1000000
                         else self.HQ_TRIS)
            self.hq = self._simplify(centered, target_hq)
            self.drag = self._simplify(self.hq, self.DRAG_TRIS)
            self.drag_n = self._face_normals(self.drag)
            self.hq_n = self._face_normals(self.hq)

        self._empty = False
        self._reset_view()
        self._schedule_render(hq=True)

    def clear(self):
        self.tris = self.drag = self.hq = None
        self.drag_n = self.hq_n = None
        self._gpu_release_mesh()
        self._empty = True
        self._schedule_render(hq=True)

    def reset(self):
        self._reset_view()
        self._schedule_render(hq=True)

    def set_accent(self, rgb):
        self.accent = np.array(rgb, dtype=np.float32)
        self.rim = (self.accent
                    + (255.0 - self.accent) * 0.55).clip(0, 255)
        if self._gpu:
            try:
                prog = self._gpu["prog"]
                prog["u_accent"].write(
                    (self.accent / 255.0).astype("f4").tobytes())
                prog["u_rim"].write(
                    (self.rim / 255.0).astype("f4").tobytes())
            except Exception:
                pass
        self._schedule_render(hq=True)

    def zoom_in(self):
        self.zoom = min(6.0, self.zoom * 1.2)
        self._schedule_render(hq=not self._interacting)

    def zoom_out(self):
        self.zoom = max(0.25, self.zoom / 1.2)
        self._schedule_render(hq=not self._interacting)

    def center_view(self):
        self.pan = [0.0, 0.0]
        self._schedule_render(hq=True)

    def toggle_wireframe(self):
        self.wireframe = not self.wireframe
        self._schedule_render(hq=True)
        return self.wireframe

    def toggle_spin(self):
        self.spin = not self.spin
        if self.spin:
            self._spin_tick()
        elif self._spin_job:
            self.after_cancel(self._spin_job)
            self._spin_job = None
        return self.spin

    # ---------------- internal ----------------
    @staticmethod
    def _even_indices(n, k):
        if k >= n:
            return np.arange(n)
        return np.unique(np.linspace(0, n - 1, k).astype(np.int64))

    @staticmethod
    def _face_normals(tris):
        if tris is None or len(tris) == 0:
            return None
        e1 = tris[:, 1] - tris[:, 0]
        e2 = tris[:, 2] - tris[:, 0]
        n = np.cross(e1, e2)
        lengths = np.sqrt((n ** 2).sum(axis=1))
        lengths[lengths < 1e-12] = 1e-12
        return (n / lengths[:, None]).astype(np.float32)

    @staticmethod
    def _simplify(tris, target):
        """Vertex-clustering decimation that keeps the surface closed.

        Vertices snap to a spatial grid, degenerate and duplicate faces are
        dropped, and each surviving face uses the average position of its
        original vertices. Unlike random triangle sampling this keeps large
        models solid instead of turning them into sparse speckle.
        """
        n = len(tris)
        if n <= target:
            return np.ascontiguousarray(tris, dtype=np.float32)

        pts = np.ascontiguousarray(tris.reshape(-1, 3), dtype=np.float32)
        lo = pts.min(axis=0)
        hi = pts.max(axis=0)
        ext = np.maximum(hi - lo, 1e-6)
        R = max(2, int(round(math.sqrt(max(target, 2) / 3.0))))

        uniq = inv = tv = None
        for _ in range(5):
            cell = ext / float(R)
            q = np.floor((pts - lo) / cell).astype(np.int32)
            np.clip(q, 0, R - 1, out=q)
            key = ((q[:, 0] * R + q[:, 1]) * R + q[:, 2]).astype(np.int32)
            uniq, inv = np.unique(key, return_inverse=True)
            inv = inv.astype(np.int32, copy=False)
            corner = inv.reshape(-1, 3)
            good = ((corner[:, 0] != corner[:, 1]) &
                    (corner[:, 1] != corner[:, 2]) &
                    (corner[:, 0] != corner[:, 2]))
            if not good.any():
                R *= 2
                continue
            tv = corner[good]
            c = len(uniq)
            s = np.sort(tv, axis=1).astype(np.int64)
            if c < 2_000_000:
                keys = s[:, 0] + s[:, 1] * c + s[:, 2] * c * c
                ukeys = np.unique(keys)
                a = ukeys // (c * c)
                b = (ukeys // c) % c
                d = ukeys % c
                tv = np.stack([a, b, d], axis=1)
            else:
                tv = np.unique(s, axis=0)
            count = len(tv)
            if 0.8 * target <= count <= 1.25 * target:
                break
            factor = math.sqrt(target / max(count, 1))
            factor = max(0.65, min(1.45, factor))
            R = max(2, int(round(R * factor)))

        if tv is None or len(tv) == 0:
            return np.ascontiguousarray(tris[:target], dtype=np.float32)

        cnt = np.bincount(inv, minlength=len(uniq)).astype(np.float32)
        reps = np.empty((len(uniq), 3), dtype=np.float64)
        for axis in range(3):
            reps[:, axis] = np.bincount(inv, weights=pts[:, axis],
                                        minlength=len(uniq))
        reps /= np.maximum(cnt, 1.0)[:, None]
        return reps[tv].astype(np.float32)

    def _reset_view(self):
        self.rot = self._default_rot()
        self.zoom = 1.0
        self.pan = [0.0, 0.0]

    @staticmethod
    def _rot_x(degrees):
        a = math.radians(degrees)
        c, s = math.cos(a), math.sin(a)
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]],
                        dtype=np.float32)

    @staticmethod
    def _rot_y(degrees):
        a = math.radians(degrees)
        c, s = math.cos(a), math.sin(a)
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]],
                        dtype=np.float32)

    @classmethod
    def _default_rot(cls):
        return (cls._rot_x(24.0) @ cls._rot_y(-38.0)).astype(np.float32)

    def _rotation(self):
        return self.rot

    def _on_configure(self, event):
        if event.width > 4 and event.height > 4:
            self._cancel_progressive()
            self._schedule_render(hq=not self._interacting)

    def _on_press(self, event):
        if event.num == 3:
            return
        self._cancel_progressive()
        self._drag_mode = "orbit"
        self._px, self._py = event.x, event.y

    def _on_drag(self, event):
        if self._drag_mode != "orbit":
            return
        dx = event.x - self._px
        dy = event.y - self._py
        self._px, self._py = event.x, event.y
        # Trackball-style: compose screen-space rotations so the model can
        # tumble freely through 360 degrees in every direction.
        delta = (self._rot_x(dy * 0.4) @ self._rot_y(dx * 0.45))
        self.rot = (delta @ self.rot).astype(np.float32)
        self._interacting = True
        self._schedule_render(hq=False)

    def _on_release(self, event):
        self._drag_mode = None
        self._interacting = False
        self._schedule_render(hq=True)

    def _on_rpress(self, event):
        self._drag_mode = "pan"
        self._px, self._py = event.x, event.y

    def _on_rdrag(self, event):
        if self._drag_mode != "pan":
            return
        dx = event.x - self._px
        dy = event.y - self._py
        self._px, self._py = event.x, event.y
        self.pan[0] += dx
        self.pan[1] += dy
        self._interacting = True
        self._schedule_render(hq=False)

    def _on_rrelease(self, event):
        self._drag_mode = None
        self._interacting = False
        self._schedule_render(hq=True)

    def _on_wheel(self, event):
        factor = 1.1 if event.delta > 0 else 1 / 1.1
        self.zoom = max(0.25, min(6.0, self.zoom * factor))
        self._schedule_render(hq=not self._interacting)

    def _spin_tick(self):
        if not self.spin:
            self._spin_job = None
            return
        if not self._interacting:
            self.rot = (self._rot_y(1.4) @ self.rot).astype(np.float32)
            self._schedule_render(hq=False)
        self._spin_job = self.after(40, self._spin_tick)

    def _schedule_render(self, hq):
        self._want_hq = hq
        if self._render_job is not None:
            return
        self._render_job = self.after(1, self._do_render)

    def _do_render(self):
        self._render_job = None
        try:
            self._render(self._want_hq)
        except Exception:
            pass

    def _background(self, w, h):
        key = (w, h)
        if self._bg_cache_key == key and self._bg_cache is not None:
            return self._bg_cache
        top = self.bg_rgb
        bottom = self.bg_bottom
        t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
        grad = (top[None, None, :] * (1 - t) + bottom[None, None, :] * t)
        arr = np.repeat(grad, w, axis=1).astype(np.uint8)
        self._bg_cache = Image.fromarray(arr, "RGB")
        self._bg_cache_key = key
        return self._bg_cache

    def _font(self, size):
        for name in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
            try:
                return ImageFont.truetype(name, size)
            except Exception:
                continue
        return ImageFont.load_default()

    def _try_init_gpu(self):
        if not MODERNGL_AVAILABLE:
            return
        try:
            ctx = moderngl.create_standalone_context()
            model = ctx.program(
                vertex_shader="""
                #version 330
                in vec3 in_pos;
                uniform mat4 u_mvp;
                uniform mat4 u_rot;
                out vec3 v_view;
                void main() {
                    v_view = (u_rot * vec4(in_pos, 1.0)).xyz;
                    gl_Position = u_mvp * vec4(in_pos, 1.0);
                }
                """,
                fragment_shader="""
                #version 330
                in vec3 v_view;
                uniform vec3 u_light;
                uniform vec3 u_accent;
                uniform vec3 u_rim;
                out vec4 f_color;
                void main() {
                    vec3 n = normalize(cross(dFdx(v_view), dFdy(v_view)));
                    float diff = abs(dot(n, u_light));
                    vec3 h = normalize(u_light + vec3(0.0, 0.0, 1.0));
                    float spec = pow(abs(dot(n, h)), 26.0);
                    float fres = pow(1.0 - abs(n.z), 2.0);
                    vec3 col = u_accent * (0.28 + 0.72 * pow(diff, 0.9))
                             + u_rim * (0.10 * fres)
                             + vec3(0.42 * spec);
                    f_color = vec4(clamp(col, 0.0, 1.0), 1.0);
                }
                """)
            bg = ctx.program(
                vertex_shader="""
                #version 330
                out vec2 v_uv;
                void main() {
                    vec2 p = vec2(float((gl_VertexID << 1) & 2),
                                  float(gl_VertexID & 2));
                    v_uv = p;
                    gl_Position = vec4(p * 2.0 - 1.0, 1.0, 1.0);
                }
                """,
                fragment_shader="""
                #version 330
                in vec2 v_uv;
                uniform vec3 u_top;
                uniform vec3 u_bottom;
                out vec4 f_color;
                void main() {
                    f_color = vec4(mix(u_top, u_bottom, v_uv.y), 1.0);
                }
                """)
            light = np.array([-0.35, 0.55, 0.76], dtype="f4")
            light /= np.linalg.norm(light)
            model["u_light"].write(light.tobytes())
            model["u_accent"].write(
                (self.accent / 255.0).astype("f4").tobytes())
            model["u_rim"].write((self.rim / 255.0).astype("f4").tobytes())
            bg["u_top"].write((self.bg_rgb / 255.0).astype("f4").tobytes())
            bg["u_bottom"].write((self.bg_bottom / 255.0).astype("f4").tobytes())
            self._gpu = {
                "ctx": ctx, "prog": model, "bg": bg,
                "bg_vao": ctx.vertex_array(bg, []),
                "msaa": False, "size": None,
            }
            self._gpu_ok = True
        except Exception:
            self._gpu = None
            self._gpu_ok = False

    def _gpu_release_mesh(self):
        g = self._gpu
        if not g:
            return
        try:
            if self._gpu_vao is not None:
                self._gpu_vao.release()
            if self._gpu_vbo is not None:
                self._gpu_vbo.release()
        except Exception:
            pass
        self._gpu_vao = None
        self._gpu_vbo = None

    def _gpu_upload(self, tris):
        g = self._gpu
        if not g:
            return False
        try:
            self._gpu_release_mesh()
            pos = np.ascontiguousarray(tris.reshape(-1, 3),
                                       dtype=np.float32)
            self._gpu_vbo = g["ctx"].buffer(pos.tobytes())
            self._gpu_vao = g["ctx"].vertex_array(
                g["prog"], [(self._gpu_vbo, "3f", "in_pos")])
            return True
        except Exception:
            self._gpu_ok = False
            return False

    def _gpu_ensure_target(self, w, h):
        g = self._gpu
        ctx = g["ctx"]
        if g["size"] == (w, h):
            return
        for key in ("msaa_color", "msaa_depth", "msaa_fbo",
                    "resolve_tex", "resolve_fbo"):
            obj = g.pop(key, None)
            if obj is not None:
                try:
                    obj.release()
                except Exception:
                    pass
        g["size"] = (w, h)
        g["resolve_tex"] = ctx.texture((w, h), 3)
        g["resolve_fbo"] = ctx.framebuffer([g["resolve_tex"]])
        g["msaa"] = False
        try:
            color = ctx.renderbuffer((w, h), 3, samples=4)
            depth = ctx.depth_renderbuffer((w, h), samples=4)
            g["msaa_color"] = color
            g["msaa_depth"] = depth
            g["msaa_fbo"] = ctx.framebuffer([color], depth)
            g["msaa"] = True
        except Exception:
            g["msaa"] = False

    def _ensure_fallback_lod(self):
        if self.hq is not None or self.tris is None:
            return
        self.hq = self._simplify(self.tris, min(len(self.tris), 180000))
        self.drag = self._simplify(self.hq, self.DRAG_TRIS)
        self.hq_n = self._face_normals(self.hq)
        self.drag_n = self._face_normals(self.drag)

    def _render_gpu(self, w, h):
        g = self._gpu
        if not g or self._gpu_vao is None:
            return False
        ctx = g["ctx"]
        prog = g["prog"]
        self._gpu_ensure_target(w, h)

        R = self._rotation()
        px_scale = (min(w, h) / (2.0 * self.radius)) * self.zoom * 0.92
        sx, sy = 2.0 * px_scale / w, 2.0 * px_scale / h
        M = np.zeros((4, 4), dtype="f4")
        M[0, :3] = sx * R[0, :]
        M[1, :3] = -sy * R[1, :]
        M[2, :3] = -R[2, :] / (2.0 * self.radius)
        M[0, 3] = 2.0 * self.pan[0] / w
        M[1, 3] = -2.0 * self.pan[1] / h
        M[3, 3] = 1.0
        prog["u_mvp"].write(M.T.tobytes())
        R4 = np.eye(4, dtype="f4")
        R4[:3, :3] = R
        prog["u_rot"].write(R4.T.tobytes())

        try:
            ctx.wireframe = False
            target = g["msaa_fbo"] if g["msaa"] else g["resolve_fbo"]
            target.use()
            ctx.clear(0, 0, 0, 0, depth=1.0)
            ctx.disable(moderngl.DEPTH_TEST)
            g["bg_vao"].render(vertices=3)
            ctx.enable(moderngl.DEPTH_TEST)
            ctx.disable(moderngl.CULL_FACE)
            self._gpu_vao.render()
            if g["msaa"]:
                ctx.copy_framebuffer(g["resolve_fbo"], g["msaa_fbo"])
            data = g["resolve_fbo"].read(components=3, alignment=1)
        finally:
            try:
                ctx.wireframe = False
            except Exception:
                pass

        img = Image.frombytes("RGB", (w, h), data)
        img = img.transpose(Image.FLIP_TOP_BOTTOM)
        self._apply_image(img, 1, w, h)
        return True

    def _cancel_progressive(self):
        if self._prog_job is not None:
            try:
                self.after_cancel(self._prog_job)
            except Exception:
                pass
        self._prog_job = None
        self._prog = None

    def _render(self, hq):
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        if w < 4 or h < 4:
            return

        self._cancel_progressive()

        # GPU path: full mesh, MSAA, every frame. Fast enough for spin/drag.
        # Wireframe uses the software renderer with a light mesh; drawing
        # hundreds of thousands of edges is both slow and unreadable.
        if (not self._empty and self.tris is not None and self._gpu_ok
                and not self.wireframe):
            try:
                if self._render_gpu(w, h):
                    return
            except Exception:
                self._gpu_ok = False
                try:
                    self._gpu_release_mesh()
                except Exception:
                    pass
                self._ensure_fallback_lod()

        # Software fallback. Interaction frames render at 1x for speed; idle
        # frames supersample only when the mesh is light enough.
        if self._empty or self.tris is None:
            tris = normals = None
            S = self.SS
        else:
            self._ensure_fallback_lod()
            if self.wireframe:
                tris, normals, S = self.drag, self.drag_n, 1
            else:
                tris = self.hq if hq else self.drag
                normals = self.hq_n if hq else self.drag_n
                S = self.SS if (hq and len(tris) <= self.SS_MAX_TRIS) else 1

        # Dense idle meshes are drawn in chunks so the UI keeps responding
        # while a high-detail frame is refined.
        if (tris is not None and hq and not self._interacting
                and len(tris) > self.PROGRESSIVE_MIN):
            self._start_progressive(tris, normals, w, h, S)
            return

        W, H = w * S, h * S
        img = self._background(W, H).copy()
        draw = ImageDraw.Draw(img)

        if tris is None:
            self._draw_empty(draw, W, H, S)
        else:
            self._draw_mesh(draw, tris, normals, W, H, S)
        self._apply_image(img, S, w, h)

    def _apply_image(self, img, S, w, h):
        if S > 1:
            try:
                final = img.resize((w, h), Image.LANCZOS)
            except Exception:
                final = img
        else:
            final = img
        reuse = (self._photo is not None
                 and self._photo.width() == final.width
                 and self._photo.height() == final.height)
        if reuse:
            try:
                self._photo.paste(final)
            except Exception:
                reuse = False
        if not reuse:
            self._photo = ImageTk.PhotoImage(final)
            if self._img_id is None:
                self._img_id = self.canvas.create_image(
                    0, 0, anchor="nw", image=self._photo)
            else:
                self.canvas.itemconfigure(self._img_id, image=self._photo)
        self.canvas.coords(self._img_id, 0, 0)

    def _start_progressive(self, tris, normals, w, h, S):
        W, H = w * S, h * S
        img = self._background(W, H).copy()
        draw = ImageDraw.Draw(img)
        prep = self._mesh_prep(tris, normals, W, H, S)
        order = prep["order"]
        if len(order) == 0:
            self._apply_image(img, S, w, h)
            return
        chunk = max(1500, int(math.ceil(len(order) / 20.0)))
        self._prog = {
            "img": img, "draw": draw, "prep": prep, "order": order,
            "i": 0, "chunk": chunk, "w": w, "h": h, "S": S, "ticks": 0,
        }
        self._prog_job = self.after(1, self._prog_tick)

    def _prog_tick(self):
        p = self._prog
        if not p:
            self._prog_job = None
            return
        i = p["i"]
        end = min(len(p["order"]), i + p["chunk"])
        self._draw_range(p["draw"], p["prep"], p["order"], i, end)
        p["i"] = end
        p["ticks"] += 1
        if end < len(p["order"]):
            if p["ticks"] % 3 == 0:
                self._apply_image(p["img"], p["S"], p["w"], p["h"])
            self._prog_job = self.after(1, self._prog_tick)
        else:
            self._apply_image(p["img"], p["S"], p["w"], p["h"])
            self._prog = None
            self._prog_job = None

    def _draw_empty(self, draw, W, H, S):
        cx, cy = W / 2, H / 2
        size = min(W, H) * 0.22
        # wireframe cube
        r = [-1, 1]
        corners = [(x, y, z) for x in r for y in r for z in r]
        R = self._rotation()
        proj = {}
        for i, p in enumerate(corners):
            q = R @ np.array(p, dtype=np.float32)
            proj[i] = (cx + q[0] * size, cy - q[1] * size)
        if self.is_light:
            edge_rgb = (self.bg_rgb - 115).clip(0, 255)
            text_rgb = (self.bg_rgb - 150).clip(0, 255)
            hint_rgb = (self.bg_rgb - 115).clip(0, 255)
        else:
            edge_rgb = (self.bg_rgb * 1.9).clip(0, 255)
            text_rgb = (self.bg_rgb * 2.1).clip(0, 255)
            hint_rgb = (self.bg_rgb * 1.5).clip(0, 255)
        edge_color = tuple(int(c) for c in edge_rgb)
        for i in range(8):
            for j in range(i + 1, 8):
                if sum(a != b for a, b in zip(corners[i], corners[j])) == 1:
                    draw.line([proj[i], proj[j]], fill=edge_color, width=2 * S)
        font = self._font(max(10, int(15 * S * Design.SCALE)))
        text = "Print Volume"
        tw = draw.textlength(text, font=font)
        draw.text((cx - tw / 2, cy + size * 1.5), text,
                  font=font, fill=tuple(int(c) for c in text_rgb))
        font2 = self._font(max(9, int(10 * S * Design.SCALE)))
        hint = "Drag to orbit  ·  Scroll to zoom  ·  Right-drag to pan"
        hw = draw.textlength(hint, font=font2)
        draw.text((cx - hw / 2, H - 40 * S), hint,
                  font=font2, fill=tuple(int(c) for c in hint_rgb))

    def _mesh_prep(self, tris, normals, W, H, S):
        R = self._rotation()
        V = tris @ R.T  # (N,3,3) in view space

        # Rotate the light into model space: dot(R*n, light) == dot(n, R^T*light)
        if normals is not None:
            light_local = (R.T @ self.light).astype(np.float32)
            diffuse = np.abs(normals @ light_local)
            # Blinn-Phong highlight: makes fine surface detail readable.
            view_local = (R.T @ np.array([0.0, 0.0, 1.0],
                                         dtype=np.float32))
            half_v = light_local + view_local
            half_v /= max(1e-6, float(np.linalg.norm(half_v)))
            specular = np.abs(normals @ half_v) ** 26
        else:
            diffuse = np.abs(V[:, :, 2])
            specular = np.zeros(len(V), dtype=np.float32)

        # Soft key light + ambient + fresnel rim + gloss.
        intensity = 0.28 + 0.72 * np.power(np.clip(diffuse, 0.0, 1.0), 0.9)
        if normals is not None:
            view_z = np.abs(normals @ R[2].astype(np.float32))
            fresnel = (1.0 - view_z) ** 2
            rim_amt = (0.10 * fresnel)[:, None]
            spec_amt = (0.42 * specular)[:, None]
        else:
            rim_amt = 0.0
            spec_amt = 0.0

        depth = V[:, :, 2].mean(axis=1)
        order = np.argsort(depth)

        scale = (min(W, H) / (2.0 * self.radius)) * self.zoom * 0.92
        cx = W / 2 + self.pan[0] * S
        cy = H / 2 + self.pan[1] * S

        base = np.clip(self.accent[None, :] * intensity[:, None] +
                       self.rim[None, :] * rim_amt +
                       255.0 * spec_amt, 0, 255).astype(np.int32)
        # PIL reads an integer fill as 0xBBGGRR, so pack blue first.
        colors = (base[:, 2] << 16) | (base[:, 1] << 8) | base[:, 0]

        # Project all vertices at once; the Python loop only rasterizes.
        px = cx + V[:, :, 0] * scale
        py = cy - V[:, :, 1] * scale

        return {
            "px": px, "py": py, "colors": colors, "order": order,
            "wire": self.wireframe,
            "line_color": tuple(int(c) for c in self.accent.tolist()),
            "width": max(1, S // 2),
        }

    def _draw_range(self, draw, prep, order, start, end):
        px, py, colors = prep["px"], prep["py"], prep["colors"]
        if prep["wire"]:
            for k in range(start, end):
                i = order[k]
                draw.line([(px[i, 0], py[i, 0]), (px[i, 1], py[i, 1]),
                           (px[i, 2], py[i, 2]), (px[i, 0], py[i, 0])],
                          fill=prep["line_color"], width=prep["width"])
        else:
            for k in range(start, end):
                i = order[k]
                c = int(colors[i])
                # Flat point list and a packed colour are faster than tuples.
                # Outline with the fill closes anti-aliased seams.
                draw.polygon([px[i, 0], py[i, 0],
                              px[i, 1], py[i, 1],
                              px[i, 2], py[i, 2]],
                             fill=c, outline=c)

    def _draw_mesh(self, draw, tris, normals, W, H, S):
        if tris is None or len(tris) == 0:
            return
        prep = self._mesh_prep(tris, normals, W, H, S)
        self._draw_range(draw, prep, prep["order"], 0, len(prep["order"]))


# ======================================================================
# Custom Title Bar
# ======================================================================
class CustomTitleBar(tk.Frame):
    def __init__(self, root, app, theme_getter, parent=None):
        super().__init__(parent or root, bg=theme_getter("header"), height=s(56))
        self.root = root
        self.app = app
        self.c = theme_getter
        self.pack(side="top", fill="x")
        self._native = False

        self._drag_x = 0
        self._drag_y = 0
        self._maximized = False
        self._normal_geo = None

        brand = tk.Frame(self, bg=self.c("header"))
        brand.pack(side="left", padx=(22, 0))

        icon_canvas = tk.Canvas(brand, width=s(30), height=s(30),
                                bg=self.c("header"), highlightthickness=0, bd=0)
        icon_canvas.pack(side="left", padx=(0, s(12)))
        round_rect(icon_canvas, s(2), s(2), s(28), s(28), s(8),
                   fill=self.c("primary"), outline=self.c("primary"))
        icon_canvas.create_text(s(15), s(15), text="🖨",
                                font=("Segoe UI Symbol", 12), fill="#ffffff")

        text_frame = tk.Frame(brand, bg=self.c("header"))
        text_frame.pack(side="left")
        self.title_label = tk.Label(text_frame, text="3D Printer Controller",
                                    bg=self.c("header"), fg=self.c("header_text"),
                                    font=("Segoe UI", 12, "bold"))
        self.title_label.pack(anchor="w")
        self.subtitle_label = tk.Label(text_frame, text="Bluetooth Printing Studio",
                                       bg=self.c("header"), fg=self.c("text_muted"),
                                       font=("Segoe UI", 8))
        self.subtitle_label.pack(anchor="w")

        controls = tk.Frame(self, bg=self.c("header"))
        controls.pack(side="right", padx=(0, 14))
        hov = (Design.darken(self.c("header"), 10)
               if Design.is_light(self.c("header"))
               else Design.lighten(self.c("header"), 18))
        self.btn_minimize = WindowButton(
            controls, "min", self._minimize,
            self.c("header"), hov, self.c("text_soft"))
        self.btn_maximize = WindowButton(
            controls, "max", self._toggle_maximize,
            self.c("header"), hov, self.c("text_soft"))
        self.btn_close = WindowButton(
            controls, "close", self._on_close,
            self.c("header"), self.c("danger"), self.c("text_soft"),
            hover_icon="#ffffff")
        for b in (self.btn_minimize, self.btn_maximize, self.btn_close):
            b.pack(side="left", padx=s(3), pady=s(12))

        for widget in (self, brand, text_frame, controls):
            widget.bind("<Button-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)
        for widget in (self, brand, text_frame):
            widget.bind("<Double-Button-1>", self._on_title_dbl)

    def _on_title_dbl(self, event):
        if not self._native:
            self._toggle_maximize()

    def _start_drag(self, event):
        if self._native:
            return
        self._drag_x = event.x
        self._drag_y = event.y

    def _on_drag(self, event):
        if self._native or self._maximized:
            return
        x = self.root.winfo_x() + (event.x - self._drag_x)
        y = self.root.winfo_y() + (event.y - self._drag_y)
        self.root.geometry(f"+{x}+{y}")

    def _minimize(self):
        self.root.iconify()

    def _toggle_maximize(self):
        if self.root.state() == "zoomed":
            self.root.state("normal")
        else:
            self.root.state("zoomed")
        self._sync_maximized()

    def _sync_maximized(self):
        state = False
        try:
            state = self.root.state() == "zoomed"
        except Exception:
            pass
        if state != self._maximized:
            self._maximized = state
            self.btn_maximize.set_maximized(state)

    def _on_close(self):
        self.app._disconnect()
        self.root.destroy()

    def refresh_theme(self):
        header = self.c("header")
        self.configure(bg=header)
        for child in self.winfo_children():
            try:
                child.configure(bg=header)
            except Exception:
                pass
        self.title_label.configure(bg=header, fg=self.c("header_text"))
        self.subtitle_label.configure(bg=header, fg=self.c("text_muted"))
        hov = (Design.darken(header, 10) if Design.is_light(header)
               else Design.lighten(header, 18))
        for b in (self.btn_minimize, self.btn_maximize):
            b.configure(bg=header, hover_bg=hov, fg=self.c("text_soft"))
        self.btn_close.configure(bg=header, hover_bg=self.c("danger"),
                                 fg=self.c("text_soft"), hover_fg="#ffffff")


# ======================================================================
# Built-in STL to G-code Slicer
# ======================================================================
class BuiltInSlicer:
    def __init__(self, on_progress=None, on_log=None):
        self.on_progress = on_progress
        self.on_log = on_log
        self._stop = False

    def log(self, message):
        if self.on_log:
            self.on_log(message)
        print(message)

    def stop(self):
        self._stop = True

    def reset(self):
        self._stop = False

    def slice_stl(self, stl_path, output_gcode_path,
                  layer_height=0.2, nozzle_diameter=0.4,
                  infill_density=20, print_speed=60,
                  bed_temp=60, nozzle_temp=200, vectors=None):
        self._stop = False
        if vectors is None:
            if not STL_AVAILABLE:
                raise Exception("numpy-stl not installed. Cannot slice STL files.")
            self.log(f"Loading model: {stl_path}")
            vectors = mesh.Mesh.from_file(stl_path).vectors
        else:
            self.log(f"Using loaded model: {stl_path}")
        vectors = np.asarray(vectors, dtype=np.float32)

        tri_count = len(vectors)
        self.log(f"Model loaded: {tri_count:,} triangles")

        MAX_TRIS = 50000000
        if tri_count > MAX_TRIS:
            raise Exception(
                f"File too large: {tri_count:,} triangles exceeds maximum of {MAX_TRIS:,}.\n"
                "Please simplify your model or use a lower-resolution STL."
            )

        all_points = vectors.reshape(-1, 3)
        min_x, min_y = all_points[:, 0].min(), all_points[:, 1].min()
        max_x, max_y = all_points[:, 0].max(), all_points[:, 1].max()
        min_z, max_z = all_points[:, 2].min(), all_points[:, 2].max()

        layers = int((max_z - min_z) / layer_height) + 1

        gcode_lines = []
        gcode_lines.append("; Generated by 3D Printer Controller Built-in Slicer")
        gcode_lines.append(f"; File: {os.path.basename(stl_path)}")
        gcode_lines.append(f"; Triangles: {tri_count:,}")
        gcode_lines.append(f"; Layers: {layers}")
        gcode_lines.append("G21 ; Set units to millimeters")
        gcode_lines.append("G90 ; Absolute positioning")
        gcode_lines.append("M82 ; Extruder absolute mode")
        gcode_lines.append(f"M140 S{bed_temp} ; Set bed temperature")
        gcode_lines.append(f"M104 S{nozzle_temp} ; Set nozzle temperature")
        gcode_lines.append(f"M190 S{bed_temp} ; Wait for bed temperature")
        gcode_lines.append(f"M109 S{nozzle_temp} ; Wait for nozzle temperature")
        gcode_lines.append("G28 ; Home all axes")
        gcode_lines.append("G1 Z5 F3000 ; Lift nozzle")

        for layer in range(layers):
            if self._stop:
                self.log("Slicing stopped by user")
                return False

            z = min_z + layer * layer_height
            gcode_lines.append(f"; Layer {layer + 1}/{layers}")

            gcode_lines.append(f"G1 X{min_x:.2f} Y{min_y:.2f} Z{z:.2f} F{print_speed * 60}")
            gcode_lines.append(f"G1 X{max_x:.2f} Y{min_y:.2f} F{print_speed * 60} E{1.0:.2f}")
            gcode_lines.append(f"G1 X{max_x:.2f} Y{max_y:.2f} F{print_speed * 60} E{1.0:.2f}")
            gcode_lines.append(f"G1 X{min_x:.2f} Y{max_y:.2f} F{print_speed * 60} E{1.0:.2f}")
            gcode_lines.append(f"G1 X{min_x:.2f} Y{min_y:.2f} F{print_speed * 60} E{1.0:.2f}")

            infill_spacing = max(2.0, nozzle_diameter * (100 / max(infill_density, 5)))
            y = min_y
            direction = 1
            while y <= max_y:
                if self._stop:
                    return False
                x_start = min_x if direction > 0 else max_x
                x_end = max_x if direction > 0 else min_x
                gcode_lines.append(f"G1 X{x_start:.2f} Y{y:.2f} Z{z:.2f} F{print_speed * 60}")
                gcode_lines.append(f"G1 X{x_end:.2f} Y{y:.2f} F{print_speed * 60} E{0.5:.2f}")
                y += infill_spacing
                direction *= -1

            pct = int((layer + 1) / layers * 90) + 10
            if self.on_progress:
                self.on_progress(pct)

        gcode_lines.append("M104 S0 ; Turn off nozzle")
        gcode_lines.append("M140 S0 ; Turn off bed")
        gcode_lines.append("G1 Z20 F3000 ; Lift nozzle")
        gcode_lines.append("G28 X0 Y0 ; Home X and Y")
        gcode_lines.append("M84 ; Disable motors")

        if self.on_progress:
            self.on_progress(100)

        self.log(f"Writing G-code to: {output_gcode_path}")
        with open(output_gcode_path, "w") as f:
            f.write("\n".join(gcode_lines) + "\n")

        self.log("Slicing complete!")
        return True


# ======================================================================
# Main Application
# ======================================================================
class PrinterApp:
    def __init__(self, root):
        self.root = root
        self.root.title("3D Printer Controller")
        try:
            self.root.iconbitmap(default=resource_path("icon.ico"))
        except Exception:
            pass
        try:
            self._icon_photo = ImageTk.PhotoImage(
                Image.open(resource_path("icon.png")))
            self.root.iconphoto(True, self._icon_photo)
        except Exception:
            self._icon_photo = None
        try:
            Design.SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)
        except Exception:
            Design.SCALE = 1.0
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        win_w = min(s(1250), sw - s(40))
        win_h = min(s(820), sh - s(60))
        win_w = max(s(980), win_w)
        win_h = max(s(640), win_h)
        win_x = max(0, (sw - win_w) // 2)
        win_y = max(0, (sh - win_h) // 2 - s(10))
        self._start_geometry = f"{win_w}x{win_h}+{win_x}+{win_y}"
        self.root.geometry(self._start_geometry)
        self.root.minsize(min(s(980), win_w), min(s(640), win_h))

        self.dark_mode = False
        self.c = Design.LIGHT

        # Rounded 8px window shell. The key-colour corners become transparent.
        self._win_key = "#010203"
        self.root.configure(bg=self._win_key)
        if sys.platform == "win32":
            try:
                self.root.attributes("-transparentcolor", self._win_key)
            except Exception:
                pass
        self.shell = tk.Canvas(self.root, bg=self._win_key,
                               highlightthickness=0, bd=0)
        self.shell.pack(fill="both", expand=True)
        self.content = tk.Frame(self.shell, bg=self.c["bg"])
        self._content_win = self.shell.create_window(
            s(8), s(8), window=self.content, anchor="nw")
        self.shell.bind("<Configure>", self._on_shell_configure)

        self.connection = PrinterConnection()
        self.connection_window = None
        self.sender = GCodeSender(
            connection=self.connection,
            on_progress=self._on_progress,
            on_log=self._log,
        )
        self.connection.on_response_callback = self._on_response_received
        self.connection.on_disconnect_callback = self._on_connection_lost

        self.slicer = BuiltInSlicer(
            on_progress=self._on_slice_progress,
            on_log=self._log,
        )

        self.uploaded_file = None
        self.uploaded_file_path = None
        self.uploaded_image = None
        self.image_tk = None
        self.stl_mesh = None
        self.stl_filename = None
        self.model_vectors = None
        self.gcode_path = None
        self.model_color = (44, 160, 122)
        self.model_palette = [
            ("#2ca07a", (44, 160, 122)),   # emerald
            ("#3b82f6", (59, 130, 246)),   # blue
            ("#f97316", (249, 115, 22)),   # orange
            ("#ef4444", (239, 68, 68)),    # red
            ("#a855f7", (168, 85, 247)),   # purple
            ("#eab308", (234, 179, 8)),    # gold
            ("#64748b", (100, 116, 139)),  # steel
            ("#0f172a", (15, 23, 42)),     # graphite
        ]
        self.lbl_preview_title = None

        self.ui_queue = []
        self.is_connecting = False
        self._slicing = False

        self.title_bar = CustomTitleBar(root, self, lambda k: self.c[k],
                                        parent=self.content)
        self._build_ui()
        self._refresh_ports()
        self.root.after(100, self._poll_ui_queue)
        self.root.bind("<Control-o>", lambda e: self._browse_unified())
        self.root.bind("<F5>", lambda e: self._refresh_ports())
        self.root.after(160, self._install_native)

    def _install_native(self):
        if install_native_chrome(self):
            try:
                self.root.geometry(self._start_geometry)
            except Exception:
                pass
        else:
            try:
                self.root.overrideredirect(True)
            except Exception:
                pass

    def _on_shell_configure(self, event):
        try:
            self.title_bar._sync_maximized()
        except Exception:
            pass
        self._redraw_shell(event.width, event.height)

    def _redraw_shell(self, w=None, h=None):
        w = w or self.shell.winfo_width()
        h = h or self.shell.winfo_height()
        if w < 4 or h < 4:
            return
        pad = s(8)
        self.shell.delete("shellbg")
        round_rect(self.shell, 0, 0, w - 1, h - 1, s(8),
                   fill=self.c["bg"], outline=self.c["border"], width=1,
                   tags="shellbg")
        self.shell.tag_lower("shellbg")
        self.shell.coords(self._content_win, pad, pad)
        self.shell.itemconfigure(self._content_win,
                                 width=max(1, w - pad * 2),
                                 height=max(1, h - pad * 2))

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self):
        Design.ACTIVE = self.c
        self.content.configure(bg=self.c["bg"])
        self.shell.configure(bg=self._win_key)
        self._redraw_shell()

        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "TCombobox",
            fieldbackground=self.c["card"],
            background=self.c["card"],
            foreground=self.c["text"],
            arrowcolor=self.c["text_muted"],
            bordercolor=self.c["border_light"],
            lightcolor=self.c["card"],
            darkcolor=self.c["card"],
            borderwidth=1,
            relief="flat",
            padding=(10, 6),
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", self.c["card"]),
                             ("disabled", self.c["surface"])],
            foreground=[("readonly", self.c["text"])],
            background=[("readonly", self.c["card"]),
                        ("active", self.c["card_hover"])],
            arrowcolor=[("active", self.c["primary"])],
            bordercolor=[("focus", self.c["primary"])],
            lightcolor=[("focus", self.c["card"])],
            darkcolor=[("focus", self.c["card"])],
        )
        self.root.option_add("*TCombobox*Listbox.background", self.c["card"])
        self.root.option_add("*TCombobox*Listbox.foreground", self.c["text"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", self.c["primary"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        self.root.option_add("*TCombobox*Listbox.font", "Segoe UI 10")
        style.configure(
            "Horizontal.TProgressbar",
            background=self.c["primary"],
            troughcolor=self.c["card"],
            bordercolor=self.c["card"],
            lightcolor=self.c["primary"],
            darkcolor=self.c["primary"],
            borderwidth=0,
            thickness=8,
        )

        # ---- Modern segmented tab bar ----
        tk.Frame(self.content, bg=self.c["border"], height=1).pack(side="top", fill="x")
        self.tab_bar = tk.Frame(self.content, bg=self.c["surface"], height=s(64))
        self.tab_bar.pack(side="top", fill="x")
        self.tab_bar.pack_propagate(False)

        self.tab_strip = tk.Frame(self.tab_bar, bg=self.c["surface"])
        self.tab_strip.pack(side="left", padx=s(22), pady=s(11))

        self.tab_container = tk.Frame(self.content, bg=self.c["bg"])
        self.tab_container.pack(side="top", fill="both", expand=True)

        self.tabs = []
        tab_defs = [
            ("home", "🏠", "Home", self._build_home_tab),
            ("upload", "📤", "Upload", self._build_upload_tab),
            ("preview", "👁️", "Preview", self._build_preview_tab),
            ("print", "▶️", "Print", self._build_print_tab),
        ]

        for name, icon, label, builder in tab_defs:
            btn = RoundedButton(
                self.tab_strip,
                text=label,
                icon=icon,
                bg=self.c["surface"],
                fg=self.c["text_soft"],
                font=Design.FONT_NAV,
                height=40,
                radius=8,
                parent_bg=self.c["surface"],
                padx=20,
                outline=self.c["border_light"],
                hover_bg=self.c["card"],
            )
            btn.pack(side="left", padx=(0, s(7)))

            frame = tk.Frame(self.tab_container, bg=self.c["bg"])
            frame.place(x=0, y=0, relwidth=1, relheight=1)
            setattr(self, f"tab_{name}", frame)
            builder()

            self.tabs.append({"name": name, "btn": btn, "frame": frame})
            btn._command = lambda n=name: self._switch_tab(n)

        # right side status badge
        self.tab_hint = StatusPill(
            self.tab_bar, "ESP32 · Bluetooth / Wi-Fi",
            bg=self.c["card"], fg=self.c["text_soft"],
            dot_color=self.c["primary"], border=self.c["border"])
        self.tab_hint.pack(side="right", padx=s(24))

        self.tab_divider = tk.Frame(self.content, bg=self.c["border"], height=1)
        self.tab_divider.pack(side="top", fill="x")

        self._switch_tab("home")

    def _switch_tab(self, name):
        for tab in self.tabs:
            active = tab["name"] == name
            if active:
                tab["frame"].place(x=0, y=0, relwidth=1, relheight=1)
                tab["btn"].configure(bg=self.c["primary"], fg="#ffffff",
                                     outline=self.c["primary"],
                                     hover_bg=self.c["primary_hover"])
            else:
                tab["frame"].place_forget()
                tab["btn"].configure(bg=self.c["surface"],
                                     fg=self.c["text_soft"],
                                     outline=self.c["border_light"],
                                     hover_bg=self.c["card"])

    def _toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self.c = Design.DARK if self.dark_mode else Design.LIGHT
        self.title_bar.refresh_theme()
        self._rebuild_ui()

    def _rebuild_ui(self):
        for widget in self.content.winfo_children():
            if isinstance(widget, CustomTitleBar):
                continue
            widget.destroy()
        self.title_bar.refresh_theme()
        self._build_ui()
        self._refresh_ports()

    # ------------------------------------------------------------------
    # Card helper
    # ------------------------------------------------------------------
    def _create_card(self, parent, padx=32, pady=28):
        card = RoundedCard(parent,
                           bg=self.c["surface"],
                           parent_bg=self.c["bg"],
                           border=self.c["border"],
                           radius=8)
        card.pack(fill="both", expand=True, padx=s(padx), pady=s(pady))
        return card.content

    def _section(self, parent, title, subtitle=None):
        container = tk.Frame(parent, bg=self.c["surface"])
        bar = tk.Frame(container, bg=self.c["primary"], width=s(3), height=s(18))
        bar.pack(side="left", padx=(0, s(12)), pady=s(2))
        bar.pack_propagate(False)
        f = tk.Frame(container, bg=self.c["surface"])
        f.pack(side="left", fill="x")
        tk.Label(f, text=title, bg=self.c["surface"], fg=self.c["text"],
                 font=Design.FONT_H).pack(anchor="w")
        if subtitle:
            tk.Label(f, text=subtitle, bg=self.c["surface"],
                     fg=self.c["text_muted"], font=Design.FONT_SMALL).pack(anchor="w", pady=(2, 0))
        return container

    # ------------------------------------------------------------------
    # Tab: Home
    # ------------------------------------------------------------------
    def _build_home_tab(self):
        card = self._create_card(self.tab_home, padx=40, pady=32)
        inner = tk.Frame(card, bg=self.c["surface"])
        inner.pack(fill="both", expand=True, padx=28, pady=24)

        header = self._section(inner, "Printer Connection",
                               "Bluetooth or Wi-Fi · ESP32")
        header.pack(anchor="w", pady=(0, s(22)))

        status_frame = tk.Frame(inner, bg=self.c["card"], height=s(52),
                                highlightbackground=self.c["border"],
                                highlightthickness=1, bd=0)
        status_frame.pack(fill="x", pady=(0, s(14)))
        status_frame.pack_propagate(False)
        self.lbl_status = tk.Label(status_frame, text="●  Disconnected",
                                   bg=self.c["card"], fg=self.c["danger"],
                                   font=("Segoe UI", 10, "bold"))
        self.lbl_status.pack(side="left", padx=s(16))
        self.lbl_stats = tk.Label(status_frame,
                                  text="No connection yet",
                                  bg=self.c["card"], fg=self.c["text_muted"],
                                  font=Design.FONT_SMALL)
        self.lbl_stats.pack(side="right", padx=s(16))

        row2 = tk.Frame(inner, bg=self.c["surface"])
        row2.pack(fill="x", pady=(0, s(12)))
        self.btn_open_connection = RoundedButton(
            row2, text="Connection Setup", command=self._open_connection_window,
            bg=self.c["primary"], fg="#ffffff", icon="🔌",
            height=44, radius=8)
        self.btn_open_connection.pack(side="left", padx=(0, s(12)))
        self.btn_disconnect = RoundedButton(
            row2, text="Disconnect", command=self._disconnect,
            bg=self.c["danger"], fg="#ffffff", icon="⏻",
            height=44, radius=8, state="disabled")
        self.btn_disconnect.pack(side="left", padx=(0, s(14)))
        self.spinner = Spinner(row2, color=self.c["success"],
                               bg=self.c["surface"])
        self.spinner.pack(side="left", padx=s(6))
        self.spinner.stop()

        tk.Label(inner,
                 text="USB works for flashing and printing. Bluetooth and "
                      "Wi-Fi are wireless. Use Connection Setup to choose.",
                 bg=self.c["surface"], fg=self.c["text_muted"],
                 font=Design.FONT_SMALL, wraplength=s(760),
                 justify="left").pack(anchor="w", pady=(0, s(4)))

        console_head = tk.Frame(inner, bg=self.c["surface"])
        console_head.pack(fill="x", pady=(14, 8))
        tk.Label(console_head, text="Console", bg=self.c["surface"],
                 fg=self.c["text"], font=("Segoe UI", 11, "bold")).pack(side="left")
        tk.Label(console_head, text="LIVE", bg=self.c["surface"],
                 fg=self.c["success"], font=("Segoe UI", 8, "bold")).pack(side="right")

        console = tk.Frame(inner, bg=self.c["console_bg"],
                           highlightbackground=self.c["border"],
                           highlightthickness=1, bd=0)
        console.pack(fill="both", expand=True)
        self.txt_log = tk.Text(console, height=9,
                               bg=self.c["console_bg"], fg=self.c["console_fg"],
                               insertbackground=self.c["console_fg"],
                               font=Design.FONT_MONO, bd=0, padx=14, pady=12)
        self.txt_log.pack(fill="both", expand=True)
        self.txt_log.tag_configure("hint", foreground=self.c["text_muted"])
        self.txt_log.insert("1.0", "Connection log will appear here.\n", "hint")
        self._console_has_log = False

    # ------------------------------------------------------------------
    # Tab: Upload
    # ------------------------------------------------------------------
    def _build_upload_tab(self):
        card = self._create_card(self.tab_upload, padx=36, pady=28)
        inner = tk.Frame(card, bg=self.c["surface"])
        inner.pack(fill="both", expand=True, padx=26, pady=24)

        header = self._section(inner, "Upload File",
                               "STL, OBJ, 3MF, G-code or images · drag & drop")
        header.pack(anchor="w", pady=(0, 22))

        btn_row = tk.Frame(inner, bg=self.c["surface"])
        btn_row.pack(anchor="w", pady=(0, 14))
        self.btn_browse = RoundedButton(btn_row, text="Browse File",
                                        command=self._browse_unified,
                                        bg=self.c["primary"], fg="#ffffff",
                                        icon="📁", height=44, radius=8)
        self.btn_browse.pack(side="left", padx=(0, 12))
        self.btn_clear = RoundedButton(btn_row, text="Clear",
                                       command=self._clear_file,
                                       bg=self.c["card"], fg=self.c["text"],
                                       icon="🗑️", height=44, radius=8,
                                       state="disabled")
        self.btn_clear.pack(side="left")

        self.lbl_upload_file = tk.Label(inner, text="No file selected",
                                        bg=self.c["surface"], fg=self.c["text_soft"],
                                        font=Design.FONT_BODY)
        self.lbl_upload_file.pack(anchor="w", pady=(4, 4))
        self.lbl_file_types = tk.Label(inner,
                                       text="Supported: STL · OBJ · 3MF · PNG · JPG · G-code",
                                       bg=self.c["surface"], fg=self.c["text_muted"],
                                       font=Design.FONT_SMALL)
        self.lbl_file_types.pack(anchor="w", pady=(0, 20))

        preview = tk.Frame(inner, bg=self.c["card"],
                           highlightbackground=self.c["border"],
                           highlightthickness=1, bd=0)
        preview.pack(fill="x", pady=(0, 22))
        preview.configure(width=s(360), height=s(190))
        preview.pack_propagate(False)
        self.canvas_image = tk.Canvas(preview, width=s(360), height=s(190),
                                      bg=self.c["card"], highlightthickness=0, bd=0)
        self.canvas_image.pack(fill="both", expand=True)
        self.upload_preview_mode = "empty"
        self.canvas_image.bind("<Configure>", lambda e: self._draw_upload_box())
        self.canvas_image.after(80, self._draw_upload_box)
        if DND_AVAILABLE:
            for target in (self.canvas_image, self.tab_upload):
                try:
                    target.drop_target_register(DND_FILES)
                    target.dnd_bind("<<Drop>>", self._on_drop)
                except Exception:
                    pass

        tk.Frame(inner, bg=self.c["border"], height=1).pack(fill="x", pady=(6, 20))

        header = self._section(inner, "Convert to G-code", "Slice models with the built-in slicer")
        header.pack(anchor="w", pady=(0, 14))

        slicer_row = tk.Frame(inner, bg=self.c["surface"])
        slicer_row.pack(anchor="w")
        self.btn_slice = RoundedButton(slicer_row, text="Slice to G-code",
                                       command=self._start_slicing,
                                       bg=self.c["card"], fg=self.c["text"],
                                       icon="✂", height=40, radius=8,
                                       state="disabled")
        self.btn_slice.pack(side="left")

        self.lbl_slice_info = tk.Label(inner, text="Select a model file to enable slicing.",
                                       bg=self.c["surface"], fg=self.c["text_soft"],
                                       font=Design.FONT_SMALL)
        self.lbl_slice_info.pack(anchor="w", pady=(12, 0))

        self.slice_progress = ttk.Progressbar(inner, orient="horizontal",
                                              mode="determinate", length=340)
        self.slice_progress.pack(anchor="w", pady=(10, 0))
        self.slice_progress.pack_forget()
        self.lbl_slice_percent = tk.Label(inner, text="", bg=self.c["surface"],
                                          fg=self.c["text_soft"], font=Design.FONT_SMALL)
        self.lbl_slice_percent.pack(anchor="w", pady=(2, 0))
        self.lbl_slice_percent.pack_forget()

    # ------------------------------------------------------------------
    # Tab: Preview
    # ------------------------------------------------------------------
    def _build_preview_tab(self):
        self.preview_main = tk.Frame(self.tab_preview, bg=self.c["bg"])
        self.preview_main.pack(fill="both", expand=True)

        # Left info panel
        self.info_panel = tk.Frame(self.preview_main, bg=self.c["surface"], width=s(290))
        self.info_panel.pack(side="left", fill="y")
        self.info_panel.pack_propagate(False)

        head = tk.Frame(self.info_panel, bg=self.c["surface"])
        head.pack(fill="x", padx=24, pady=(26, 16))
        tk.Label(head, text="MODEL INFO", bg=self.c["surface"],
                 fg=self.c["primary"], font=("Segoe UI", 10, "bold")).pack(anchor="w")

        self.info_card = tk.Frame(self.info_panel, bg=self.c["card"],
                                  highlightbackground=self.c["border"],
                                  highlightthickness=1, bd=0)
        self.info_card.pack(fill="x", padx=24, pady=(0, 18))

        self.lbl_model_name = tk.Label(self.info_card, text="No model loaded",
                                       bg=self.c["card"], fg=self.c["text"],
                                       font=("Segoe UI", 11, "bold"),
                                       justify="left", anchor="w",
                                       wraplength=s(200))
        self.lbl_model_name.pack(anchor="w", padx=s(18), pady=(s(18), s(8)),
                                 fill="x")
        self.lbl_model_dims = tk.Label(self.info_card, text="Size: -- × -- × -- mm",
                                       bg=self.c["card"], fg=self.c["text_soft"],
                                       font=Design.FONT_SMALL, justify="left",
                                       wraplength=s(200))
        self.lbl_model_dims.pack(anchor="w", padx=18, pady=2)
        self.lbl_model_tris = tk.Label(self.info_card, text="Triangles: 0",
                                       bg=self.c["card"], fg=self.c["text_soft"],
                                       font=Design.FONT_SMALL)
        self.lbl_model_tris.pack(anchor="w", padx=18, pady=2)
        self.lbl_model_unit = tk.Label(self.info_card, text="Source unit: mm",
                                       bg=self.c["card"], fg=self.c["text_soft"],
                                       font=Design.FONT_SMALL)
        self.lbl_model_unit.pack(anchor="w", padx=18, pady=2)
        self.lbl_model_status = tk.Label(self.info_card, text="NOT CHECKED",
                                         bg=self.c["card"], fg=self.c["warning"],
                                         font=("Segoe UI", 9, "bold"))
        self.lbl_model_status.pack(anchor="w", padx=18, pady=(14, 2))
        self.lbl_model_warn = tk.Label(self.info_card, text="Upload a model to get started.",
                                       bg=self.c["card"], fg=self.c["text_muted"],
                                       font=("Segoe UI", 8), wraplength=s(195), justify="left")
        self.lbl_model_warn.pack(anchor="w", padx=18, pady=(0, 16))

        # Center viewer
        self.viewer_panel = tk.Frame(self.preview_main, bg=self.c["surface"])
        self.viewer_panel.pack(side="left", fill="both", expand=True)

        self.viewer_header = tk.Frame(self.viewer_panel, bg=self.c["surface"], height=s(42))
        self.viewer_header.pack(fill="x")
        self.viewer_header.pack_propagate(False)
        self.lbl_viewer_file = tk.Label(self.viewer_header, text="No model",
                                        bg=self.c["surface"], fg=self.c["text_muted"],
                                        font=("Segoe UI", 10))
        self.lbl_viewer_file.pack(side="left", padx=22, pady=10)
        tk.Label(self.viewer_header, text="Left-drag orbit · Wheel zoom · Right-drag pan",
                 bg=self.c["surface"], fg=self.c["text_muted"],
                 font=("Segoe UI", 8)).pack(side="right", padx=22)

        self.plot_frame = tk.Frame(self.viewer_panel, bg=self.c["surface"],
                                   highlightbackground=self.c["border"],
                                   highlightthickness=1, bd=0)
        self.plot_frame.pack(fill="both", expand=True)

        self.viewer = MeshViewer(self.plot_frame, bg=self.c["surface"],
                                 bg_bottom=self.c["viewer_bottom"],
                                 accent=self.model_color)
        self.viewer.pack(fill="both", expand=True)

        # Bottom controls
        self.viewer_ctrl = tk.Frame(self.viewer_panel, bg=self.c["card"], height=s(46))
        self.viewer_ctrl.pack(fill="x", side="bottom")
        self.viewer_ctrl.pack_propagate(False)
        ctrl = tk.Frame(self.viewer_ctrl, bg=self.c["card"])
        ctrl.pack(side="left", padx=s(18), pady=s(6))
        self.btn_rotate = RoundedButton(ctrl, text="Spin", command=self._toggle_spin,
                                        bg=self.c["card"], fg=self.c["text"],
                                        icon="↻", height=32, radius=8)
        self.btn_rotate.pack(side="left", padx=(0, 10))
        self.btn_wire = RoundedButton(ctrl, text="Wireframe", command=self._toggle_wire,
                                      bg=self.c["card"], fg=self.c["text"],
                                      icon="▦", height=32, radius=8)
        self.btn_wire.pack(side="left", padx=(0, 10))
        self.btn_reset = RoundedButton(ctrl, text="Reset", command=self._reset_3d,
                                       bg=self.c["card"], fg=self.c["text"],
                                       icon="⌂", height=32, radius=8)
        self.btn_reset.pack(side="left")

        # Right controls
        self.controls_panel = tk.Frame(self.preview_main, bg=self.c["surface"], width=s(150))
        self.controls_panel.pack(side="right", fill="y")
        self.controls_panel.pack_propagate(False)
        tk.Label(self.controls_panel, text="VIEW", bg=self.c["surface"],
                 fg=self.c["primary"], font=("Segoe UI", 10, "bold")).pack(
                     anchor="w", padx=18, pady=(26, 12))

        for label, cmd in [("Zoom +", self.viewer.zoom_in),
                           ("Zoom −", self.viewer.zoom_out),
                           ("Center", self.viewer.center_view),
                           ("Reset view", self.viewer.reset)]:
            b = RoundedButton(self.controls_panel, text=label, command=cmd,
                              bg=self.c["card"], fg=self.c["text"],
                              height=34, radius=8, parent_bg=self.c["surface"])
            b.pack(fill="x", padx=14, pady=4)

        tk.Label(self.controls_panel, text="MODEL COLOR",
                 bg=self.c["surface"], fg=self.c["primary"],
                 font=("Segoe UI", 10, "bold")).pack(
                     anchor="w", padx=18, pady=(20, 6))
        swatch_frame = tk.Frame(self.controls_panel, bg=self.c["surface"])
        swatch_frame.pack(padx=s(8))
        self.color_swatches = []
        for index, (hex_color, rgb) in enumerate(self.model_palette):
            sw = ColorSwatch(
                swatch_frame, hex_color,
                lambda c, r=rgb: self._set_model_color(r),
                bg=self.c["surface"], size=26)
            sw.grid(row=index // 4, column=index % 4, padx=2, pady=2)
            sw.set_selected(tuple(rgb) == tuple(self.model_color))
            self.color_swatches.append((sw, rgb))
        RoundedButton(self.controls_panel, text="Custom…",
                      command=self._pick_model_color,
                      bg=self.c["card"], fg=self.c["text"],
                      height=30, radius=8,
                      parent_bg=self.c["surface"]).pack(
                          fill="x", padx=14, pady=(8, 4))

        self._draw_empty_volume()

    def _noop(self):
        pass

    # ------------------------------------------------------------------
    # Tab: Print
    # ------------------------------------------------------------------
    def _build_print_tab(self):
        card = self._create_card(self.tab_print, padx=36, pady=28)
        inner = tk.Frame(card, bg=self.c["surface"])
        inner.pack(fill="both", expand=True, padx=26, pady=24)

        header = self._section(inner, "Print Controls", "Send G-code to your printer over Bluetooth")
        header.pack(anchor="w", pady=(0, 24))

        file_frame = tk.Frame(inner, bg=self.c["card"], height=s(46))
        file_frame.pack(fill="x", pady=(0, 22))
        file_frame.pack_propagate(False)
        tk.Label(file_frame, text="Selected file", bg=self.c["card"],
                 fg=self.c["text_muted"], font=Design.FONT_SMALL).pack(side="left", padx=16)
        self.lbl_print_file = tk.Label(file_frame, text="None", bg=self.c["card"],
                                       fg=self.c["primary"],
                                       font=("Segoe UI", 11, "bold"))
        self.lbl_print_file.pack(side="left", padx=12)

        btn_row = tk.Frame(inner, bg=self.c["surface"])
        btn_row.pack(fill="x", pady=8)
        self.btn_start = RoundedButton(btn_row, text="Start Print", command=self._start_print,
                                       bg=self.c["success"], fg="#ffffff",
                                       icon="▶️", height=44, radius=8)
        self.btn_start.pack(side="left", padx=(0, 10))
        self.btn_stop = RoundedButton(btn_row, text="Stop", command=self._stop_print,
                                      bg=self.c["danger"], fg="#ffffff",
                                      icon="⏹", height=44, radius=8, state="disabled")
        self.btn_stop.pack(side="left", padx=(0, 10))
        self.btn_pause = RoundedButton(btn_row, text="Pause", command=self._pause_print,
                                       bg=self.c["warning"], fg="#ffffff",
                                       icon="⏸", height=44, radius=8, state="disabled")
        self.btn_pause.pack(side="left", padx=(0, 10))
        self.btn_resume = RoundedButton(btn_row, text="Resume", command=self._resume_print,
                                        bg=self.c["primary"], fg="#ffffff",
                                        icon="▶", height=44, radius=8, state="disabled")
        self.btn_resume.pack(side="left")

        temp_row = tk.Frame(inner, bg=self.c["surface"])
        temp_row.pack(fill="x", pady=22)
        tk.Label(temp_row, text="Nozzle temperature (°C)", bg=self.c["surface"],
                 fg=self.c["text_soft"], font=Design.FONT_BODY).pack(side="left", padx=(0, 14))
        self.entry_temp_print = tk.Entry(temp_row, width=8, font=Design.FONT_BODY,
                                         bg=self.c["card"], fg=self.c["text"],
                                         insertbackground=self.c["text"],
                                         relief="flat", bd=0, highlightthickness=1,
                                         highlightbackground=self.c["border"],
                                         highlightcolor=self.c["primary"])
        self.entry_temp_print.insert(0, "200")
        self.entry_temp_print.pack(side="left", padx=(0, 14))
        self.btn_set_temp_print = RoundedButton(temp_row, text="Set",
                                                command=self._set_temperature_print,
                                                bg=self.c["card"], fg=self.c["text"],
                                                height=38, radius=8)
        self.btn_set_temp_print.pack(side="left")

        prog_frame = tk.Frame(inner, bg=self.c["surface"])
        prog_frame.pack(fill="x", pady=(10, 0))
        self.lbl_progress = tk.Label(prog_frame, text="Ready to print",
                                     bg=self.c["surface"], fg=self.c["text_soft"],
                                     font=Design.FONT_SMALL)
        self.lbl_progress.pack(anchor="w", pady=(0, 8))
        self.progress = ttk.Progressbar(prog_frame, orient="horizontal",
                                        mode="determinate", length=320)
        self.progress.pack(fill="x")

    # ------------------------------------------------------------------
    # Upload handler
    # ------------------------------------------------------------------
    def _draw_upload_box(self):
        """Draw the empty / loaded placeholder inside the upload preview box."""
        if not hasattr(self, "canvas_image"):
            return
        c = self.canvas_image
        w = c.winfo_width() or 360
        h = c.winfo_height() or 190
        if w < 20 or h < 20:
            return
        mode = getattr(self, "upload_preview_mode", "empty")

        if mode == "image" and self.image_tk is not None:
            c.delete("all")
            c.create_image(w / 2, h / 2, image=self.image_tk)
            return

        c.delete("all")
        c.create_line(rounded_points(12, 12, w - 12, h - 12, 14),
                      smooth=True, fill=self.c["border_light"],
                      width=2, dash=(7, 6))
        if mode == "model":
            icon, title = "🧊", self.uploaded_file or "3D model"
            sub = "Loaded — open the Preview tab to orbit"
            color = self.c["primary"]
        elif mode == "file":
            icon, title = "📄", self.uploaded_file or "File"
            sub = "Ready to send to the printer"
            color = self.c["primary"]
        else:
            icon, title = "⬆", "No file selected"
            sub = "Browse an STL, OBJ, 3MF, image or G-code"
            color = self.c["text_muted"]
        c.create_text(w / 2, h / 2 - 30, text=icon,
                      font=("Segoe UI Emoji", 22), fill=color)
        c.create_text(w / 2, h / 2 + 10, text=title,
                      font=("Segoe UI", 11, "bold"), fill=self.c["text"])
        c.create_text(w / 2, h / 2 + 32, text=sub,
                      font=Design.FONT_SMALL, fill=self.c["text_muted"])

    def _browse_unified(self):
        filepath = filedialog.askopenfilename(
            title="Select File",
            filetypes=[
                ("All supported files", "*.stl *.obj *.3mf *.gcode *.png *.jpg *.jpeg *.bmp *.gif"),
                ("3D Models", "*.stl *.obj *.3mf"),
                ("STL files", "*.stl"),
                ("3MF files", "*.3mf"),
                ("OBJ files", "*.obj"),
                ("G-code files", "*.gcode"),
                ("Image files", "*.png *.jpg *.jpeg *.bmp *.gif"),
                ("All files", "*.*"),
            ],
        )
        if not filepath:
            return
        self._open_path(filepath)

    def _on_drop(self, event):
        try:
            paths = self.root.tk.splitlist(event.data)
        except Exception:
            paths = [event.data]
        for path in paths:
            path = str(path).strip("{}")
            if os.path.isfile(path):
                self._open_path(path)
                return

    def _open_path(self, filepath):
        if not filepath or not os.path.isfile(filepath):
            return
        self.uploaded_file_path = filepath
        self.uploaded_file = os.path.basename(filepath)
        self.lbl_upload_file.configure(text=self.uploaded_file)
        self.lbl_print_file.configure(text=self.uploaded_file)
        self.btn_clear.set_disabled(False)
        self._log(f"File selected: {filepath}")

        ext = os.path.splitext(filepath)[1].lower()
        # Drop state from the previous selection so Print/Slice never send
        # or convert an old file by mistake.
        self.gcode_path = None
        self.model_vectors = None
        self.uploaded_image = None
        self.image_tk = None
        self.stl_mesh = None
        is_mesh = ext in (".stl", ".obj", ".3mf")
        self.btn_slice.set_disabled(not is_mesh)
        self.lbl_slice_info.configure(
            text=(f"Ready to slice {self.uploaded_file}."
                  if is_mesh else "Only STL, OBJ or 3MF files can be sliced."))
        if not is_mesh:
            self._draw_empty_volume()
            self.lbl_model_name.configure(text="No model loaded")
            self.lbl_model_dims.configure(text="Size: -- × -- × -- mm")
            self.lbl_model_tris.configure(text="Triangles: 0")
            self.lbl_model_unit.configure(text="Source unit: --")
            self.lbl_model_status.configure(text="NOT CHECKED",
                                            fg=self.c["warning"])
            self.lbl_model_warn.configure(text="Upload a model to get started.")
            self.lbl_viewer_file.configure(text="No model")

        if ext in (".png", ".jpg", ".jpeg", ".bmp", ".gif"):
            try:
                img = Image.open(filepath)
                img.thumbnail((420, 190))
                self.uploaded_image = img
                self.image_tk = ImageTk.PhotoImage(img)
                self.upload_preview_mode = "image"
                self._draw_upload_box()
            except Exception as e:
                messagebox.showerror("Error", f"Failed to load image: {e}")

        if ext in (".stl", ".obj", ".3mf"):
            try:
                self.root.configure(cursor="watch")
                self.root.update_idletasks()
                vectors = load_mesh_vectors(filepath)
                self.model_vectors = np.asarray(vectors, dtype=np.float32)
                self.stl_mesh = MeshVectors(self.model_vectors)
                self.stl_filename = filepath
                self._log(f"{ext.upper().lstrip('.')} loaded: {filepath} "
                          f"({len(self.model_vectors):,} triangles)")
                self.upload_preview_mode = "model"
                self._draw_upload_box()
                self._switch_tab("preview")
                self.lbl_viewer_file.configure(text=os.path.basename(filepath))
                self._draw_stl_model()
            except Exception as e:
                self.model_vectors = None
                messagebox.showerror("Error", f"Failed to load model: {e}")
            finally:
                try:
                    self.root.configure(cursor="")
                except Exception:
                    pass
        else:
            self.model_vectors = None

        if ext == ".gcode":
            self.gcode_path = filepath
            self.upload_preview_mode = "file"
            self._draw_upload_box()
            self._log(f"G-code loaded: {filepath}")

    def _clear_file(self):
        self.uploaded_file = None
        self.uploaded_file_path = None
        self.uploaded_image = None
        self.image_tk = None
        self.stl_mesh = None
        self.stl_filename = None
        self.model_vectors = None
        self.gcode_path = None
        self.lbl_upload_file.configure(text="No file selected")
        self.lbl_print_file.configure(text="None")
        self.btn_clear.set_disabled(True)
        self.btn_slice.set_disabled(True)
        self.lbl_slice_info.configure(text="Select a model file to enable slicing.")
        self.upload_preview_mode = "empty"
        self._draw_upload_box()
        self._draw_empty_volume()
        self.lbl_model_name.configure(text="No model loaded")
        self.lbl_model_dims.configure(text="Size: -- × -- × -- mm")
        self.lbl_model_tris.configure(text="Triangles: 0")
        self.lbl_model_unit.configure(text="Source unit: --")
        self.lbl_model_status.configure(text="NOT CHECKED", fg=self.c["warning"])
        self.lbl_model_warn.configure(text="Upload a model to get started.")
        self.lbl_viewer_file.configure(text="No model")
        self._log("File cleared.")

    # ------------------------------------------------------------------
    # Slicing
    # ------------------------------------------------------------------
    def _start_slicing(self):
        if not self.uploaded_file_path:
            messagebox.showwarning("Warning", "Please upload a model file first.")
            return
        ext = os.path.splitext(self.uploaded_file_path)[1].lower()
        if ext not in (".stl", ".obj", ".3mf"):
            messagebox.showwarning("Warning", "Please upload a 3D model file (STL, OBJ, or 3MF).")
            return

        output_gcode = os.path.splitext(self.uploaded_file_path)[0] + ".gcode"
        self.gcode_path = output_gcode
        self._slicing = True
        self.slicer.reset()
        self.slice_progress.pack(anchor="w", pady=(10, 0))
        self.lbl_slice_percent.pack(anchor="w", pady=(2, 0))
        self.slice_progress["value"] = 0
        self.lbl_slice_percent.configure(text="0%")
        self.btn_slice.set_disabled(True)
        self.lbl_slice_info.configure(text="Slicing... please wait.")
        self._log("Starting built-in slicing...")

        thread = threading.Thread(target=self._run_slicing,
                                  args=(self.uploaded_file_path, output_gcode), daemon=True)
        thread.start()

    def _run_slicing(self, input_path, output_path):
        try:
            success = self.slicer.slice_stl(
                input_path, output_path,
                layer_height=0.2, nozzle_diameter=0.4,
                infill_density=20, print_speed=60,
                bed_temp=60, nozzle_temp=200,
                vectors=self.model_vectors,
            )
            self.ui_queue.append(("slice_done", success, output_path))
        except Exception as e:
            self.ui_queue.append(("slice_error", str(e)))

    def _on_slice_progress(self, pct):
        self.ui_queue.append(("slice_progress", pct))

    def _update_slice_progress(self, pct):
        self.slice_progress["value"] = pct
        self.lbl_slice_percent.configure(text=f"{pct}%")

    def _slicing_finished(self, success, output_path):
        self._slicing = False
        self.btn_slice.set_disabled(False)
        self.slice_progress.pack_forget()
        self.lbl_slice_percent.pack_forget()
        if success:
            self._log(f"Slicing complete! G-code saved to: {output_path}")
            self.lbl_slice_info.configure(
                text=f"✓ G-code ready: {os.path.basename(output_path)}\nSwitch to Print tab to start printing.")
            self.gcode_path = output_path
            self._switch_tab("print")
            messagebox.showinfo(
                "Slicing Complete",
                f"G-code has been generated:\n{output_path}\n\n"
                "The file is now selected and ready for printing in the Print tab.")
        else:
            self._log("Slicing was stopped.")
            self.lbl_slice_info.configure(text="Slicing stopped.")

    def _slicing_error(self, error_msg):
        self._slicing = False
        self.btn_slice.set_disabled(False)
        self.slice_progress.pack_forget()
        self.lbl_slice_percent.pack_forget()
        self._log(f"Slicing error: {error_msg}")
        messagebox.showerror("Slicing Error", f"Failed to slice model:\n{error_msg}")

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------
    def _open_connection_window(self):
        w = self.connection_window
        if w is not None:
            try:
                if w.winfo_exists():
                    w.lift()
                    w.focus_force()
                    return
            except Exception:
                pass
        self.connection_window = ConnectionWindow(self)

    def _refresh_ports(self):
        if self.connection_window is not None:
            try:
                self.connection_window.refresh_ports()
            except Exception:
                pass
        self._update_connection_status()

    def _update_connection_status(self):
        conn = self.connection
        if conn.is_connected():
            transport = {"bluetooth": "Bluetooth", "wifi": "Wi-Fi",
                         "usb": "USB"}.get(conn.transport, conn.transport)
            self.lbl_status.configure(text=f"●  Connected · {transport}",
                                      fg=self.c["success"])
            self.lbl_stats.configure(text=conn.port or "")
            self.btn_disconnect.set_disabled(False)
        else:
            self.lbl_status.configure(text="●  Disconnected",
                                      fg=self.c["danger"])
            self.lbl_stats.configure(text="No connection yet")
            self.btn_disconnect.set_disabled(True)
        if self.connection_window is not None:
            try:
                self.connection_window.sync_status()
            except Exception:
                pass

    def connect_bluetooth(self, port, baud):
        if self.is_connecting:
            return
        self._begin_connect(
            lambda: self.connection.connect_bluetooth(port, baudrate=baud))

    def connect_usb(self, port, baud):
        if self.is_connecting:
            return
        self._begin_connect(
            lambda: self.connection.connect_usb(port, baudrate=baud))

    def connect_wifi(self, host, port):
        if self.is_connecting:
            return
        self._begin_connect(
            lambda: self.connection.connect_wifi(host, port))

    def _begin_connect(self, action):
        self.is_connecting = True
        self.spinner.start()
        self.lbl_status.configure(text="●  Connecting...",
                                  fg=self.c["warning"])
        self.root.update_idletasks()

        def worker():
            try:
                success, message = action()
            except Exception as e:
                success, message = False, str(e)
            self.ui_queue.append(("connection_result", success, message))

        threading.Thread(target=worker, daemon=True).start()

    def _connection_result(self, success, message):
        self.is_connecting = False
        self.spinner.stop()
        self._log(message)
        if success:
            self._update_connection_status()
            try:
                self.connection.send("M105")
            except Exception:
                pass
            if self.connection_window is not None:
                try:
                    self.connection_window.on_result(True, message)
                except Exception:
                    pass
        else:
            self.lbl_status.configure(text="●  Connection failed",
                                      fg=self.c["danger"])
            if self.connection_window is not None:
                try:
                    self.connection_window.on_result(False, message)
                except Exception:
                    pass
            else:
                messagebox.showerror("Connection Failed", message)

    def _disconnect(self):
        self.sender.stop()
        success, message = self.connection.disconnect()
        self._log(message)
        self._update_connection_status()

    # ------------------------------------------------------------------
    # Print handlers
    # ------------------------------------------------------------------
    def _start_print(self):
        filepath = self.gcode_path or self.uploaded_file_path
        if not filepath:
            messagebox.showwarning("Warning", "Please upload or slice a file first.")
            return
        if not filepath.lower().endswith(".gcode"):
            messagebox.showwarning("Warning", "Please slice the model to G-code first, or upload a .gcode file.")
            return
        if not self.connection.is_connected():
            messagebox.showerror("Error", "Not connected to printer")
            return

        self.btn_start.set_disabled(True)
        self.btn_stop.set_disabled(False)
        self.btn_pause.set_disabled(False)
        self.btn_resume.set_disabled(True)
        self.progress["value"] = 0
        self.sender.stop()
        self.sender.reset()
        thread = threading.Thread(target=self._run_print, args=(filepath,), daemon=True)
        thread.start()

    def _run_print(self, filepath):
        success = self.sender.send_file(filepath)
        self.ui_queue.append(("print_done", success))

    def _stop_print(self):
        self.sender.stop()
        self.btn_pause.set_disabled(True)
        self.btn_resume.set_disabled(True)
        self._log("Print stop requested")

    def _pause_print(self):
        self.sender.pause()
        self.btn_pause.set_disabled(True)
        self.btn_resume.set_disabled(False)
        self.lbl_progress.configure(text="Print paused", fg=self.c["warning"])

    def _resume_print(self):
        self.sender.resume()
        self.btn_pause.set_disabled(False)
        self.btn_resume.set_disabled(True)
        self.lbl_progress.configure(text="Printing resumed", fg=self.c["text"])

    def _print_finished(self, success):
        self.btn_start.set_disabled(False)
        self.btn_stop.set_disabled(True)
        self.btn_pause.set_disabled(True)
        self.btn_resume.set_disabled(True)
        self.lbl_progress.configure(
            text="Print finished" if success else "Print stopped",
            fg=self.c["success"] if success else self.c["text_soft"])

    def _set_temperature_print(self):
        temp = self.entry_temp_print.get().strip()
        if not temp:
            return
        if not self.connection.is_connected():
            self._log("Not connected")
            return
        self.connection.send(f"M104 S{temp}")
        self._log(f"Set temperature to {temp}°C")

    # ------------------------------------------------------------------
    # Callbacks
    # ------------------------------------------------------------------
    def _on_progress(self, current, total):
        self.ui_queue.append(("progress", current, total))

    def _on_response_received(self, line):
        self.ui_queue.append(("response", line))

    def _on_connection_lost(self):
        self.ui_queue.append(("connection_lost",))

    def _poll_ui_queue(self):
        while self.ui_queue:
            msg = self.ui_queue.pop(0)
            if msg[0] == "response":
                self._log(f"< {msg[1]}")
            elif msg[0] == "progress":
                current, total = msg[1], msg[2]
                self.progress["maximum"] = total
                self.progress["value"] = current
                self.lbl_progress.configure(text=f"Printing {current}/{total}")
            elif msg[0] == "connection_result":
                self._connection_result(msg[1], msg[2])
            elif msg[0] == "slice_progress":
                self._update_slice_progress(msg[1])
            elif msg[0] == "slice_done":
                self._slicing_finished(msg[1], msg[2])
            elif msg[0] == "slice_error":
                self._slicing_error(msg[1])
            elif msg[0] == "print_done":
                self._print_finished(msg[1])
            elif msg[0] == "connection_lost":
                self._log("Connection lost.")
                self._update_connection_status()
            elif msg[0] == "bt_found":
                if self.connection_window is not None:
                    try:
                        self.connection_window.on_ports_found(msg[1])
                    except Exception:
                        pass
        self.root.after(100, self._poll_ui_queue)

    def _log(self, message):
        if not getattr(self, "_console_has_log", True):
            self.txt_log.delete("1.0", tk.END)
            self._console_has_log = True
        self.txt_log.insert(tk.END, message + "\n")
        self.txt_log.see(tk.END)

    # ------------------------------------------------------------------
    # 3D Preview
    # ------------------------------------------------------------------
    def _draw_empty_volume(self):
        if hasattr(self, "viewer"):
            self.viewer.clear()

    def _draw_stl_model(self):
        if self.stl_mesh is None:
            return
        vectors = self.stl_mesh.vectors
        tri_count = len(vectors)
        all_points = vectors.reshape(-1, 3)
        if len(all_points) > 0:
            min_pt = all_points.min(axis=0)
            max_pt = all_points.max(axis=0)
            dims = max_pt - min_pt
            self.lbl_model_name.configure(
                text=os.path.basename(self.stl_filename) if self.stl_filename else "Model")
            self.lbl_model_dims.configure(
                text=f"Size: {dims[0]:.1f} × {dims[1]:.1f} × {dims[2]:.1f} mm")
            self.lbl_model_tris.configure(text=f"Triangles: {tri_count:,}")
            self.lbl_model_unit.configure(text="Source unit: mm")
            if tri_count > 1000000:
                self.lbl_model_status.configure(text="HIGH DETAIL", fg=self.c["warning"])
                self.lbl_model_warn.configure(
                    text=f"{tri_count:,} triangles — preview uses optimized detail for smooth orbiting.")
            else:
                self.lbl_model_status.configure(text="CHECKED", fg=self.c["success"])
                self.lbl_model_warn.configure(text="Model is ready for slicing and printing.")
            self.lbl_viewer_file.configure(
                text=os.path.basename(self.stl_filename) if self.stl_filename else "Model")

        if hasattr(self, "viewer"):
            gpu = getattr(self.viewer, "_gpu_ok", False)
            if tri_count > self.viewer.HQ_TRIS and not gpu:
                self.lbl_model_status.configure(text="OPTIMIZING...",
                                                fg=self.c["warning"])
                self.lbl_model_warn.configure(
                    text="Simplifying dense mesh for a smooth, solid preview...")
                self.root.update_idletasks()
            self.viewer.load_vectors(vectors)
            if getattr(self.viewer, "_gpu_ok", False):
                self.lbl_model_status.configure(text="CHECKED",
                                                fg=self.c["success"])
                self.lbl_model_warn.configure(
                    text="Full detail · GPU accelerated preview.")
            elif tri_count > 1000000:
                self.lbl_model_status.configure(text="HIGH DETAIL",
                                                fg=self.c["warning"])
                self.lbl_model_warn.configure(
                    text=f"{tri_count:,} triangles — preview uses optimized detail "
                         "for smooth orbiting.")
            elif tri_count > self.viewer.HQ_TRIS:
                self.lbl_model_status.configure(text="OPTIMIZED",
                                                fg=self.c["warning"])
                self.lbl_model_warn.configure(
                    text="Preview simplified for smooth orbiting; slicing uses "
                         "the full mesh.")
            else:
                self.lbl_model_status.configure(text="CHECKED",
                                                fg=self.c["success"])
                self.lbl_model_warn.configure(
                    text="Model is ready for slicing and printing.")

    def _toggle_spin(self):
        if not hasattr(self, "viewer"):
            return
        if self.viewer.toggle_spin():
            self.btn_rotate.configure(bg=self.c["primary"], fg="#ffffff")
        else:
            self.btn_rotate.configure(bg=self.c["card"], fg=self.c["text"])

    def _toggle_wire(self):
        if not hasattr(self, "viewer"):
            return
        if self.viewer.toggle_wireframe():
            self.btn_wire.configure(bg=self.c["primary"], fg="#ffffff")
        else:
            self.btn_wire.configure(bg=self.c["card"], fg=self.c["text"])

    def _set_model_color(self, rgb):
        self.model_color = tuple(int(v) for v in rgb)
        if hasattr(self, "viewer"):
            self.viewer.set_accent(self.model_color)
        for swatch, color in getattr(self, "color_swatches", []):
            swatch.set_selected(tuple(color) == self.model_color)

    def _pick_model_color(self):
        initial = "#%02x%02x%02x" % self.model_color
        result = colorchooser.askcolor(
            color=initial, title="Model color",
            parent=self.root)
        if result and result[0]:
            self._set_model_color(result[0])

    def _rotate_3d(self):
        self._toggle_spin()

    def _reset_3d(self):
        if hasattr(self, "viewer"):
            self.viewer.reset()


def main():
    try:
        root = TkinterDnD.Tk() if DND_AVAILABLE else tk.Tk()
    except Exception:
        root = tk.Tk()
    app = PrinterApp(root)
    root.protocol("WM_DELETE_WINDOW", lambda: (app._disconnect(), root.destroy()))
    root.mainloop()


if __name__ == "__main__":
    main()
