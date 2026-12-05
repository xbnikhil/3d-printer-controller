"""
3D Printer Controller - Bluetooth
Modern Premium UI - Custom-drawn widgets
Unified Upload + 3D Preview + Print + Built-in Slicer
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import tkinter.font as tkfont
import threading
import sys
import os
import time
import math
from itertools import combinations, product

# Add local folder to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from connection import BluetoothPrinterConnection
from gcode_sender import GCodeSender

# Optional dependencies
try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

try:
    import matplotlib
    matplotlib.use("TkAgg")
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure
    from mpl_toolkits.mplot3d.art3d import Line3DCollection
    import numpy as np
    MPL_AVAILABLE = True
except ImportError:
    MPL_AVAILABLE = False

try:
    from stl import mesh
    STL_AVAILABLE = True
except ImportError:
    STL_AVAILABLE = False


# ======================================================================
# Design System — Modern Premium Dark Theme
# ======================================================================
class Design:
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
    }

    LIGHT = {
        "bg": "#f1f5f9",
        "surface": "#ffffff",
        "card": "#f8fafc",
        "card_hover": "#e2e8f0",
        "primary": "#2563eb",
        "primary_hover": "#1d4ed8",
        "primary_light": "#dbeafe",
        "text": "#0f172a",
        "text_soft": "#475569",
        "text_muted": "#94a3b8",
        "border": "#e2e8f0",
        "border_light": "#cbd5e1",
        "success": "#16a34a",
        "danger": "#dc2626",
        "warning": "#d97706",
        "console_bg": "#0f172a",
        "console_fg": "#4ade80",
        "header": "#ffffff",
        "header_text": "#0f172a",
        "shadow": "#cbd5e1",
    }

    FONT_TITLE = ("Segoe UI", 18, "bold")
    FONT_H = ("Segoe UI", 14, "bold")
    FONT_BODY = ("Segoe UI", 10)
    FONT_BUTTON = ("Segoe UI", 10, "bold")
    FONT_SMALL = ("Segoe UI", 9)
    FONT_MONO = ("Consolas", 9)
    FONT_NAV = ("Segoe UI", 10, "bold")
    FONT_ICON = ("Segoe UI Symbol", 13)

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


def round_rect(canvas, x1, y1, x2, y2, r=12, **kwargs):
    """Draw a smooth rounded rectangle polygon on a canvas."""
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
    return canvas.create_polygon(points, smooth=True, **kwargs)


# ======================================================================
# Rounded Button (custom drawn)
# ======================================================================
class RoundedButton(tk.Canvas):
    def __init__(self, parent, text="", command=None, bg=None, fg="#ffffff",
                 width=None, height=40, radius=10, font=None, icon="",
                 state="normal", padx=18, parent_bg=None):
        pbg = parent_bg if parent_bg else (parent.cget("bg") if hasattr(parent, "cget") else "#0a0f1c")
        try:
            pbg = parent.cget("bg")
        except Exception:
            pass
        super().__init__(parent, bg=pbg, bd=0, highlightthickness=0)
        self._bg = bg or Design.DARK["primary"]
        self._fg = fg
        self._icon = icon
        self._font = font or Design.FONT_BUTTON
        self._radius = radius
        self._command = command
        self._disabled = (state == "disabled")
        self._hover = False
        self._active = False
        self._padx = padx
        self._btn_height = height

        display = text
        if icon and not display.startswith(icon):
            display = f"{icon}  {display}"
        self._display = display

        f = tkfont.Font(font=self._font)
        measured = f.measure(display) + padx * 2 + 10
        self._btn_width = width if width else int(measured)
        self.configure(width=self._btn_width, height=self._btn_height)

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
            bg, fg = "#24304a", "#6b7d99"
        elif self._hover:
            bg, fg = Design.lighten(self._bg, 26), self._fg
        else:
            bg, fg = self._bg, self._fg
        r = min(self._radius, h // 2)
        round_rect(self, 1, 1, w - 1, h - 1, r, fill=bg, outline=bg)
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
    def __init__(self, parent, bg, parent_bg, radius=16, border=None, shadow=True):
        super().__init__(parent, bg=parent_bg, bd=0, highlightthickness=0)
        self._bg = bg
        self._radius = radius
        self._border = border or Design.lighten(bg, 12)
        self._shadow = Design.darken(parent_bg, 6) if shadow else parent_bg
        self.content = tk.Frame(self, bg=bg)
        self._win = self.create_window(10, 10, window=self.content, anchor="nw")
        self.bind("<Configure>", self._resize)

    def _resize(self, event):
        w, h = event.width, event.height
        self.itemconfigure(self._win, width=max(1, w - 20), height=max(1, h - 20))
        self.delete("decor")
        if self._shadow != self.cget("bg"):
            round_rect(self, 4, 5, w - 2, h - 2, self._radius,
                       fill=self._shadow, outline=self._shadow, tags="decor")
        round_rect(self, 2, 2, w - 4, h - 4, self._radius,
                   fill=self._bg, outline=self._border, width=1, tags="decor")
        self.tag_lower("decor")


# ======================================================================
# Spinner
# ======================================================================
class Spinner(tk.Canvas):
    def __init__(self, parent, size=20, color="#3b82f6", bg="#111a2e"):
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
# Window control button (custom drawn pill)
# ======================================================================
class WindowButton(tk.Canvas):
    def __init__(self, parent, glyph, color, command, bg, hover, width=38, height=30):
        super().__init__(parent, width=width, height=height,
                         bg=bg, bd=0, highlightthickness=0)
        self._glyph = glyph
        self._color = color
        self._bg = bg
        self._hover_bg = hover
        self._command = command
        self._over = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", lambda e: self._command())
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 2:
            return
        bg = self._hover_bg if self._over else self._bg
        round_rect(self, 1, 1, w - 1, h - 1, 8, fill=bg, outline=bg)
        self.create_text(w / 2, h / 2, text=self._glyph,
                         font=("Segoe UI", 12, "bold"), fill=self._color)

    def _enter(self, e):
        self._over = True
        self._draw()

    def _leave(self, e):
        self._over = False
        self._draw()

    def configure(self, **kwargs):
        if "bg" in kwargs:
            self._bg = kwargs.pop("bg")
            self._hover_bg = Design.lighten(self._bg, 14)
        if "fg" in kwargs:
            self._color = kwargs.pop("fg")
        tk.Canvas.configure(self, **kwargs)
        self._draw()


# ======================================================================
# Custom Title Bar
# ======================================================================
class CustomTitleBar(tk.Frame):
    def __init__(self, root, app, theme_getter):
        super().__init__(root, bg=theme_getter("header"), height=52)
        self.root = root
        self.app = app
        self.c = theme_getter
        self.pack(side="top", fill="x")
        self.root.overrideredirect(True)

        self._drag_x = 0
        self._drag_y = 0

        # Brand
        brand = tk.Frame(self, bg=self.c("header"))
        brand.pack(side="left", padx=(22, 0))

        icon_canvas = tk.Canvas(brand, width=30, height=30,
                                bg=self.c("header"), highlightthickness=0, bd=0)
        icon_canvas.pack(side="left", padx=(0, 12))
        round_rect(icon_canvas, 2, 2, 28, 28, 8,
                   fill=self.c("primary"), outline=self.c("primary"))
        icon_canvas.create_text(15, 15, text="🖨", font=("Segoe UI Symbol", 12), fill="#ffffff")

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

        # Window controls
        controls = tk.Frame(self, bg=self.c("header"))
        controls.pack(side="right", padx=(0, 14))
        hov = Design.lighten(self.c("header"), 18)
        self.btn_minimize = WindowButton(controls, "─", self.c("text_muted"),
                                         self.root.iconify, self.c("header"), hov)
        self.btn_maximize = WindowButton(controls, "□", self.c("text_muted"),
                                         self._toggle_maximize, self.c("header"), hov)
        self.btn_close = WindowButton(controls, "X", "#ffffff",
                                      self._on_close, self.c("danger"),
                                      Design.lighten(self.c("danger"), 20))
        for b in (self.btn_minimize, self.btn_maximize, self.btn_close):
            b.pack(side="left", padx=3, pady=10)

        for widget in (self, brand, text_frame, controls):
            widget.bind("<Button-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)

    def _start_drag(self, event):
        self._drag_x = event.x
        self._drag_y = event.y

    def _on_drag(self, event):
        x = self.root.winfo_x() + (event.x - self._drag_x)
        y = self.root.winfo_y() + (event.y - self._drag_y)
        self.root.geometry(f"+{x}+{y}")

    def _toggle_maximize(self):
        state = self.root.state()
        self.root.state("normal" if state == "zoomed" else "zoomed")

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
        hov = Design.lighten(header, 18)
        self.btn_minimize.configure(bg=header, fg=self.c("text_muted"))
        self.btn_maximize.configure(bg=header, fg=self.c("text_muted"))
        self.btn_close.configure(bg=self.c("danger"), fg="#ffffff")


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
                  bed_temp=60, nozzle_temp=200):
        if not STL_AVAILABLE:
            raise Exception("numpy-stl not installed. Cannot slice STL files.")

        self._stop = False
        self.log(f"Loading STL: {stl_path}")
        your_mesh = mesh.Mesh.from_file(stl_path)
        vectors = your_mesh.vectors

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
        self.root.geometry("1250x850")
        self.root.minsize(1000, 750)
        self.root.configure(bg=Design.DARK["bg"])

        self.dark_mode = True
        self.c = Design.DARK

        self.connection = BluetoothPrinterConnection()
        self.sender = GCodeSender(
            connection=self.connection,
            on_progress=self._on_progress,
            on_log=self._log,
        )
        self.connection.on_response_callback = self._on_response_received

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
        self.gcode_path = None
        self.lbl_preview_title = None

        self.ui_queue = []
        self.is_connecting = False
        self._slicing = False

        self.title_bar = CustomTitleBar(root, self, lambda k: self.c[k])
        self._build_ui()
        self._refresh_ports()
        self.root.after(100, self._poll_ui_queue)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self):
        self.root.configure(bg=self.c["bg"])

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox",
                        fieldbackground=self.c["card"],
                        background=self.c["card"],
                        foreground=self.c["text"],
                        arrowcolor=self.c["text_muted"],
                        borderwidth=0)
        style.configure("Horizontal.TProgressbar",
                        background=self.c["primary"],
                        troughcolor=self.c["card"],
                        borderwidth=0, thickness=7)

        # Tab bar
        self.tab_bar = tk.Frame(self.root, bg=self.c["bg"], height=54)
        self.tab_bar.pack(side="top", fill="x")
        self.tab_bar.pack_propagate(False)

        self.tab_divider = tk.Frame(self.root, bg=self.c["border"], height=1)
        self.tab_divider.pack(side="top", fill="x")

        self.tab_container = tk.Frame(self.root, bg=self.c["bg"])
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
                self.tab_bar,
                text=label,
                icon=icon,
                bg=self.c["card"],
                fg=self.c["text_muted"],
                font=Design.FONT_NAV,
                height=54,
                radius=0,
                parent_bg=self.c["bg"],
                padx=0,
            )
            btn.configure(width=max(220, self.root.winfo_width() // 4 - 4))
            btn.pack(side="left", fill="both", expand=True)

            frame = tk.Frame(self.tab_container, bg=self.c["bg"])
            frame.place(x=0, y=0, relwidth=1, relheight=1)
            setattr(self, f"tab_{name}", frame)
            builder()

            self.tabs.append({"name": name, "btn": btn, "frame": frame})
            btn._command = lambda n=name: self._switch_tab(n)

        self._switch_tab("home")
        self.root.after(200, self._resize_tabs)
        self.root.bind("<Configure>", self._on_window_resize)

    def _resize_tabs(self):
        if not hasattr(self, "tabs") or not self.tabs:
            return
        w = self.tab_bar.winfo_width()
        if w < 10:
            return
        each = w // len(self.tabs)
        for tab in self.tabs:
            tab["btn"].configure(width=each - 4)

    def _on_window_resize(self, event):
        if event.widget is self.root:
            self._resize_tabs()

    def _switch_tab(self, name):
        for tab in self.tabs:
            active = tab["name"] == name
            if active:
                tab["frame"].place(x=0, y=0, relwidth=1, relheight=1)
                tab["btn"].configure(bg=self.c["primary"], fg="#ffffff")
                tab["btn"].set_active(True)
            else:
                tab["frame"].place_forget()
                tab["btn"].configure(bg=self.c["card"], fg=self.c["text_muted"])
                tab["btn"].set_active(False)

    def _toggle_theme(self):
        self.dark_mode = not self.dark_mode
        self.c = Design.DARK if self.dark_mode else Design.LIGHT
        self.title_bar.refresh_theme()
        self._rebuild_ui()

    def _rebuild_ui(self):
        for widget in self.root.winfo_children():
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
                           radius=16)
        card.pack(fill="both", expand=True, padx=padx, pady=pady)
        return card.content

    def _section(self, parent, title, subtitle=None):
        container = tk.Frame(parent, bg=self.c["surface"])
        bar = tk.Frame(container, bg=self.c["primary"], width=3, height=18)
        bar.pack(side="left", padx=(0, 12), pady=2)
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

        header = self._section(inner, "Bluetooth Connection", "Pair your ESP32 and start printing")
        header.pack(anchor="w", pady=(0, 26))

        row1 = tk.Frame(inner, bg=self.c["surface"])
        row1.pack(fill="x", pady=(0, 12))
        tk.Label(row1, text="COM Port", bg=self.c["surface"],
                 fg=self.c["text_soft"], font=Design.FONT_BODY).pack(side="left", padx=(0, 12))
        self.combo_ports = ttk.Combobox(row1, width=18, state="readonly", font=Design.FONT_BODY)
        self.combo_ports.pack(side="left", padx=(0, 24))
        tk.Label(row1, text="Baud", bg=self.c["surface"],
                 fg=self.c["text_soft"], font=Design.FONT_BODY).pack(side="left", padx=(0, 12))
        self.entry_baud = tk.Entry(row1, width=9, font=Design.FONT_BODY,
                                   bg=self.c["card"], fg=self.c["text"],
                                   insertbackground=self.c["text"],
                                   relief="flat", bd=0, highlightthickness=1,
                                   highlightbackground=self.c["border"],
                                   highlightcolor=self.c["primary"])
        self.entry_baud.insert(0, "115200")
        self.entry_baud.pack(side="left")

        row2 = tk.Frame(inner, bg=self.c["surface"])
        row2.pack(fill="x", pady=26)
        self.btn_refresh = RoundedButton(row2, text="Refresh Ports",
                                         command=self._refresh_ports,
                                         bg=self.c["card"], fg=self.c["text"],
                                         icon="🔄", height=42, radius=10)
        self.btn_refresh.pack(side="left", padx=(0, 12))
        self.btn_connect = RoundedButton(row2, text="Connect",
                                         command=self._toggle_connect,
                                         bg=self.c["primary"], fg="#ffffff",
                                         icon="🔌", height=42, radius=10)
        self.btn_connect.pack(side="left")
        self.spinner = Spinner(row2, color=self.c["success"], bg=self.c["surface"])
        self.spinner.pack(side="left", padx=14)
        self.spinner.stop()

        status_frame = tk.Frame(inner, bg=self.c["card"], height=44)
        status_frame.pack(fill="x", pady=(0, 10))
        status_frame.pack_propagate(False)
        self.lbl_status = tk.Label(status_frame, text="●  Disconnected",
                                   bg=self.c["card"], fg=self.c["danger"],
                                   font=("Segoe UI", 10, "bold"))
        self.lbl_status.pack(side="left", padx=16)
        self.lbl_stats = tk.Label(status_frame, text="Available ports: scanning...",
                                  bg=self.c["card"], fg=self.c["text_muted"],
                                  font=Design.FONT_SMALL)
        self.lbl_stats.pack(side="right", padx=16)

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

    # ------------------------------------------------------------------
    # Tab: Upload
    # ------------------------------------------------------------------
    def _build_upload_tab(self):
        card = self._create_card(self.tab_upload, padx=36, pady=28)
        inner = tk.Frame(card, bg=self.c["surface"])
        inner.pack(fill="both", expand=True, padx=26, pady=24)

        header = self._section(inner, "Upload File", "STL, OBJ, 3MF, G-code or images")
        header.pack(anchor="w", pady=(0, 22))

        btn_row = tk.Frame(inner, bg=self.c["surface"])
        btn_row.pack(anchor="w", pady=(0, 14))
        self.btn_browse = RoundedButton(btn_row, text="Browse File",
                                        command=self._browse_unified,
                                        bg=self.c["primary"], fg="#ffffff",
                                        icon="📁", height=44, radius=10)
        self.btn_browse.pack(side="left", padx=(0, 12))
        self.btn_clear = RoundedButton(btn_row, text="Clear",
                                       command=self._clear_file,
                                       bg=self.c["card"], fg=self.c["text"],
                                       icon="🗑️", height=44, radius=10,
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
        preview.configure(width=360, height=190)
        preview.pack_propagate(False)
        self.canvas_image = tk.Canvas(preview, width=360, height=190,
                                      bg=self.c["card"], highlightthickness=0, bd=0)
        self.canvas_image.pack(fill="both", expand=True)

        tk.Frame(inner, bg=self.c["border"], height=1).pack(fill="x", pady=(6, 20))

        header = self._section(inner, "Convert to G-code", "Slice models with the built-in slicer")
        header.pack(anchor="w", pady=(0, 14))

        slicer_row = tk.Frame(inner, bg=self.c["surface"])
        slicer_row.pack(anchor="w")
        self.btn_slice = RoundedButton(slicer_row, text="Slice to G-code",
                                       command=self._start_slicing,
                                       bg=self.c["card"], fg=self.c["text"],
                                       icon="🔄", height=40, radius=10,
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
        self.info_panel = tk.Frame(self.preview_main, bg=self.c["surface"], width=290)
        self.info_panel.pack(side="left", fill="y")
        self.info_panel.pack_propagate(False)

        head = tk.Frame(self.info_panel, bg=self.c["surface"])
        head.pack(fill="x", padx=24, pady=(26, 16))
        tk.Label(head, text="MODEL INFO", bg=self.c["surface"],
                 fg=self.c["primary"], font=("Segoe UI", 10, "bold")).pack(anchor="w")

        self.info_card = tk.Frame(self.info_panel, bg=self.c["card"],
                                  highlightbackground=self.c["border"],
                                  highlightthickness=1, bd=0)
        self.info_card.pack(fill="x", padx=24, pady=(0, 20))
        self.info_card.pack_propagate(False)
        self.info_card.configure(height=210)

        self.lbl_model_name = tk.Label(self.info_card, text="obj_1_Ninja Pen Holder.stl",
                                       bg=self.c["card"], fg=self.c["text"],
                                       font=("Segoe UI", 11, "bold"))
        self.lbl_model_name.pack(anchor="w", padx=18, pady=(18, 8))
        self.lbl_model_dims = tk.Label(self.info_card, text="Dimensions: -- × -- × -- mm",
                                       bg=self.c["card"], fg=self.c["text_soft"],
                                       font=Design.FONT_SMALL)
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
                                       font=("Segoe UI", 8), wraplength=240, justify="left")
        self.lbl_model_warn.pack(anchor="w", padx=18, pady=(0, 16))

        # Center viewer
        self.viewer_panel = tk.Frame(self.preview_main, bg=self.c["surface"])
        self.viewer_panel.pack(side="left", fill="both", expand=True)

        self.viewer_header = tk.Frame(self.viewer_panel, bg=self.c["surface"], height=42)
        self.viewer_header.pack(fill="x")
        self.viewer_header.pack_propagate(False)
        self.lbl_viewer_file = tk.Label(self.viewer_header, text="No model",
                                        bg=self.c["surface"], fg=self.c["text_muted"],
                                        font=("Segoe UI", 10))
        self.lbl_viewer_file.pack(side="left", padx=22, pady=10)

        self.plot_frame = tk.Frame(self.viewer_panel, bg=self.c["surface"],
                                   highlightbackground=self.c["border"],
                                   highlightthickness=1, bd=0)
        self.plot_frame.pack(fill="both", expand=True)

        if MPL_AVAILABLE:
            self.fig = Figure(figsize=(8, 6), dpi=80, facecolor=self.c["surface"])
            self.ax = self.fig.add_subplot(111, projection="3d")
            self.ax.set_facecolor(self.c["surface"])
            self.ax.grid(False)
            self.ax.xaxis.pane.fill = False
            self.ax.yaxis.pane.fill = False
            self.ax.zaxis.pane.fill = False
            self.canvas_3d = FigureCanvasTkAgg(self.fig, master=self.plot_frame)
            self.canvas_3d.draw()
            self.canvas_3d.get_tk_widget().pack(fill="both", expand=True)
            self._draw_empty_volume()

            self.viewer_ctrl = tk.Frame(self.viewer_panel, bg=self.c["card"], height=44)
            self.viewer_ctrl.pack(fill="x", side="bottom")
            self.viewer_ctrl.pack_propagate(False)
            ctrl = tk.Frame(self.viewer_ctrl, bg=self.c["card"])
            ctrl.pack(side="left", padx=18, pady=5)
            self.btn_rotate = RoundedButton(ctrl, text="Rotate", command=self._rotate_3d,
                                            bg=self.c["card"], fg=self.c["text"],
                                            icon="🔄", height=32, radius=8)
            self.btn_rotate.pack(side="left", padx=(0, 10))
            self.btn_reset = RoundedButton(ctrl, text="Reset", command=self._reset_3d,
                                           bg=self.c["card"], fg=self.c["text"],
                                           icon="🔁", height=32, radius=8)
            self.btn_reset.pack(side="left")

            self.gizmo_frame = tk.Frame(self.viewer_panel, bg=self.c["surface"], width=96, height=96)
            self.gizmo_frame.place(relx=1.0, rely=1.0, anchor="se", x=-14, y=-56)
            self.gizmo_frame.pack_propagate(False)
            for label, color in [("X", "#ef4444"), ("Y", "#22c55e"), ("Z", "#3b82f6")]:
                b = tk.Button(self.gizmo_frame, text=label, bg=color, fg="#ffffff",
                              font=("Segoe UI", 9, "bold"), bd=0, relief="flat",
                              width=3, height=1, cursor="hand2")
                b.pack(side="left", padx=2, pady=2)
        else:
            tk.Label(self.plot_frame, text="Install matplotlib for 3D preview",
                     bg=self.c["surface"], fg=self.c["danger"],
                     font=Design.FONT_BODY).pack(expand=True)

        # Right controls
        self.controls_panel = tk.Frame(self.preview_main, bg=self.c["surface"], width=86)
        self.controls_panel.pack(side="right", fill="y")
        self.controls_panel.pack_propagate(False)
        tk.Label(self.controls_panel, text="VIEW", bg=self.c["surface"],
                 fg=self.c["primary"], font=("Segoe UI", 10, "bold")).pack(
                     anchor="w", padx=16, pady=(26, 16))
        for icon, label, cmd in [("🔍", "Zoom", self._noop), ("⬌", "Pan", self._noop),
                                 ("🔄", "Orbit", self._noop), ("🏠", "Home", self._reset_3d),
                                 ("⚙", "Settings", self._noop)]:
            bf = tk.Frame(self.controls_panel, bg=self.c["surface"])
            bf.pack(fill="x", padx=12, pady=6)
            tk.Button(bf, text=icon, bg=self.c["card"], fg=self.c["text"],
                      font=("Segoe UI", 12), bd=0, relief="flat",
                      cursor="hand2", width=3, height=1, command=cmd).pack(side="left")
            tk.Label(bf, text=label, bg=self.c["surface"], fg=self.c["text_muted"],
                     font=("Segoe UI", 9)).pack(side="left", padx=(8, 0))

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

        file_frame = tk.Frame(inner, bg=self.c["card"], height=46)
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
                                       icon="▶️", height=44, radius=10)
        self.btn_start.pack(side="left", padx=(0, 10))
        self.btn_stop = RoundedButton(btn_row, text="Stop", command=self._stop_print,
                                      bg=self.c["danger"], fg="#ffffff",
                                      icon="⏹", height=44, radius=10, state="disabled")
        self.btn_stop.pack(side="left", padx=(0, 10))
        self.btn_pause = RoundedButton(btn_row, text="Pause", command=self._pause_print,
                                       bg=self.c["warning"], fg="#ffffff",
                                       icon="⏸", height=44, radius=10, state="disabled")
        self.btn_pause.pack(side="left", padx=(0, 10))
        self.btn_resume = RoundedButton(btn_row, text="Resume", command=self._resume_print,
                                        bg=self.c["primary"], fg="#ffffff",
                                        icon="▶", height=44, radius=10, state="disabled")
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
                                                height=38, radius=9)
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
    def _browse_unified(self):
        filepath = filedialog.askopenfilename(
            title="Select File",
            filetypes=[
                ("All supported files", "*.stl *.obj *.3mf *.gcode *.png *.jpg *.jpeg *.bmp *.gif"),
                ("3D Models", "*.stl *.obj *.3mf"),
                ("G-code files", "*.gcode"),
                ("Image files", "*.png *.jpg *.jpeg *.bmp *.gif"),
                ("All files", "*.*"),
            ],
        )
        if not filepath:
            return

        self.uploaded_file_path = filepath
        self.uploaded_file = os.path.basename(filepath)
        self.lbl_upload_file.configure(text=self.uploaded_file)
        self.lbl_print_file.configure(text=self.uploaded_file)
        self.btn_clear.set_disabled(False)
        self.btn_slice.set_disabled(False)
        self._log(f"File selected: {filepath}")

        ext = os.path.splitext(filepath)[1].lower()

        if ext in (".png", ".jpg", ".jpeg", ".bmp", ".gif") and PIL_AVAILABLE:
            try:
                img = Image.open(filepath)
                img.thumbnail((340, 180))
                self.uploaded_image = img
                self.image_tk = ImageTk.PhotoImage(img)
                self.canvas_image.delete("all")
                self.canvas_image.create_image(180, 95, image=self.image_tk)
            except Exception as e:
                messagebox.showerror("Error", f"Failed to load image: {e}")

        if ext == ".stl" and STL_AVAILABLE:
            try:
                self.stl_mesh = mesh.Mesh.from_file(filepath)
                self.stl_filename = filepath
                self._log(f"STL loaded: {filepath} ({len(self.stl_mesh.vectors)} triangles)")
                self._switch_tab("preview")
                self.lbl_viewer_file.configure(text=os.path.basename(filepath))
                self._draw_stl_model()
            except Exception as e:
                messagebox.showerror("Error", f"Failed to load STL: {e}")

        if ext == ".gcode":
            self.gcode_path = filepath
            self._log(f"G-code loaded: {filepath}")

    def _clear_file(self):
        self.uploaded_file = None
        self.uploaded_file_path = None
        self.uploaded_image = None
        self.image_tk = None
        self.stl_mesh = None
        self.stl_filename = None
        self.gcode_path = None
        self.lbl_upload_file.configure(text="No file selected")
        self.lbl_print_file.configure(text="None")
        self.btn_clear.set_disabled(True)
        self.btn_slice.set_disabled(True)
        self.lbl_slice_info.configure(text="Select a model file to enable slicing.")
        self.canvas_image.delete("all")
        self._draw_empty_volume()
        self.lbl_model_name.configure(text="No model loaded")
        self.lbl_model_dims.configure(text="Dimensions: -- × -- × -- mm")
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
            )
            self.root.after(0, self._slicing_finished, success, output_path)
        except Exception as e:
            self.root.after(0, self._slicing_error, str(e))

    def _on_slice_progress(self, pct):
        self.root.after(0, self._update_slice_progress, pct)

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
    def _refresh_ports(self):
        ports = self.connection.list_available_ports()
        self.combo_ports["values"] = ports
        if ports:
            self.combo_ports.set(ports[0])
        ports_text = f"Available ports: {', '.join(ports) if ports else 'None'}"
        self.lbl_stats.configure(text=ports_text)

    def _toggle_connect(self):
        if self.connection.is_connected():
            self._disconnect()
        else:
            self._connect()

    def _connect(self):
        port = self.combo_ports.get()
        if not port:
            messagebox.showerror("Error", "No COM port selected")
            return
        try:
            baud = int(self.entry_baud.get())
        except ValueError:
            messagebox.showerror("Error", "Invalid baud rate")
            return

        self.is_connecting = True
        self.spinner.start()
        self.btn_connect.set_disabled(True)
        self.lbl_status.configure(text="●  Connecting...", fg=self.c["text_soft"])
        self.root.update()

        def do_connect():
            success, message = self.connection.connect(port, baudrate=baud)
            self.root.after(0, lambda: self._connect_finished(success, message))

        threading.Thread(target=do_connect, daemon=True).start()

    def _connect_finished(self, success, message):
        self.is_connecting = False
        self.spinner.stop()
        self.btn_connect.set_disabled(False)
        if success:
            self.btn_connect.configure(text="Disconnect", bg=self.c["danger"],
                                        icon="🔌")
            self.lbl_status.configure(text="●  Connected", fg=self.c["success"])
            self._log(message)
            self.connection.send("M105")
        else:
            self.btn_connect.configure(text="Connect", bg=self.c["primary"],
                                        icon="🔌")
            self.lbl_status.configure(text="●  Connection failed", fg=self.c["danger"])
            self._log(message)
            messagebox.showerror("Connection Failed", message)

    def _disconnect(self):
        self.sender.stop()
        success, message = self.connection.disconnect()
        self.btn_connect.configure(text="Connect", bg=self.c["primary"], icon="🔌")
        self.lbl_status.configure(text="●  Disconnected", fg=self.c["danger"])
        self._log(message)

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
        self.root.after(0, self._print_finished, success)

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
        self.root.after(100, self._poll_ui_queue)

    def _log(self, message):
        self.txt_log.insert(tk.END, message + "\n")
        self.txt_log.see(tk.END)

    # ------------------------------------------------------------------
    # 3D Preview
    # ------------------------------------------------------------------
    def _draw_empty_volume(self):
        if not MPL_AVAILABLE:
            return
        self.ax.clear()
        self.ax.set_facecolor(self.c["surface"])
        r = [-1, 1]
        for s, e in combinations(np.array(list(product(r, r, r))), 2):
            if np.sum(np.abs(s - e)) == r[1] - r[0]:
                self.ax.plot3D(*zip(s, e), color="#2d3d5c", alpha=0.3, linewidth=0.7)
        self.ax.set_xlabel("X", color=self.c["text_soft"], fontsize=7)
        self.ax.set_ylabel("Y", color=self.c["text_soft"], fontsize=7)
        self.ax.set_zlabel("Z", color=self.c["text_soft"], fontsize=7)
        self.ax.tick_params(colors=self.c["text_soft"], labelsize=6)
        self.ax.set_xlim([-1.5, 1.5])
        self.ax.set_ylim([-1.5, 1.5])
        self.ax.set_zlim([-1.5, 1.5])
        self.ax.set_title("Print Volume", color=self.c["text_soft"], fontsize=9)
        self.ax.grid(False)
        self.canvas_3d.draw_idle()

    def _draw_stl_model(self):
        if not MPL_AVAILABLE or self.stl_mesh is None:
            return
        vectors = self.stl_mesh.vectors
        tri_count = len(vectors)
        max_preview_tris = 8000
        if tri_count > max_preview_tris:
            step = max(1, tri_count // max_preview_tris)
            vectors = vectors[::step]

        lines = []
        for tri in vectors:
            lines.append([tri[0], tri[1]])
            lines.append([tri[1], tri[2]])
            lines.append([tri[2], tri[0]])
        lines = np.array(lines)

        self.ax.clear()
        self.ax.set_facecolor(self.c["surface"])
        self.ax.grid(False)
        self.ax.xaxis.pane.fill = False
        self.ax.yaxis.pane.fill = False
        self.ax.zaxis.pane.fill = False

        collection = Line3DCollection(lines, colors=self.c["primary"],
                                      linewidths=0.8, alpha=0.85)
        self.ax.add_collection3d(collection)

        all_points = self.stl_mesh.vectors.reshape(-1, 3)
        if len(all_points) > 0:
            min_pt = all_points.min(axis=0)
            max_pt = all_points.max(axis=0)
            dims = max_pt - min_pt
            center = all_points.mean(axis=0)
            scale = max(dims) / 2 + 0.1
            self.ax.set_xlim([center[0] - scale, center[0] + scale])
            self.ax.set_ylim([center[1] - scale, center[1] + scale])
            self.ax.set_zlim([center[2] - scale, center[2] + scale])

            self.lbl_model_name.configure(
                text=os.path.basename(self.stl_filename) if self.stl_filename else "Model")
            self.lbl_model_dims.configure(
                text=f"Dimensions: {dims[0]:.2f} × {dims[1]:.2f} × {dims[2]:.2f} mm")
            self.lbl_model_tris.configure(text=f"Triangles: {tri_count:,}")
            self.lbl_model_unit.configure(text="Source unit: mm")
            if tri_count > 1000000:
                self.lbl_model_status.configure(text="NOT CHECKED", fg=self.c["warning"])
                self.lbl_model_warn.configure(
                    text=f"At {tri_count:,} triangles this file may be slow to render.")
            else:
                self.lbl_model_status.configure(text="CHECKED", fg=self.c["success"])
                self.lbl_model_warn.configure(text="Model is ready for slicing and printing.")
            self.lbl_viewer_file.configure(
                text=os.path.basename(self.stl_filename) if self.stl_filename else "Model")

        self.ax.set_xlabel("X", color=self.c["text_soft"], fontsize=7)
        self.ax.set_ylabel("Y", color=self.c["text_soft"], fontsize=7)
        self.ax.set_zlabel("Z", color=self.c["text_soft"], fontsize=7)
        self.ax.tick_params(colors=self.c["text_soft"], labelsize=6)
        name = os.path.basename(self.stl_filename) if self.stl_filename else "Model"
        self.ax.set_title(f"STL: {name}", color=self.c["text_soft"], fontsize=9)
        self.canvas_3d.draw_idle()

    def _rotate_3d(self):
        if not MPL_AVAILABLE or not hasattr(self, "ax"):
            return
        azim = getattr(self.ax, "azim", -60)
        self.ax.view_init(elev=20, azim=(azim + 30) % 360)
        self.canvas_3d.draw_idle()

    def _reset_3d(self):
        if not MPL_AVAILABLE or not hasattr(self, "ax"):
            return
        self.ax.view_init(elev=20, azim=-60)
        if self.stl_mesh is not None:
            self._draw_stl_model()
        else:
            self._draw_empty_volume()
        self.canvas_3d.draw_idle()


def main():
    root = tk.Tk()
    app = PrinterApp(root)
    root.protocol("WM_DELETE_WINDOW", lambda: (app._disconnect(), root.destroy()))
    root.mainloop()


if __name__ == "__main__":
    main()
