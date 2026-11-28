import random
import tkinter as tk
from tkinter import font, ttk

BACKGROUND = "#232426"
PANEL = "#2b2d30"
INSET = "#202225"
TEXT = "#f6f4ef"
MUTED = "#c9cbce"
BORDER = "#55595e"
ROW_COLORS = ("#26282b", "#303236")
FOCUS = "#8ed9ed"
BLUE = "#39b9db"
YELLOW = "#f5c638"
ORANGE = "#ef6b4c"


def configure(root):
    root.configure(background=BACKGROUND)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BACKGROUND, foreground=TEXT, font=("Segoe UI", 10),
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, focuscolor=FOCUS)
    style.configure("TLabelframe", background=PANEL, borderwidth=1, relief="solid")
    style.configure("TLabelframe.Label", background=BACKGROUND, foreground=TEXT,
                    font=("Segoe UI", 11, "bold"))
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("Panel.TLabel", background=PANEL)
    style.configure("Hint.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Totals.TLabel", background=INSET, foreground=TEXT, padding=(10, 7))
    style.configure("Status.TLabel", foreground=MUTED)
    style.configure("TEntry", fieldbackground=INSET, foreground=TEXT, insertcolor=TEXT,
                    selectbackground="#33617a", selectforeground=TEXT, padding=(7, 4))
    style.map("TEntry", bordercolor=[("focus", FOCUS)],
              fieldbackground=[("disabled", "#303236")],
              foreground=[("disabled", "#b7b9bc")])

    for name, base, hot, down, ink in (
            ("TButton", "#414449", "#50545a", "#35383d", TEXT),
            ("Preview.TButton", BLUE, "#69cce6", "#25a5c8", "#112229"),
            ("Apply.TButton", ORANGE, "#ff8b71", "#e05a3c", "#261510")):
        style.configure(name, background=base, foreground=ink, padding=(11, 6), relief="flat",
                        font=("Segoe UI", 10, "bold") if name != "TButton" else ("Segoe UI", 10))
        style.map(name,
                  background=[("disabled", "#343639"), ("pressed", down), ("active", hot)],
                  foreground=[("disabled", "#a8aaae")],
                  bordercolor=[("focus", FOCUS)])

    style.configure("Pad.TCheckbutton", background="#383b40", foreground=TEXT, padding=(8, 5),
                    indicatorbackground="#26282b", indicatorforeground=TEXT)
    style.map("Pad.TCheckbutton",
              background=[("disabled", "selected", "#6a5727"), ("disabled", "#343639"),
                          ("selected", "active", "#ffdc63"), ("selected", YELLOW),
                          ("active", "#4a4d52")],
              foreground=[("disabled", "#c4c1bb"), ("selected", "#231b0d")],
              indicatorbackground=[("selected", "#272016")],
              indicatorforeground=[("selected", "#ffe18c")])

    style.configure("Treeview", background=ROW_COLORS[0], fieldbackground=ROW_COLORS[0],
                    foreground=TEXT, rowheight=27, borderwidth=1)
    style.map("Treeview", background=[("selected", "#34566a")],
              foreground=[("selected", "#ffffff")])
    style.configure("Treeview.Heading", background="#3b3e43", foreground=TEXT,
                    font=("Segoe UI", 9, "bold"), padding=(7, 6), relief="flat")
    style.map("Treeview.Heading", background=[("active", "#4a4e54")])
    for orientation in ("Horizontal", "Vertical"):
        name = f"{orientation}.TScrollbar"
        style.configure(name, background="#51555b", troughcolor=INSET, arrowcolor=TEXT,
                        gripcount=0, arrowsize=12)
        style.map(name, background=[("active", "#696d73")])
    style.configure("Horizontal.TProgressbar", background=BLUE, troughcolor=INSET,
                    lightcolor=BLUE, darkcolor=BLUE, thickness=6)


def header(parent):
    canvas = tk.Canvas(parent, height=64, background="#d3d4d4", highlightthickness=0)
    title = font.Font(root=parent, family="Segoe UI", size=23, weight="bold")
    subtitle = font.Font(root=parent, family="Segoe UI", size=16)
    divider = 27 + title.measure("Samples From Mars") + 21

    def draw(event):
        canvas.delete("all")
        grain = random.Random(71)
        for y in range(event.height):
            level = 214 + grain.randrange(-8, 9)
            color = f"#{level:02x}{level:02x}{level + 1:02x}"
            canvas.create_line(0, y, event.width, y, fill=color)
            if y % 3 == 0:
                offset = grain.randrange(max(1, event.width))
                canvas.create_line(offset, y, event.width, y, fill="#dedfdf")
        middle = event.height // 2
        canvas.create_text(27, middle, text="Samples From Mars", font=title, fill="#191a1c", anchor="w")
        canvas.create_line(divider, middle - 15, divider, middle + 15, fill="#55585a")
        canvas.create_text(divider + 20, middle, text="Library Manager", font=subtitle,
                           fill="#2f3235", anchor="w")
        canvas.create_line(0, event.height - 1, event.width, event.height - 1, fill="#73767a")

    canvas.bind("<Configure>", draw)
    return canvas
