"""Windows wizard for generating OHM skins."""

import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import simpledialog, ttk

from ohm.exporter import FOLDERS, export_theme
from ohm.metrics import preview, resolve
from ohm.sensors import LIMITS, NAMES, OHMError, Slot, choices, endpoint, get_devices, suggested_matches


BG = "#101217"
CARD = "#1a1e26"
FIELD = "#282d37"
BORDER = "#333a46"
TEXT = "#eef0f3"
MUTED = "#aeb7c5"
ACCENT = "#f4b740"
ERROR = "#ffad9f"
FONT = "Segoe UI"
STEPS = ("Inventory", "Device Matching", "Export")


class ScrollArea(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, background=BG, highlightthickness=0, borderwidth=0)
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = ttk.Frame(self.canvas)
        self.window = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", self.refresh_scroll)
        self.canvas.bind("<Configure>", lambda event: self.canvas.itemconfigure(self.window, width=event.width))

    def refresh_scroll(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def clear(self):
        for item in self.body.winfo_children():
            item.destroy()
        self.canvas.yview_moveto(0)


class ExportFolder(tk.Toplevel):
    """Keep the folder picker in English on every Windows display language."""

    def __init__(self, parent):
        super().__init__(parent)
        self.title("Choose an export folder")
        self.transient(parent)
        self.configure(background=BG)
        self.geometry("620x405")
        self.minsize(460, 315)
        self.result = None
        documents = Path.home() / "Documents"
        self.current = documents if documents.is_dir() else Path.home()
        self.path = tk.StringVar(value=str(self.current))
        self.status = tk.StringVar()
        shell = ttk.Frame(self, padding=16)
        shell.pack(fill="both", expand=True)
        ttk.Label(shell, text="Choose where to save the generated OHM folder.").pack(anchor="w", pady=(0, 9))
        navigation = ttk.Frame(shell)
        navigation.pack(fill="x")
        ttk.Button(navigation, text="Up", command=lambda: self.browse(self.current.parent)).pack(side="left")
        if hasattr(os, "listdrives"):
            drive = ttk.Combobox(navigation, values=os.listdrives(), width=5, state="readonly")
            drive.pack(side="left", padx=(6, 0))
            drive.bind("<<ComboboxSelected>>", lambda _event: self.browse(drive.get()))
        entry = ttk.Entry(navigation, textvariable=self.path)
        entry.pack(side="left", fill="x", expand=True, padx=6)
        entry.bind("<Return>", lambda _event: self.browse(self.path.get()))
        ttk.Button(navigation, text="Open", command=lambda: self.browse(self.path.get())).pack(side="right")
        listings = ttk.Frame(shell)
        listings.pack(fill="both", expand=True, pady=9)
        self.folders = tk.Listbox(listings, background=FIELD, foreground=TEXT,
                                  selectbackground=ACCENT, selectforeground=BG,
                                  borderwidth=0, highlightthickness=0, font=(FONT, 10))
        scroll = ttk.Scrollbar(listings, orient="vertical", command=self.folders.yview)
        self.folders.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.folders.pack(fill="both", expand=True)
        self.folders.bind("<<ListboxSelect>>", self.highlight_folder)
        self.folders.bind("<Double-Button-1>", self.open_selected)
        self.folders.bind("<Return>", self.open_selected)
        ttk.Label(shell, textvariable=self.status, style="Error.TLabel").pack(anchor="w")
        actions = ttk.Frame(shell)
        actions.pack(fill="x", pady=(7, 0))
        ttk.Button(actions, text="New Folder…", command=self.new_folder).pack(side="left")
        ttk.Button(actions, text="Select Folder", command=self.confirm, style="Accent.TButton").pack(side="right")
        ttk.Button(actions, text="Cancel", command=self.destroy).pack(side="right", padx=(0, 6))
        self.bind("<Escape>", lambda _event: self.destroy())
        self.browse(self.current)
        self.wait_visibility()
        self.grab_set()
        entry.focus_set()

    def browse(self, value):
        try:
            path = Path(value).expanduser().resolve(strict=True)
            children = sorted((item.name for item in path.iterdir() if item.is_dir()), key=str.casefold)
        except (OSError, RuntimeError):
            self.status.set("Could not open this folder. Check the path and permissions.")
            return
        self.current = path
        self.path.set(str(path))
        self.status.set("")
        self.folders.delete(0, tk.END)
        for name in children:
            self.folders.insert(tk.END, name)

    def open_selected(self, _event):
        selection = self.folders.curselection()
        if selection:
            self.browse(self.current / self.folders.get(selection[0]))

    def highlight_folder(self, _event):
        selection = self.folders.curselection()
        if selection:
            self.path.set(str(self.current / self.folders.get(selection[0])))

    def new_folder(self):
        name = simpledialog.askstring("New Folder", "Folder name:", parent=self)
        if name is None:
            return
        name = name.strip()
        if not name or name in (".", "..") or any(char in name for char in '<>:"/\\|?*'):
            self.status.set("Enter a valid folder name.")
            return
        path = self.current / name
        try:
            path.mkdir()
        except OSError:
            self.status.set("Could not create the folder. Check its name and your write permissions.")
            return
        self.browse(path)

    def confirm(self):
        try:
            path = Path(self.path.get()).expanduser().resolve(strict=True)
            if not path.is_dir():
                raise NotADirectoryError(path)
        except (OSError, RuntimeError):
            self.status.set("Enter the path to an existing folder.")
            return
        self.result = path
        self.destroy()


class Generator(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("OHM · Rainmeter Skin Generator")
        self.geometry(f"850x{min(780, self.winfo_screenheight() - 70)}")
        self.minsize(670, 540)
        self.configure(background=BG)
        self.configure_styles()
        self.step = 0
        self.counts = {kind: tk.StringVar(value="1") for kind in LIMITS}
        self.hints = {
            (kind, index): tk.StringVar()
            for kind, limit in LIMITS.items() for index in range(1, limit + 1)
        }
        self.port = tk.StringVar(value="8085")
        self.feedback = tk.StringVar()
        self.result_queue = queue.Queue()
        self.slots = ()
        self.devices = ()
        self.selections = {}
        self.export_path = None

        shell = ttk.Frame(self, padding=(30, 23, 24, 19))
        shell.pack(fill="both", expand=True)
        ttk.Label(shell, text="OHM / RAINMETER", style="Brand.TLabel").pack(anchor="w")
        ttk.Label(shell, text="Skin Generator", style="Main.TLabel").pack(anchor="w", pady=(3, 10))
        self.navigation = ttk.Frame(shell)
        self.navigation.pack(fill="x", pady=(0, 13))
        ttk.Separator(shell).pack(fill="x")
        self.footer = ttk.Frame(shell, padding=(0, 12, 9, 0))
        self.footer.pack(fill="x", side="bottom")
        self.feedback_label = ttk.Label(shell, textvariable=self.feedback, style="Muted.TLabel",
                                        wraplength=670, justify="left")
        self.feedback_label.pack(fill="x", side="bottom", pady=(8, 0))
        self.area = ScrollArea(shell)
        self.area.pack(fill="both", expand=True)
        self.bind("<MouseWheel>", lambda event: self.area.canvas.yview_scroll(-int(event.delta / 120), "units"))
        self.show_inventory()

    def configure_styles(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", font=(FONT, 10), background=BG, foreground=TEXT,
                        fieldbackground=FIELD, bordercolor=BORDER, troughcolor=BG)
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("Brand.TLabel", foreground=ACCENT, font=(FONT, 10, "bold"))
        style.configure("Main.TLabel", font=(FONT, 27, "bold"))
        style.configure("Step.TLabel", foreground=MUTED, font=(FONT, 10), padding=(0, 3, 19, 3))
        style.configure("Current.Step.TLabel", foreground=ACCENT, font=(FONT, 10, "bold"),
                        padding=(0, 3, 19, 3))
        style.configure("Muted.TLabel", foreground=MUTED, font=(FONT, 9))
        style.configure("Error.TLabel", foreground=ERROR, font=(FONT, 9))
        style.configure("Card.TFrame", background=CARD)
        style.configure("Card.TLabel", background=CARD, foreground=TEXT)
        style.configure("CardTitle.TLabel", background=CARD, foreground=TEXT, font=(FONT, 11, "bold"))
        style.configure("CardHint.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9))
        style.configure("CardError.TLabel", background=CARD, foreground=ERROR, font=(FONT, 9))
        style.configure("TEntry", padding=6, insertcolor=TEXT, lightcolor=BORDER, darkcolor=BORDER)
        style.configure("TCombobox", padding=5, background=FIELD, arrowcolor=TEXT,
                        selectbackground=FIELD, selectforeground=TEXT,
                        lightcolor=BORDER, darkcolor=BORDER)
        style.map("TCombobox", fieldbackground=[("readonly", FIELD)],
                  foreground=[("readonly", TEXT)], selectforeground=[("readonly", TEXT)])
        self.option_add("*TCombobox*Listbox.background", FIELD)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", BG)
        style.configure("TButton", background=FIELD, foreground=TEXT, padding=(13, 8),
                        lightcolor=BORDER, darkcolor=BORDER)
        style.map("TButton", background=[("active", BORDER)])
        style.configure("Accent.TButton", background=ACCENT, foreground=BG,
                        font=(FONT, 10, "bold"), padding=(16, 8), lightcolor=ACCENT, darkcolor=ACCENT)
        style.map("Accent.TButton", background=[("disabled", FIELD), ("active", "#ffcb69")],
                  foreground=[("disabled", MUTED)])
        style.configure("Vertical.TScrollbar", background=BORDER, arrowcolor=MUTED, bordercolor=BG)

    def page(self, index, subtitle):
        self.step = index
        self.area.clear()
        for widget in (*self.navigation.winfo_children(), *self.footer.winfo_children()):
            widget.destroy()
        for number, name in enumerate(STEPS):
            klass = "Current.Step.TLabel" if number == index else "Step.TLabel"
            ttk.Label(self.navigation, text=f"{number + 1}. {name}", style=klass).pack(side="left")
        ttk.Label(self.area.body, text=subtitle, wraplength=600).pack(anchor="w", pady=(14, 12))
        self.set_feedback("")

    def set_feedback(self, text, error=False):
        self.feedback_label.configure(style="Error.TLabel" if error else "Muted.TLabel")
        self.feedback.set(text)

    def card(self):
        section = ttk.Frame(self.area.body, padding=(14, 11), style="Card.TFrame")
        section.pack(fill="x", expand=True, pady=(0, 8), padx=(0, 8))
        return section

    def action(self, label, command, side="right", primary=False):
        button = ttk.Button(self.footer, text=label, command=command,
                            style="Accent.TButton" if primary else "TButton")
        button.pack(side=side, padx=(6, 0) if side == "right" else (0, 6))
        return button

    def show_inventory(self):
        self.page(0, "Choose how many devices of each type to display in Rainmeter.")
        address = self.card()
        ttk.Label(address, text="LibreHardwareMonitor", style="CardTitle.TLabel").pack(side="left")
        ttk.Label(address, text="Local server port", style="CardHint.TLabel").pack(side="left", padx=(16, 8))
        ttk.Entry(address, textvariable=self.port, width=7).pack(side="left")
        for kind, maximum in LIMITS.items():
            card = self.card()
            heading = ttk.Frame(card, style="Card.TFrame")
            heading.pack(fill="x")
            ttk.Label(heading, text=NAMES[kind], style="CardTitle.TLabel").pack(side="left")
            ttk.Label(heading, text=f"Maximum {maximum}", style="CardHint.TLabel").pack(side="right", padx=(8, 0))
            count = ttk.Combobox(heading, textvariable=self.counts[kind],
                                 values=tuple(range(maximum + 1)), width=3, state="readonly")
            count.pack(side="right")
            fields = ttk.Frame(card, style="Card.TFrame")
            fields.pack(fill="x")
            count.bind("<<ComboboxSelected>>", lambda _event, k=kind, frame=fields: self.inventory_fields(k, frame))
            self.inventory_fields(kind, fields)
        self.detect_button = self.action("Detect Hardware", self.detect, primary=True)
        self.set_feedback("Names are optional. Add them to help distinguish similar devices.")

    def inventory_fields(self, kind, frame):
        for child in frame.winfo_children():
            child.destroy()
        frame.columnconfigure(1, weight=1)
        for index in range(1, int(self.counts[kind].get()) + 1):
            ttk.Label(frame, text=f"Name or model {index}", style="CardHint.TLabel").grid(
                row=index, column=0, sticky="w", pady=(5, 0), padx=(0, 12))
            ttk.Entry(frame, textvariable=self.hints[kind, index]).grid(
                row=index, column=1, sticky="ew", pady=(5, 0))

    def detect(self):
        try:
            port = self.port.get()
            endpoint(port)
            slots = tuple(
                Slot(kind, index, self.hints[kind, index].get().strip())
                for kind in LIMITS for index in range(1, int(self.counts[kind].get()) + 1)
            )
            if not slots:
                raise OHMError("Add at least one device to the inventory.")
        except OHMError as exc:
            self.set_feedback(str(exc), error=True)
            return
        self.detect_button.state(["disabled"])
        self.set_feedback("Reading LibreHardwareMonitor sensors…")
        threading.Thread(target=self.read_feed, args=(port, slots), daemon=True).start()
        self.after(80, self.detection_result)

    def read_feed(self, port, slots):
        try:
            self.result_queue.put((port, slots, get_devices(port), None))
        except OHMError as exc:
            self.result_queue.put((port, slots, None, str(exc)))

    def detection_result(self):
        try:
            port, slots, devices, error = self.result_queue.get_nowait()
        except queue.Empty:
            self.after(80, self.detection_result)
            return
        if error:
            self.detect_button.state(["!disabled"])
            self.set_feedback(error, error=True)
            return
        self.source_port, self.slots, self.devices = port, slots, devices
        self.show_matches()

    def show_matches(self):
        self.page(1, "Check the device selected for each row and review its sensor readings.")
        self.maps = {kind: choices(self.devices, kind) for kind in LIMITS}
        suggested = suggested_matches(self.slots, self.devices)
        self.selections = {}
        for slot in self.slots:
            card = self.card()
            title = f"{NAMES[slot.kind]} {slot.number}"
            if slot.hint:
                title += "  ·  " + slot.hint[:70]
            ttk.Label(card, text=title, style="CardTitle.TLabel", wraplength=550).pack(anchor="w", pady=(0, 5))
            options = self.maps[slot.kind]
            match = suggested.get(slot)
            initial = next((name for name, device in options.items() if device == match), "")
            selection = tk.StringVar(value=initial)
            selector = ttk.Combobox(card, textvariable=selection, values=tuple(options),
                                    state="readonly" if options else "disabled")
            selector.pack(fill="x")
            detail = ttk.Label(card, style="CardHint.TLabel", wraplength=540)
            detail.pack(anchor="w", pady=(5, 0))
            self.selections[slot] = (selection, detail)
            selector.bind("<<ComboboxSelected>>", lambda _event: self.review_matches())
        self.action("Back", self.show_inventory, side="left")
        self.review_button = self.action("Review Export", self.show_export, primary=True)
        self.review_matches()

    def review_matches(self):
        selected = {}
        for slot, (selection, detail) in self.selections.items():
            chosen = self.maps[slot.kind].get(selection.get())
            selected[slot] = chosen
            problem = ("No device of this type was detected." if not self.maps[slot.kind]
                       else "Choose the matching device.")
            if chosen:
                problem = preview(chosen)
            detail.configure(text=problem, style="CardHint.TLabel" if chosen else "CardError.TLabel")
        ids = [chosen.identifier for chosen in selected.values() if chosen]
        complete = len(ids) == len(self.slots)
        unique = len(ids) == len(set(ids))
        usable = all(any(resolve(chosen).values()) for chosen in selected.values() if chosen)
        self.review_button.state(["!disabled"] if complete and unique and usable else ["disabled"])
        if not unique:
            self.set_feedback("The same device is selected on more than one row.", error=True)
        elif not usable:
            self.set_feedback("A selected device has no sensor readings that OHM can use.", error=True)
        else:
            self.set_feedback(f"{len(ids)} of {len(self.slots)} devices matched.")
        return selected

    def show_export(self):
        self.selected = tuple(self.review_matches().items())
        self.match_snapshot = {slot: value.get() for slot, (value, _) in self.selections.items()}
        self.page(2, "One file per device type. The number in each filename is the number of devices it displays.")
        for kind, folder in FOLDERS.items():
            matches = [(slot, device) for slot, device in self.selected if slot.kind == kind]
            if not matches:
                continue
            card = self.card()
            ttk.Label(card, text=f"OHM\\{folder}\\{kind}{len(matches)}.ini",
                      style="CardTitle.TLabel").pack(anchor="w")
            ttk.Label(card, text="\n".join(slot.hint or device.name for slot, device in matches),
                      style="CardHint.TLabel", wraplength=540).pack(anchor="w", pady=(5, 0))
        self.action("Back", self.back_to_matches, side="left")
        self.action("Export OHM Folder…", self.save, primary=True)
        self.set_feedback("After exporting, copy the OHM folder to Documents\\Rainmeter\\Skins and refresh Rainmeter.")

    def back_to_matches(self):
        self.show_matches()
        for slot, value in self.match_snapshot.items():
            self.selections[slot][0].set(value)
        self.review_matches()

    def save(self):
        dialog = ExportFolder(self)
        self.wait_window(dialog)
        if dialog.result is None:
            return
        try:
            self.export_path, files = export_theme(dialog.result, self.selected, self.source_port)
        except OHMError as exc:
            self.set_feedback(str(exc), error=True)
            return
        except OSError:
            self.set_feedback("Could not export to this folder. Check write permissions and try again.", error=True)
            return
        count = "1 file" if len(files) == 1 else f"{len(files)} files"
        self.set_feedback(
            f"Exported {count} to {self.export_path}\n"
            "Copy the OHM folder to Documents\\Rainmeter\\Skins and refresh Rainmeter."
        )
        if not any(w.cget("text") == "Open Export Folder" for w in self.footer.winfo_children()):
            self.action("Open Export Folder", self.open_destination)

    def open_destination(self):
        try:
            os.startfile(str(self.export_path))
        except OSError:
            self.set_feedback(f"Could not open {self.export_path}.", error=True)


if __name__ == "__main__":
    Generator().mainloop()
