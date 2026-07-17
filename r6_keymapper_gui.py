"""
R6 SIEGE KEYMAPPER BUILDER - GUI VERSION (tkinter)

- Shows the full R6 Mobile button checklist in a table.
- Select a row, click "Capture Tap", then tap the button on your phone
  (read via `adb shell getevent`).
- Click "Set Key" and simply press the keyboard key / click the mouse
  button you want to assign (no admin-privileged `keyboard` library
  needed - tkinter captures the input itself).
- Output format matches QtScrcpy's official sample keymaps
  (gameforpeace.json): ADS is a normal RightButton click node, and
  UI screens (Scoreboard, Drone view) use switchMap: true so the
  mouse returns to cursor mode when they open.
- Click "Save JSON" to write the QtScrcpy keymap file.

Requires: Python 3 with tkinter (bundled on Windows), adb in ADB_PATH.
"""

import subprocess
import threading
import queue
import json
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

# ============================================================
#  DEFAULT CONFIGURATION (editable in the GUI)
# ============================================================

DEFAULT_SCREEN_W = 1080
DEFAULT_SCREEN_H = 2400
DEFAULT_OUTPUT = os.path.join(os.path.expanduser("~"), "Desktop", "r6_keymap.json")
DEFAULT_DEVICE = "/dev/input/event2"
ADB_PATH = ""  # folder containing adb.exe; leave empty if adb is already on PATH
SWITCH_KEY = "Key_QuoteLeft"   # '~' toggles the keymap in QtScrcpy
TAP_TIMEOUT = 15               # seconds to wait for a tap

if ADB_PATH:
    os.environ["PATH"] += os.pathsep + ADB_PATH

MOUSE_BUTTONS = ["LeftButton", "RightButton", "MiddleButton",
                 "BackButton", "ForwardButton"]

# (name, suggested key, is_joystick, switch_map)
# switch_map=True: pressing the key opens a UI screen, so QtScrcpy
# releases the mouse back to normal cursor mode (like the official
# sample does for map/backpack/menus).
R6_PRESET = [
    ("Movement Joystick",   None,           True,  False),
    ("Fire",                "LeftButton",   False, False),
    ("ADS / Scope (aim)",   "RightButton",  False, False),
    ("Reload",              "Key_R",        False, False),
    ("Jump / Vault",        "Key_B",        False, False),
    ("Crouch",              "Key_C",        False, False),
    ("Prone",               "Key_Control",  False, False),
    ("Lean Left",           "Key_Q",        False, False),
    ("Lean Right",          "Key_E",        False, False),
    ("Sprint",              "Key_Shift",    False, False),
    ("Melee",               "Key_V",        False, False),
    ("Primary Gadget",      "Key_G",        False, False),
    ("Operator Ability",    "Key_F",        False, False),
    ("Primary Weapon",      "Key_1",        False, False),
    ("Secondary Weapon",    "Key_2",        False, False),
    ("Ping / Marker",       "MiddleButton", False, False),
    ("Scoreboard",          "Key_Tab",      False, True),
    ("Drone / Camera View", "Key_4",        False, True),
    ("Drone: Scan Enemy",   "Key_X",        False, False),
    ("Drone: Jump",         "Key_Space",    False, False),
    ("Rappel",              "Key_Z",        False, False),
]

# tkinter keysym -> QtScrcpy key name
KEYSYM_TO_QT = {
    **{c: f"Key_{c.upper()}" for c in "abcdefghijklmnopqrstuvwxyz"},
    **{str(d): f"Key_{d}" for d in range(10)},
    "space": "Key_Space", "Return": "Key_Enter", "Tab": "Key_Tab",
    "Escape": "Key_Escape", "BackSpace": "Key_Backspace",
    "Delete": "Key_Delete",
    "Up": "Key_Up", "Down": "Key_Down",
    "Left": "Key_Left", "Right": "Key_Right",
    "Shift_L": "Key_Shift", "Shift_R": "Key_Shift",
    "Control_L": "Key_Control", "Control_R": "Key_Control",
    "Alt_L": "Key_Alt", "Alt_R": "Key_Alt",
    "Super_L": "Key_Meta", "Super_R": "Key_Meta",
    **{f"F{i}": f"Key_F{i}" for i in range(1, 13)},
    "equal": "Key_Equal", "minus": "Key_Minus",
    "bracketleft": "Key_BracketLeft", "bracketright": "Key_BracketRight",
    "semicolon": "Key_Semicolon", "apostrophe": "Key_Apostrophe",
    "comma": "Key_Comma", "period": "Key_Period", "slash": "Key_Slash",
    "grave": "Key_QuoteLeft", "backslash": "Key_Backslash",
}


