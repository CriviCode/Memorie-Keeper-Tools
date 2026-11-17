#!/usr/bin/env python3
"""
Auto Screenshot Tool - capture a section of your screen N times at a set interval.

Setup (once):
    pip install mss

Run:
    py screenshot_tool.py

How to use:
    1. Click "Select area" and drag a rectangle over the part of the screen you want.
       (Press Esc to cancel the selection.)
    2. Set how many screenshots, the delay after each one (time to change the page),
       and an optional start delay. The window shows a live countdown.
       Use 0 screenshots to keep going until you press Stop.
    3. Choose the folder to save into, then press Start.
"""

import ctypes
import sys
import time
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import mss
import mss.tools

# Make Windows report real pixel coordinates on scaled (high-DPI) displays,
# so the selected area matches what gets captured.
if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


NO_KEY = "Nothing (I'll turn the page myself)"
# name -> (virtual-key code, is_extended_key)
KEYS = {
    NO_KEY: None,
    "Right arrow": (0x27, True),
    "Down arrow": (0x28, True),
    "Page Down": (0x22, True),
    "Space": (0x20, False),
    "Enter": (0x0D, False),
}


def press_key(name):
    """Tap a key in whichever window currently has focus (Windows only)."""
    spec = KEYS.get(name)
    if not spec or sys.platform != "win32":
        return
    vk, extended = spec
    flags = 0x1 if extended else 0x0  # KEYEVENTF_EXTENDEDKEY
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, flags, 0)         # key down
    user32.keybd_event(vk, 0, flags | 0x2, 0)   # key up


