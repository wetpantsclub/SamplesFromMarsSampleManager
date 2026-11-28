import json
import os
import queue
import shutil
import sys
import tempfile
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import interface_style
import library

SETTINGS = Path(os.getenv("LOCALAPPDATA", Path.home())) / "Samples From Mars Library Manager"


def load_settings():
    try:
        data = json.loads((SETTINGS / "settings.json").read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def archive_location(settings):
    if "archive" in settings:
        return settings["archive"]
    saved = settings.get("archives")
    if saved is not None:
        return next((path for path in saved if Path(path).is_dir()), saved[0] if saved else "")
    return ""


def size_label(size):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:,} B" if unit == "B" else f"{size:,.1f} {unit}"
        size /= 1024


class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Samples From Mars Library Manager")
        self.root.geometry("1010x820")
        self.root.minsize(840, 730)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.settings = load_settings()
        self.archive = tk.StringVar(value=archive_location(self.settings))
        self.destination = tk.StringVar(value=self.settings.get("destination", ""))
        self.format_vars = {name: tk.BooleanVar(value=name in self.settings.get(
            "formats", ["Ableton Live"])) for name in library.FORMATS}
        self.search = tk.StringVar()
        self.status = tk.StringVar(value="Choose a destination and scan your ZIP folders.")
        self.pack_totals = tk.StringVar(value="Scan ZIPs to see pack and file totals.")
        self.catalog = {}
        self.current = {}
        self.desired = set()
        self.snapshot = None
        self.scanned = None
        self.busy = False
        self.events = queue.Queue()
        self.controls = []
        self.build()
        self.search.trace_add("write", lambda *_: self.render())
        self.archive.trace_add("write", lambda *_: self.invalidate(scan=True))
        self.destination.trace_add("write", lambda *_: self.invalidate(scan=True))
        self.root.after(80, self.poll)
        self.root.after_idle(self.scan_at_startup)

    def button(self, parent, label, action, *, style="TButton", **grid):
        button = ttk.Button(parent, text=label, command=action, style=style)
        button.grid(**grid)
        self.controls.append(button)
        return button

    def build(self):
        interface_style.configure(self.root)
        interface_style.header(self.root).pack(fill="x")
        frame = ttk.Frame(self.root, padding=(18, 10))
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(3, weight=1)
        paths = ttk.LabelFrame(frame, text="Folders", padding=6)
        paths.grid(row=1, sticky="ew")
        paths.columnconfigure(1, weight=1)
        for row, (label, value) in enumerate((
                ("Samples From Mars ZIP files location", self.archive),
                ("Target folder", self.destination))):
            ttk.Label(paths, text=label, style="Panel.TLabel").grid(
                row=row, column=0, sticky="w", padx=(0, 10), pady=2)
            entry = ttk.Entry(paths, textvariable=value)
            entry.grid(row=row, column=1, sticky="ew", padx=(0, 6), pady=2)
            self.controls.append(entry)
            self.button(paths, "Browse…", lambda v=value, name=label: self.browse(v, name),
                        row=row, column=2, sticky="ew", pady=2)
        ttk.Label(paths, text=f"Installs go into the “{library.MANAGED}” subfolder.", style="Hint.TLabel"
                  ).grid(row=2, column=1, sticky="w", pady=(4, 0))
        formats = ttk.LabelFrame(frame, text="Preset and DAW formats", padding=6)
        formats.grid(row=2, sticky="ew", pady=6)
        formats.columnconfigure(tuple(range(6)), weight=1, uniform="formats")
        for index, (name, var) in enumerate(self.format_vars.items()):
            check = ttk.Checkbutton(formats, text=name, variable=var, command=self.format_changed,
                                    style="Pad.TCheckbutton")
            check.grid(row=index // 6, column=index % 6, sticky="ew", padx=(0, 6), pady=(0, 4))
            self.controls.append(check)
        ttk.Label(formats, text="Shared samples, MIDI and general documentation are included automatically.",
                  style="Hint.TLabel"
                  ).grid(row=2, columnspan=6, sticky="w", pady=(4, 0))
        packs = ttk.LabelFrame(frame, text="Sample packs", padding=8)
        packs.grid(row=3, sticky="nsew")
        packs.columnconfigure(1, weight=1)
        packs.rowconfigure(1, weight=1)
        ttk.Label(packs, text="Search", style="Panel.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 6))
        ttk.Entry(packs, textvariable=self.search).grid(row=0, column=1, sticky="ew", padx=(0, 8))
        self.scan_button = self.button(packs, "Scan ZIPs", self.scan, row=0, column=2, sticky="ew")
        self.toggle_button = self.button(packs, "Toggle highlighted", self.toggle_highlighted,
                                         row=0, column=3, padx=(6, 0))
        self.button(packs, "Select all", lambda: self.select_packs(True),
                    row=0, column=4, padx=(6, 0))
        self.button(packs, "Select none", lambda: self.select_packs(False),
                    row=0, column=5, padx=(6, 0))
        table = ttk.Frame(packs, style="Panel.TFrame")
        table.grid(row=1, columnspan=6, sticky="nsew", pady=(6, 0))
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=("desired", "pack", "archive_files",
                                                 "selected_files", "installed_files", "state", "formats"),
                                 show="headings", selectmode="extended", height=8)
        for name, label, width, minimum, stretch, anchor in [
            ("desired", "Keep", 48, 48, False, "center"),
            ("pack", "Pack", 190, 150, True, "w"),
            ("archive_files", "Total Available Files", 146, 146, False, "e"),
            ("selected_files", "Selected Files", 128, 128, False, "e"),
            ("installed_files", "Installed Files", 128, 128, False, "e"),
            ("state", "Status", 142, 142, False, "w"),
            ("formats", "Formats in archive", 235, 145, True, "w"),
        ]:
            self.tree.heading(name, text=label, anchor=anchor)
            self.tree.column(name, width=width, minwidth=minimum, stretch=stretch, anchor=anchor)
        self.tree.grid(row=0, column=0, sticky="nsew")
        for index, color in enumerate(interface_style.ROW_COLORS):
            self.tree.tag_configure(f"row{index}", background=color)
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        self.tree.bind("<Button-1>", self.click)
        self.tree.bind("<space>", lambda _: self.toggle_highlighted())
        ttk.Label(packs, textvariable=self.pack_totals, style="Totals.TLabel").grid(
            row=2, columnspan=6, sticky="ew", pady=(5, 0))
        footer = ttk.Frame(frame)
        footer.grid(row=4, sticky="ew", pady=(8, 0))
        footer.columnconfigure(0, weight=1)
        actions = ttk.Frame(footer, padding=(12, 4, 0, 4))
        actions.grid(row=0, column=1, sticky="se")
        actions.columnconfigure((0, 1), weight=1)
        self.preview_button = self.button(actions, "Preview changes", self.preview,
                                          style="Preview.TButton", row=1, column=0,
                                          sticky="ew", padx=(0, 8))
        self.apply_button = self.button(actions, "Make changes…", self.apply,
                                        style="Apply.TButton", row=1, column=1, sticky="ew")
        self.apply_button.state(["disabled"])
        ttk.Label(actions, textvariable=self.status, style="Status.TLabel",
                  wraplength=275).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 5))
        self.progress = ttk.Progressbar(actions, mode="determinate")
        self.progress.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        logs = ttk.LabelFrame(footer, text="Preview and activity log", padding=6)
        logs.grid(row=0, column=0, sticky="ew")
        logs.columnconfigure(0, weight=1)
        self.log = tk.Text(logs, height=4, width=44, wrap="word", state="disabled", font=("Consolas", 9),
                           background=interface_style.INSET, foreground=interface_style.TEXT,
                           selectbackground="#34566a", selectforeground="#ffffff",
                           borderwidth=0, highlightthickness=1,
                           highlightbackground=interface_style.BORDER,
                           highlightcolor=interface_style.FOCUS, padx=8, pady=6)
        self.log.grid(row=0, column=0, sticky="ew")
        bar = ttk.Scrollbar(logs, command=self.log.yview)
        bar.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=bar.set)

    def browse(self, value, label):
        current = value.get().strip()
        options = {"initialdir": current} if current and Path(current).is_dir() else {}
        path = filedialog.askdirectory(parent=self.root, title=label, mustexist=True, **options)
        if path:
            value.set(str(Path(path)))

    def formats(self):
        return {name for name, value in self.format_vars.items() if value.get()}

    def save_settings(self):
        data = {"archive": self.archive.get(), "destination": self.destination.get(),
                "formats": sorted(self.formats())}
        try:
            SETTINGS.mkdir(parents=True, exist_ok=True)
            temp = SETTINGS / f"settings-{os.getpid()}.tmp"
            temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            temp.replace(SETTINGS / "settings.json")
        except OSError as error:
            self.write(f"Could not save settings: {error}")

    def close(self):
        if self.busy:
            messagebox.showinfo("Operation in progress", "Wait for the operation to finish.",
                                parent=self.root)
            return
        self.save_settings()
        self.root.destroy()

    def invalidate(self, scan=False):
        self.snapshot = None
        self.apply_button.state(["disabled"])
        if scan:
            self.scanned = None
            self.catalog, self.current, self.desired = {}, {}, set()
            self.render()
            self.status.set("Scan ZIPs to refresh the pack list.")
        elif self.scanned is not None:
            self.status.set("Preview to review your changes.")

    def format_changed(self):
        self.invalidate()
        self.render()

    def render(self):
        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        query = self.search.get().strip().casefold()
        formats = self.formats()
        available_files = selected_files = installed_files = 0
        available_bytes = selected_bytes = installed_bytes = 0
        visible_rows = 0
        for pid in sorted(self.catalog.keys() | self.current.keys()):
            pack = self.catalog.get(pid)
            old = self.current.get(pid)
            title = pack.root if pack else old.root
            archive = pack.source.name if pack else Path(old.data.get("archive") or "").name
            available = ", ".join(sorted(pack.formats)) if pack else ""
            archive_count, archive_size = (len(pack.entries), pack.available_size) if pack else (0, 0)
            installed_count = len(old.data["files"]) if old else 0
            installed_size = old.size if old else 0
            checked = pid in self.desired
            selected_count = selected_size = 0
            if checked:
                selected_count, selected_size = (
                    pack.selected_totals(formats) if pack else (installed_count, installed_size))
            available_files += archive_count
            available_bytes += archive_size
            installed_files += installed_count
            installed_bytes += installed_size
            selected_files += selected_count
            selected_bytes += selected_size
            if query not in f"{title} {archive} {available}".casefold():
                continue
            state = ("Installed · ZIP missing" if not pack else "Installed") if old else "Available"
            self.tree.insert("", "end", iid=pid,
                             values=("✓" if checked else "—", title,
                                     f"{archive_count:,} · {size_label(archive_size)}" if pack else "—",
                                     f"{selected_count:,} · {size_label(selected_size)}",
                                     f"{installed_count:,} · {size_label(installed_size)}",
                                     state, available),
                             tags=(f"row{visible_rows % len(interface_style.ROW_COLORS)}",))
            visible_rows += 1
            if pid in selected:
                self.tree.selection_add(pid)
        if self.scanned is None:
            self.pack_totals.set("Scan ZIPs to see pack and file totals.")
        else:
            self.pack_totals.set(
                f"Available  {len(self.catalog):,} packs · {available_files:,} files · {size_label(available_bytes)}"
                f"    |    Selected  {len(self.desired):,} packs · {selected_files:,} files · {size_label(selected_bytes)}"
                f"    |    Installed  {len(self.current):,} packs · {installed_files:,} files · {size_label(installed_bytes)}")

    def click(self, event):
        if self.tree.identify_column(event.x) == "#1":
            pid = self.tree.identify_row(event.y)
            if pid:
                self.toggle([pid])
                return "break"

    def toggle_highlighted(self):
        self.toggle(self.tree.selection())
        return "break"

    def select_packs(self, select_all):
        if self.busy or self.scanned is None:
            return
        desired = self.catalog.keys() | self.current.keys() if select_all else set()
        if desired != self.desired:
            self.desired = desired
            self.invalidate()
            self.render()

    def toggle(self, ids):
        if self.busy or not ids:
            return
        self.desired.symmetric_difference_update(ids)
        self.invalidate()
        self.render()

    def paths(self):
        value = self.destination.get().strip()
        base = Path(os.path.abspath(value)) if value else None
        archive = self.archive.get().strip()
        locations = (Path(os.path.abspath(archive)),) if archive else ()
        return base, locations

    def scan_at_startup(self):
        base, locations = self.paths()
        if base is None or not locations:
            return
        if base.is_dir() and locations[0].is_dir():
            self.scan()
        else:
            self.status.set("A saved folder is unavailable. Check the folders and scan ZIPs.")

    def scan(self):
        self.invalidate(scan=True)
        base, locations = self.paths()
        self.save_settings()

        def work():
            if base is not None:
                library.destination(base, locations)
            catalog = library.scan(locations, self.report)
            current = library.installed(base) if base is not None else {}
            return catalog, current

        def done(result):
            self.catalog, self.current = result
            self.desired = set(self.current)
            self.scanned = base, locations
            self.render()
            self.status.set(f"{len(self.catalog)} ZIP packs · {len(self.current)} managed installs")
            self.write(f"Scan complete: {len(self.catalog)} ZIP packs, {len(self.current)} managed installs.")

        self.run("Scanning ZIP files…", work, done)

    def preview(self):
        self.invalidate()
        if self.scanned is None or self.scanned[0] is None:
            messagebox.showinfo("Scan needed", "Choose a destination and scan ZIPs first.",
                                parent=self.root)
            return
        base, locations = self.scanned
        desired, formats = set(self.desired), self.formats()

        def work():
            changes = library.plan(base, locations, self.catalog, desired, formats)
            for change in changes:
                if change.old:
                    library.verify(base / library.MANAGED / change.root, change.old,
                                   self.report, hash_files=False)
            return changes

        def done(changes):
            self.write("──────── Dry-run preview ────────")
            self.write(str(base / library.MANAGED))
            for change in changes:
                self.write(f"{change.operation:7} {change.root}  "
                           f"  {len(change.to_write) - len(change.to_update):,} add"
                           f" · {len(change.to_update):,} update"
                           f" · {len(change.to_remove):,} remove"
                           f" · {len(change.unchanged):,} keep"
                           f"  ·  {size_label(change.size)} staged")
                if change.pack:
                    self.write(f"        Formats: {', '.join(change.formats) or 'shared files only'}")
                if change.old:
                    self.write(f"        Previously installed: {', '.join(change.old.data['formats']) or 'shared files only'}")
            if changes:
                self.snapshot = changes, desired, formats
                self.apply_button.state(["!disabled"])
                self.status.set(f"{len(changes)} pack changes ready for review.")
            else:
                self.write("No changes needed.")
                self.status.set("No changes needed.")
            missing = sorted(self.current[pid].root for pid in desired - self.catalog.keys())
            if missing:
                self.write("ZIP missing. Existing formats will be kept for: " + ", ".join(missing))

        self.run("Building preview…", work, done)

    def apply(self):
        if self.snapshot is None:
            return
        changes, desired, formats = self.snapshot
        base, locations = self.scanned
        counts = [f"{sum(c.operation == op for c in changes)} {op.lower()}"
                  for op in ("Install", "Update", "Remove")]
        if not messagebox.askyesno("Make changes to the target folder?",
                                   f"{', '.join(counts)}\n\n{base / library.MANAGED}\n\n"
                                   "Apply the previewed changes now?",
                                   parent=self.root, default="no"):
            return
        self.invalidate()
        self.save_settings()

        def work():
            library.apply(base, locations, self.catalog, desired, formats, changes,
                          self.report, lambda done, total: self.events.put(("progress", (done, total))))
            return library.installed(base)

        def done(current):
            self.current = current
            self.desired = set(current)
            self.render()
            self.status.set(f"Applied {len(changes)} pack changes.")

        self.run("Applying approved changes…", work, done, rescan_on_error=True)

    def report(self, message):
        self.events.put(("log", message))

    def write(self, message):
        self.log.configure(state="normal")
        self.log.insert("end", message + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")
        try:
            SETTINGS.mkdir(parents=True, exist_ok=True)
            with (SETTINGS / "activity.log").open("a", encoding="utf-8") as stream:
                stream.write(f"{datetime.now().isoformat(timespec='seconds')} {message}\n")
        except OSError:
            pass

    def run(self, label, work, done, rescan_on_error=False):
        self.busy = True
        self.status.set(label)
        self.progress.configure(value=0)
        self.progress.configure(mode="indeterminate")
        self.progress.start()
        for control in self.controls:
            control.state(["disabled"])

        def worker():
            try:
                self.events.put(("done", (done, work())))
            except Exception as error:
                self.events.put(("error", (str(error), rescan_on_error)))

        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self.write(value)
            elif kind == "progress":
                self.progress.stop()
                self.progress.configure(mode="determinate")
                self.progress.configure(value=value[0], maximum=value[1])
            else:
                self.progress.stop()
                self.progress.configure(mode="determinate")
                self.busy = False
                for control in self.controls:
                    control.state(["!disabled"])
                self.apply_button.state(["disabled"])
                if kind == "done":
                    callback, result = value
                    callback(result)
                else:
                    error, rescan = value
                    if rescan:
                        self.invalidate(scan=True)
                        error += "\n\nSome packs may have completed. Scan again to refresh the library."
                    self.status.set("Operation stopped. See the activity log.")
                    self.write(error)
                    messagebox.showerror("Operation stopped", error, parent=self.root)
        self.root.after(80, self.poll)


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    runtime = Path(sys.executable)
    scripts = runtime.parent / "tcl"
    if "WindowsApps" in runtime.parts and (scripts / "tcl8.6").is_dir() and not os.getenv("TCL_LIBRARY"):
        # Tcl in the desktop runtime can load scripts from a user-writable directory.
        with tempfile.TemporaryDirectory(prefix="sfm-tcl-") as temp:
            for folder, env in (("tcl8.6", "TCL_LIBRARY"), ("tk8.6", "TK_LIBRARY")):
                local = Path(temp) / folder
                shutil.copytree(scripts / folder, local)
                os.environ[env] = str(local)
            main()
    else:
        main()