# ============================================================
#  TAP CAPTURE (runs in a background thread)
# ============================================================

def capture_tap_worker(device, screen_w, screen_h, timeout, result_queue):
    """Listen for one tap via adb getevent; put ('ok', x, y) / ('err', msg)."""
    try:
        proc = subprocess.Popen(
            ["adb", "shell", "getevent", device],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
    except Exception as e:
        result_queue.put(("err", f"Failed to start adb: {e}"))
        return

    import time
    start = time.time()
    x_raw = y_raw = None

    try:
        while time.time() - start < timeout:
            line = proc.stdout.readline()
            if not line:
                break
            parts = line.strip().split()
            if len(parts) < 3:
                continue
            etype, ecode, evalue = parts[0], parts[1], parts[2]
            if etype == "0003":            # EV_ABS
                if ecode == "0035":        # ABS_MT_POSITION_X
                    x_raw = int(evalue, 16)
                elif ecode == "0036":      # ABS_MT_POSITION_Y
                    y_raw = int(evalue, 16)
            elif etype == "0000" and ecode == "0000":  # SYN_REPORT
                if x_raw is not None and y_raw is not None:
                    break
    finally:
        proc.terminate()

    if x_raw is None or y_raw is None:
        result_queue.put(("err", "No touch detected (timed out)."))
        return

    if x_raw < 0 or x_raw > screen_w * 2 or y_raw < 0 or y_raw > screen_h * 2:
        result_queue.put(("err", f"Suspicious raw values ({x_raw}, {y_raw}) - "
                                 "check screen size / touch range."))
        return

    norm_x = round(x_raw / screen_w, 3)
    norm_y = round(y_raw / screen_h, 3)
    result_queue.put(("ok", norm_x, norm_y, x_raw, y_raw))


# ============================================================
#  KEY CAPTURE DIALOG
# ============================================================

class KeyCaptureDialog(tk.Toplevel):
    """Press a key or click a mouse button; result stored in self.result."""

    def __init__(self, parent, button_name):
        super().__init__(parent)
        self.result = None
        self.title(f"Set key: {button_name}")
        self.geometry("420x230")
        self.resizable(False, False)
        self.grab_set()
        self.focus_force()

        tk.Label(self, text=f"Assign input for:  {button_name}",
                 font=("Segoe UI", 11, "bold")).pack(pady=(14, 4))
        tk.Label(self, text="Press a keyboard key\n"
                            "or click here with a mouse button",
                 font=("Segoe UI", 10)).pack(pady=2)

        self.capture_area = tk.Label(
            self, text="[ click a mouse button in this box ]",
            relief="groove", width=40, height=3, bg="#f0f0f0")
        self.capture_area.pack(pady=6)

        # Fallback dropdown for buttons tkinter can't see (Back/Forward)
        frm = tk.Frame(self)
        frm.pack(pady=4)
        tk.Label(frm, text="Or pick manually:").pack(side="left", padx=4)
        self.combo = ttk.Combobox(
            frm, width=16, state="readonly",
            values=MOUSE_BUTTONS + sorted(set(KEYSYM_TO_QT.values())))
        self.combo.pack(side="left", padx=4)
        tk.Button(frm, text="OK", command=self._use_combo).pack(side="left")

        self.bind("<KeyPress>", self._on_key)
        self.capture_area.bind("<Button-1>", lambda e: self._done("LeftButton"))
        self.capture_area.bind("<Button-2>", lambda e: self._done("MiddleButton"))
        self.capture_area.bind("<Button-3>", lambda e: self._done("RightButton"))

    def _on_key(self, event):
        qt = KEYSYM_TO_QT.get(event.keysym)
        if qt:
            self._done(qt)

    def _use_combo(self):
        if self.combo.get():
            self._done(self.combo.get())

    def _done(self, value):
        self.result = value
        self.destroy()


# ============================================================
#  MAIN APPLICATION
# ============================================================

class KeymapperApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("R6 Siege Keymapper Builder")
        self.geometry("860x640")
        self.minsize(760, 560)

        self.tap_queue = queue.Queue()
        self.capturing = False

        # Row data mirrors the preset; extras get appended
        self.rows = [
            {"name": n, "key": k, "x": None, "y": None,
             "joystick": j, "switch": s}
            for (n, k, j, s) in R6_PRESET
        ]

        self._build_config_frame()
        self._build_table()
        self._build_action_bar()
        self._build_log()

        self._refresh_table()
        self.log("Ready. Select a row, then 'Capture Tap' and tap the "
                 "button on your phone.")

    # ---------- UI construction ----------

    def _build_config_frame(self):
        frm = ttk.LabelFrame(self, text="Configuration")
        frm.pack(fill="x", padx=10, pady=(10, 4))

        self.var_w = tk.StringVar(value=str(DEFAULT_SCREEN_W))
        self.var_h = tk.StringVar(value=str(DEFAULT_SCREEN_H))
        self.var_device = tk.StringVar(value=DEFAULT_DEVICE)
        self.var_output = tk.StringVar(value=DEFAULT_OUTPUT)
        self.var_speed = tk.StringVar(value="3.25")

        def add(col, label, var, width):
            tk.Label(frm, text=label).grid(row=0, column=col * 2,
                                           padx=(8, 2), pady=6, sticky="e")
            tk.Entry(frm, textvariable=var, width=width).grid(
                row=0, column=col * 2 + 1, padx=(0, 8), pady=6, sticky="w")

        add(0, "Screen W:", self.var_w, 6)
        add(1, "Screen H:", self.var_h, 6)
        add(2, "Touch device:", self.var_device, 18)
        add(3, "Mouse speedRatio:", self.var_speed, 8)

        self.var_orient = tk.StringVar(value="Landscape (rotated left)")
        tk.Label(frm, text="Game orientation:").grid(
            row=2, column=0, padx=(8, 2), pady=(0, 8), sticky="e")
        ttk.Combobox(
            frm, textvariable=self.var_orient, state="readonly", width=24,
            values=["Portrait",
                    "Landscape (rotated left)",
                    "Landscape (rotated right)"],
        ).grid(row=2, column=1, columnspan=2, padx=(0, 8), pady=(0, 8),
               sticky="w")

        tk.Label(frm, text="Output file:").grid(row=1, column=0, padx=(8, 2),
                                                sticky="e")
        tk.Entry(frm, textvariable=self.var_output, width=60).grid(
            row=1, column=1, columnspan=5, padx=(0, 4), pady=(0, 8), sticky="w")
        tk.Button(frm, text="Browse...", command=self._browse_output).grid(
            row=1, column=6, padx=4, pady=(0, 8))

    def _build_table(self):
        frm = ttk.LabelFrame(self, text="Buttons")
        frm.pack(fill="both", expand=True, padx=10, pady=4)

        cols = ("key", "pos", "status")
        self.tree = ttk.Treeview(frm, columns=cols, show="tree headings",
                                 selectmode="browse")
        self.tree.heading("#0", text="Button")
        self.tree.heading("key", text="Assigned Key")
        self.tree.heading("pos", text="Position (norm.)")
        self.tree.heading("status", text="Status")
        self.tree.column("#0", width=220, anchor="w")
        self.tree.column("key", width=140, anchor="center")
        self.tree.column("pos", width=140, anchor="center")
        self.tree.column("status", width=120, anchor="center")

        vsb = ttk.Scrollbar(frm, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: self.set_key())

    def _build_action_bar(self):
        bar = tk.Frame(self)
        bar.pack(fill="x", padx=10, pady=4)

        self.btn_tap = tk.Button(bar, text="Capture Tap",
                                 command=self.capture_tap, width=14)
        self.btn_tap.pack(side="left", padx=3)
        tk.Button(bar, text="Manual Coords", command=self.manual_coords,
                  width=14).pack(side="left", padx=3)
        tk.Button(bar, text="Set Key", command=self.set_key,
                  width=12).pack(side="left", padx=3)
        tk.Button(bar, text="Clear Row", command=self.clear_row,
                  width=12).pack(side="left", padx=3)
        tk.Button(bar, text="Add Extra Button", command=self.add_extra,
                  width=16).pack(side="left", padx=3)
        tk.Button(bar, text="Save JSON", command=self.save_json,
                  width=14, bg="#2e7d32", fg="white").pack(side="right", padx=3)

    def _build_log(self):
        frm = ttk.LabelFrame(self, text="Log")
        frm.pack(fill="x", padx=10, pady=(4, 10))
        self.log_text = tk.Text(frm, height=6, state="disabled",
                                font=("Consolas", 9))
        self.log_text.pack(fill="x", padx=4, pady=4)

    # ---------- helpers ----------

    def log(self, msg):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _browse_output(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
            initialfile=os.path.basename(self.var_output.get()))
        if path:
            self.var_output.set(path)

    def _selected_index(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("No selection",
                                "Select a button row in the table first.")
            return None
        return int(sel[0])

    def _refresh_table(self):
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(self.rows):
            if row["joystick"]:
                key_disp = "WASD (steer wheel)"
            else:
                key_disp = row["key"] or "-"
            pos_disp = (f"({row['x']}, {row['y']})"
                        if row["x"] is not None else "-")
            has_key = row["joystick"] or row["key"]
            status = "Ready" if (row["x"] is not None and has_key) else "Pending"
            name = row["name"] + ("   [switchMap]" if row["switch"] else "")
            self.tree.insert("", "end", iid=str(i), text=name,
                             values=(key_disp, pos_disp, status))
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])

    def _get_screen(self):
        try:
            return int(self.var_w.get()), int(self.var_h.get())
        except ValueError:
            messagebox.showerror("Invalid config",
                                 "Screen W/H must be integers.")
            return None, None

    # ---------- actions ----------

    def capture_tap(self):
        if self.capturing:
            return
        idx = self._selected_index()
        if idx is None:
            return
        w, h = self._get_screen()
        if w is None:
            return

        self.capturing = True
        self.btn_tap.configure(state="disabled", text="Waiting for tap...")
        self.log(f"[TAP] Tap '{self.rows[idx]['name']}' on your phone "
                 f"({TAP_TIMEOUT}s)...")

        threading.Thread(
            target=capture_tap_worker,
            args=(self.var_device.get().strip(), w, h,
                  TAP_TIMEOUT, self.tap_queue),
            daemon=True,
        ).start()
        self.after(100, lambda: self._poll_tap(idx))

    def _poll_tap(self, idx):
        try:
            result = self.tap_queue.get_nowait()
        except queue.Empty:
            self.after(100, lambda: self._poll_tap(idx))
            return

        self.capturing = False
        self.btn_tap.configure(state="normal", text="Capture Tap")

        if result[0] == "err":
            self.log(f"[!] {result[1]}")
            messagebox.showwarning("Tap capture failed", result[1] +
                                   "\n\nYou can use 'Manual Coords' instead.")
            return

        _, nx, ny, rx, ry = result

        # The touch panel reports portrait-frame coordinates even while
        # the game runs landscape; convert to the video-frame orientation.
        orient = self.var_orient.get()
        if orient == "Landscape (rotated left)":
            nx, ny = round(ny, 3), round(1 - nx, 3)
        elif orient == "Landscape (rotated right)":
            nx, ny = round(1 - ny, 3), round(nx, 3)

        self.rows[idx]["x"], self.rows[idx]["y"] = nx, ny
        self.log(f"[OK] '{self.rows[idx]['name']}' raw=({rx}, {ry}) "
                 f"-> {orient} normalized=({nx}, {ny})")
        self._refresh_table()

    def manual_coords(self):
        idx = self._selected_index()
        if idx is None:
            return
        w, h = self._get_screen()
        if w is None:
            return

        dlg = tk.Toplevel(self)
        dlg.title("Manual coordinates")
        dlg.grab_set()
        tk.Label(dlg, text=f"Pixel coordinates (0-{w}, 0-{h}):").grid(
            row=0, column=0, columnspan=2, padx=10, pady=8)
        tk.Label(dlg, text="X:").grid(row=1, column=0, sticky="e", padx=6)
        ex = tk.Entry(dlg, width=8)
        ex.grid(row=1, column=1, sticky="w", padx=6)
        tk.Label(dlg, text="Y:").grid(row=2, column=0, sticky="e", padx=6)
        ey = tk.Entry(dlg, width=8)
        ey.grid(row=2, column=1, sticky="w", padx=6, pady=(0, 4))

        def ok():
            try:
                x, y = int(ex.get()), int(ey.get())
            except ValueError:
                messagebox.showerror("Invalid", "Enter integer pixels.",
                                     parent=dlg)
                return
            if not (0 <= x <= w and 0 <= y <= h):
                messagebox.showerror("Out of range",
                                     f"Must be within 0-{w} / 0-{h}.",
                                     parent=dlg)
                return
            self.rows[idx]["x"] = round(x / w, 3)
            self.rows[idx]["y"] = round(y / h, 3)
            self.log(f"[OK] '{self.rows[idx]['name']}' manual -> "
                     f"({self.rows[idx]['x']}, {self.rows[idx]['y']})")
            self._refresh_table()
            dlg.destroy()

        tk.Button(dlg, text="OK", command=ok, width=10).grid(
            row=3, column=0, columnspan=2, pady=8)
        ex.focus_set()

    def set_key(self):
        idx = self._selected_index()
        if idx is None:
            return
        row = self.rows[idx]
        if row["joystick"]:
            self.log("[i] Joystick is fixed to WASD (steer wheel).")
            return
        dlg = KeyCaptureDialog(self, row["name"])
        self.wait_window(dlg)
        if dlg.result:
            row["key"] = dlg.result
            self.log(f"[OK] '{row['name']}' key -> {dlg.result}")
            self._refresh_table()

    def clear_row(self):
        idx = self._selected_index()
        if idx is None:
            return
        row = self.rows[idx]
        row["x"] = row["y"] = None
        self.log(f"[i] Cleared position for '{row['name']}'.")
        self._refresh_table()

    def add_extra(self):
        dlg = tk.Toplevel(self)
        dlg.title("Add extra button")
        dlg.grab_set()
        tk.Label(dlg, text="Button name:").grid(row=0, column=0,
                                                padx=8, pady=10)
        e = tk.Entry(dlg, width=24)
        e.grid(row=0, column=1, padx=8)

        def ok():
            name = e.get().strip()
            if name:
                self.rows.append({"name": name, "key": None,
                                  "x": None, "y": None,
                                  "joystick": False, "switch": False})
                self._refresh_table()
                self.log(f"[i] Added extra button '{name}'.")
            dlg.destroy()

        tk.Button(dlg, text="Add", command=ok, width=10).grid(
            row=1, column=0, columnspan=2, pady=(0, 10))
        e.focus_set()

    # ---------- save ----------

    def save_json(self):
        try:
            speed = float(self.var_speed.get())
        except ValueError:
            messagebox.showerror("Invalid config",
                                 "speedRatio must be a number (e.g. 3.25).")
            return

        # Match the official sample format: legacy speedRatio plus the
        # newer speedRatioX/Y split (unknown fields are ignored, so
        # writing all three works across QtScrcpy versions).
        mouse_map = {
            "comment": "R6 mouse aim",
            "startPos": {"x": 0.5, "y": 0.5},
            "speedRatio": 10,
            "speedRatioX": speed,
            "speedRatioY": round(speed * 0.4, 3),
        }
        nodes = []
        skipped = []

        for row in self.rows:
            if row["x"] is None:
                skipped.append(row["name"])
                continue
            if row["joystick"]:
                nodes.append({
                    "comment": "Movement Joystick",
                    "type": "KMT_STEER_WHEEL",
                    "centerPos": {"x": row["x"], "y": row["y"]},
                    "leftOffset": 0.1, "rightOffset": 0.1,
                    "upOffset": 0.25, "downOffset": 0.2,
                    "leftKey": "Key_A", "rightKey": "Key_D",
                    "upKey": "Key_W", "downKey": "Key_S",
                })
            else:
                if not row["key"]:
                    skipped.append(row["name"])
                    continue
                nodes.append({
                    "comment": row["name"],
                    "type": "KMT_CLICK",
                    "key": row["key"],
                    "pos": {"x": row["x"], "y": row["y"]},
                    "switchMap": bool(row["switch"]),
                })

        keymap = {
            "switchKey": SWITCH_KEY,
            "mouseMoveMap": mouse_map,
            "keyMapNodes": nodes,
        }

        path = self.var_output.get().strip()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                json.dump(keymap, f, indent=2)
        except OSError as e:
            messagebox.showerror("Save failed", str(e))
            return

        msg = f"Saved {len(nodes)} button(s) to:\n{path}"
        if skipped:
            msg += "\n\nSkipped (unmapped): " + ", ".join(skipped)
        msg += "\n\nCopy the file to your QtScrcpy 'keymap' folder,\n" \
               "restart QtScrcpy, select it in the keymap dropdown,\n" \
               "click the video window, then press '~'."
        self.log(f"[SAVE] {path} ({len(nodes)} nodes)")
        messagebox.showinfo("Saved", msg)


if __name__ == "__main__":
    app = KeymapperApp()
    app.mainloop()