class RegionSelector:
    """Full-screen translucent overlay; drag to choose a rectangle."""

    def __init__(self, root, on_done):
        self.on_done = on_done
        with mss.mss() as sct:
            v = sct.monitors[0]  # the whole virtual screen (all monitors)
        self.left, self.top, self.w, self.h = v["left"], v["top"], v["width"], v["height"]

        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.geometry(f"{self.w}x{self.h}{self.left:+d}{self.top:+d}")
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.3)
        self.win.configure(bg="black", cursor="crosshair")

        self.canvas = tk.Canvas(self.win, bg="black", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.rect = None
        self.start = None

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.win.bind("<Escape>", lambda e: self.close(None))
        self.win.lift()
        self.win.focus_force()

    def on_press(self, e):
        self.start = (e.x_root, e.y_root)
        if self.rect:
            self.canvas.delete(self.rect)
        self.rect = self.canvas.create_rectangle(0, 0, 0, 0, outline="red", width=2)

    def on_drag(self, e):
        if not self.start:
            return
        x0, y0 = self.start
        self.canvas.coords(
            self.rect,
            x0 - self.left, y0 - self.top,
            e.x_root - self.left, e.y_root - self.top,
        )

    def on_release(self, e):
        if not self.start:
            return
        x0, y0 = self.start
        x1, y1 = e.x_root, e.y_root
        left, right = sorted((x0, x1))
        top, bottom = sorted((y0, y1))
        if right - left < 5 or bottom - top < 5:
            self.close(None)
            return
        self.close({"left": left, "top": top, "width": right - left, "height": bottom - top})

    def close(self, region):
        self.win.destroy()
        self.on_done(region)


class App:
    def __init__(self, root):
        self.root = root
        root.title("Auto Screenshot Tool")
        root.resizable(False, False)
        root.report_callback_exception = self.show_error

        self.region = None
        self.running = False
        self.after_id = None
        self.taken = 0

        default_dir = Path.home() / "Pictures" / "AutoScreenshots"
        self.count_var = tk.StringVar(value="10")
        self.interval_var = tk.StringVar(value="5")
        self.delay_var = tk.StringVar(value="3")
        self.folder_var = tk.StringVar(value=str(default_dir))
        self.prefix_var = tk.StringVar(value="")
        self.start_var = tk.StringVar(value="A1")
        self.start_index = 0
        self.key_var = tk.StringVar(value=NO_KEY)
        self.status_prefix = ""
        self.minimize_var = tk.BooleanVar(value=False)
        self.region_var = tk.StringVar(value="No area selected")
        self.status_var = tk.StringVar(value="Ready.")

        pad = {"padx": 8, "pady": 4}
        frm = ttk.Frame(root, padding=10)
        frm.grid(sticky="nsew")

        ttk.Button(frm, text="Select area", command=self.select_area).grid(row=0, column=0, sticky="w", **pad)
        ttk.Label(frm, textvariable=self.region_var).grid(row=0, column=1, columnspan=2, sticky="w", **pad)

        ttk.Label(frm, text="Number of screenshots (0 = until Stop):").grid(row=1, column=0, sticky="w", **pad)
        ttk.Entry(frm, textvariable=self.count_var, width=10).grid(row=1, column=1, sticky="w", **pad)

        ttk.Label(frm, text="Delay after each screenshot (seconds):").grid(row=2, column=0, sticky="w", **pad)
        ttk.Entry(frm, textvariable=self.interval_var, width=10).grid(row=2, column=1, sticky="w", **pad)

        ttk.Label(frm, text="Start delay (seconds):").grid(row=3, column=0, sticky="w", **pad)
        ttk.Entry(frm, textvariable=self.delay_var, width=10).grid(row=3, column=1, sticky="w", **pad)

        ttk.Label(frm, text="Save to folder:").grid(row=4, column=0, sticky="w", **pad)
        ttk.Entry(frm, textvariable=self.folder_var, width=38).grid(row=4, column=1, sticky="w", **pad)
        ttk.Button(frm, text="Browse...", command=self.browse).grid(row=4, column=2, **pad)

        ttk.Label(frm, text="File names (A1-A9, B1-B9 ... Z9):").grid(row=5, column=0, sticky="w", **pad)
        names = ttk.Frame(frm)
        names.grid(row=5, column=1, columnspan=2, sticky="w")
        ttk.Label(names, text="Start at").pack(side="left", padx=(8, 4))
        ttk.Entry(names, textvariable=self.start_var, width=6).pack(side="left")
        ttk.Label(names, text="  Prefix (optional)").pack(side="left", padx=(8, 4))
        ttk.Entry(names, textvariable=self.prefix_var, width=10).pack(side="left")

        ttk.Label(frm, text="After each screenshot, press:").grid(row=6, column=0, sticky="w", **pad)
        ttk.Combobox(
            frm, textvariable=self.key_var, values=list(KEYS.keys()), state="readonly", width=34
        ).grid(row=6, column=1, columnspan=2, sticky="w", **pad)
        ttk.Label(
            frm,
            text="(A key press goes to whatever window has focus. During the start delay, "
                 "click the page you're capturing.)",
            foreground="#777",
        ).grid(row=7, column=0, columnspan=3, sticky="w", **pad)

        ttk.Checkbutton(
            frm, text="Minimize this window while capturing (restore it from the taskbar to Stop)",
            variable=self.minimize_var,
        ).grid(row=8, column=0, columnspan=3, sticky="w", **pad)

        btns = ttk.Frame(frm)
        btns.grid(row=9, column=0, columnspan=3, pady=8)
        self.start_btn = ttk.Button(btns, text="Start", command=self.start)
        self.start_btn.pack(side="left", padx=6)
        self.stop_btn = ttk.Button(btns, text="Stop", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=6)

        ttk.Label(frm, textvariable=self.status_var, foreground="#555").grid(
            row=10, column=0, columnspan=3, sticky="w", **pad
        )

    def show_error(self, exc, val, tb):
        """Show any error in a pop-up instead of silently closing the app."""
        import traceback
        text = "".join(traceback.format_exception(exc, val, tb))
        try:
            self.root.deiconify()
        except Exception:
            pass
        messagebox.showerror("Something went wrong", text[-1500:])

    # ---------- UI actions ----------
    def browse(self):
        d = filedialog.askdirectory(initialdir=self.folder_var.get() or str(Path.home()))
        if d:
            self.folder_var.set(d)

    def select_area(self):
        if self.running:
            return
        try:
            # The overlay covers the whole screen, so the main window stays open underneath.
            RegionSelector(self.root, self.area_selected)
        except Exception as e:
            self.root.deiconify()
            messagebox.showerror("Select area failed", f"{type(e).__name__}: {e}")

    def area_selected(self, region):
        self.root.deiconify()
        if region:
            self.region = region
            self.region_var.set(
                f"{region['width']} x {region['height']} px at ({region['left']}, {region['top']})"
            )
            self.status_var.set("Area selected. Ready.")
        else:
            self.status_var.set("Selection cancelled.")

    def _read_inputs(self):
        if not self.region:
            raise ValueError("Select an area first.")
        try:
            count = int(self.count_var.get())
            interval = float(self.interval_var.get())
            delay = float(self.delay_var.get())
        except ValueError:
            raise ValueError("Count, interval and delay must be numbers.")
        if count < 0:
            raise ValueError("Number of screenshots can't be negative.")
        if interval < 0.1:
            raise ValueError("Interval must be at least 0.1 seconds.")
        if delay < 0:
            raise ValueError("Start delay can't be negative.")
        folder = Path(self.folder_var.get()).expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        start = self.start_var.get().strip().upper()
        if len(start) != 2 or not ("A" <= start[0] <= "Z") or start[1] not in "123456789":
            raise ValueError("'Start at' must look like A1, B5, Z9 (a letter A-Z, then a number 1-9).")
        self.start_index = (ord(start[0]) - 65) * 9 + int(start[1]) - 1
        prefix = self.prefix_var.get().strip()
        return count, interval, delay, folder, prefix

    # ---------- capture loop ----------
    def start(self):
        try:
            self.count, self.interval, delay, self.folder, self.prefix = self._read_inputs()
        except Exception as e:
            messagebox.showerror("Can't start", str(e))
            return

        self.running = True
        self.taken = 0
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.status_prefix = "Starting."
        if self.minimize_var.get():
            self.root.iconify()
        self.wait_until(time.monotonic() + delay, self.tick, "First screenshot")

    def tick(self):
        if not self.running:
            return
        try:
            self.capture()
        except Exception as e:
            self.finish(f"Stopped after an error: {e}")
            return
        self.taken += 1
        total = self.count if self.count else "∞"
        self.status_prefix = f"Captured {self.taken} / {total}."

        if self.count and self.taken >= self.count:
            self.finish(f"Done. Saved {self.taken} screenshots to {self.folder}")
            return

        # screenshot taken -> go to the next page (optional) -> wait -> next screenshot
        press_key(self.key_var.get())
        self.wait_until(time.monotonic() + self.interval, self.tick, "Next screenshot")

    def wait_until(self, target, then, label):
        """Count down to `target`, showing the time left, then call `then`."""
        if not self.running:
            return
        remaining = target - time.monotonic()
        if remaining <= 0:
            then()
            return
        self.status_var.set(f"{self.status_prefix} {label} in {remaining:.1f}s")
        self.after_id = self.root.after(100, lambda: self.wait_until(target, then, label))

    def next_name(self):
        """A1..A9, B1..B9 ... Z1..Z9, then A1_r2 ... for a second round."""
        idx = self.start_index + self.taken
        round_no = idx // 234 + 1  # 26 letters x 9 numbers = 234 names per round
        idx %= 234
        name = f"{chr(65 + idx // 9)}{idx % 9 + 1}"
        return name if round_no == 1 else f"{name}_r{round_no}"

    def capture(self):
        name = self.next_name()
        path = self.folder / f"{self.prefix}{name}.png"
        n = 2
        while path.exists():  # never overwrite an existing screenshot
            path = self.folder / f"{self.prefix}{name}_{n}.png"
            n += 1
        with mss.mss() as sct:
            shot = sct.grab(self.region)
            mss.tools.to_png(shot.rgb, shot.size, output=str(path))

    def stop(self):
        self.finish(f"Stopped. Saved {self.taken} screenshots to {self.folder}")

    def finish(self, message):
        self.running = False
        if self.after_id:
            self.root.after_cancel(self.after_id)
            self.after_id = None
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self.status_var.set(message)
        self.root.deiconify()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
