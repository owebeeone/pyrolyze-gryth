# fmt: off
#@pyrolyze
# fmt: on
import tkinter as tk

from PIL import ImageTk
from pyrolyze.api import (
    advertise_mount,
    keyed,
    mount,
    mount_key,
    pyrolyze,
    use_effect,
    use_memo,
)
from pyrolyze.magic_tabs import FloatingOutlet
from pyrolyze.motion import Motion
from pyrolyze.windows import Window, child_windows
from pyrolyze_tk.extensions._tab_docking import TkDocking
from pyrolyze_tk.extensions.magic_tabs import FloatingTab, _Pane
from pyrolyze_tk.generated_library import TkinterUiLibrary as Tk
from pyrolyze_tk.native_host import mount_root as mount_root

from .appearance import THEMES, crop, swatch
from .shell import BaseSurface, Mount


@pyrolyze
def panel(tab, build):
    owner = use_memo(
        lambda: Mount(tab.desk.host, "page", tab, build), deps=(tab, build)
    )
    Tk.CFrame(on_mount=owner.attach, on_unmount=owner.detach)


class Docking(TkDocking):
    def _release(self, event):
        if self._press and self._dragging:
            drag, book, _ = self._press
            w = book.winfo_toplevel()
            x, y = event.x_root, event.y_root
            if not (
                w.winfo_rootx() <= x < w.winfo_rootx() + w.winfo_width()
                and w.winfo_rooty() <= y < w.winfo_rooty() + w.winfo_height()
            ):
                self.cancel()
                if self.workbench.presentation is drag.arrangement:
                    self.workbench.desktop.host.tear_out(drag.tab_id, (x, y))
                return "break"
        return super()._release(event)


@pyrolyze
def DockedTabs(board, state):
    docking = use_memo(lambda: Docking(board), deps=(board,))
    use_effect(lambda: docking.project(state), deps=(docking, state))
    with Tk.CTtkFrame(
        motion=Motion.OFF, on_mount=docking.mount, on_unmount=docking.unmount
    ):
        for region in keyed(state.regions, key=lambda r: r.id):
            with mount(Tk.mounts.pack(side="left", fill="both", expand=True)):
                with _Pane(board, region, docking):
                    for tab in keyed(region.tabs, key=lambda t: t.id):
                        advertise_mount(
                            tab.mount_name,
                            target=mount_key(tab.mount_name),
                            expose=True,
                        )


@pyrolyze
def surface(board, state):
    host = board.desktop.host
    with Window(
        "Gryth",
        width=1160,
        height=790,
        center=True,
        on_close_requested=board.desktop.stop,
    ):
        with Tk.CFrame():
            with mount(Tk.mounts.pack(fill="y", side="left")):
                with Tk.CFrame():
                    with mount(Tk.mounts.pack(fill="x")):
                        Tk.CFrame(on_mount=host.bar.attach, on_unmount=host.bar.detach)
                    with mount(Tk.mounts.pack(fill="both", expand=True)):
                        Tk.CFrame(
                            on_mount=host.sidebar.attach, on_unmount=host.sidebar.detach
                        )
            with mount(Tk.mounts.pack(fill="both", expand=True)):
                with DockedTabs(board, state):
                    for region in keyed(state.regions, key=lambda r: r.id):
                        for tab in keyed(region.tabs, key=lambda t: t.id):
                            advertise_mount(
                                tab.mount_name,
                                target=mount_key(tab.mount_name),
                                expose=True,
                            )
        with mount(child_windows):
            FloatingOutlet(board)
            for child in keyed(state.floating, key=lambda f: f):
                with FloatingTab(board, child):
                    advertise_mount(
                        child.tab.mount_name,
                        target=mount_key(child.tab.mount_name),
                        expose=True,
                    )


class Surface(BaseSurface):
    def __init__(self, w, m):
        super().__init__(w, m)
        self.body = tk.Canvas(w, highlightthickness=0)
        self.body.place(relwidth=1, relheight=1)
        self.scroll = tk.Scrollbar(w, command=self.body.yview)
        self.body.configure(yscrollcommand=self.scroll.set)
        self.body.bind("<MouseWheel>", self.wheel)
        if self.kind == "rail":
            handle = self.handle = tk.Frame(
                w, cursor="sb_h_double_arrow", takefocus=True, highlightthickness=1
            )
            handle.bind("<ButtonPress-1>", self.start)
            handle.bind(
                "<B1-Motion>", lambda e: self.shell.resize(e.x_root - self.delta)
            )
            for key, delta in (("Left", -10), ("Right", 10)):
                handle.bind(
                    "<" + key + ">",
                    lambda e, i=delta: self.shell.resize(
                        self.shell.desk.sidebar_width + i
                    ),
                )

    def start(self, e):
        self.delta = e.x_root - self.shell.desk.sidebar_width

    def wheel(self, e):
        if self.kind != "bar":
            self.body.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def window(self):
        return self.widget.winfo_toplevel()

    def place_float(self, point):
        w = self.window()
        x, y = point
        w.geometry(f"640x480+{x - 320}+{y - 12}")
        w.lift()

    def viewport_height(self):
        return self.widget.winfo_height()

    def width(self):
        return self.widget.winfo_width() - 18

    def begin(self, width):
        self.body.configure(bg=self.bg, yscrollincrement=25)
        if self.kind == "bar":
            h = round(64 * self.a.zoom)
            self.widget.configure(width=self.shell.menu_width(), height=h)
            self.body.delete("wall")
            im = self.shell.wallpaper()
            if im and width > 0:
                self.photo = ImageTk.PhotoImage(
                    crop(im, width + 18, h), master=self.widget
                )
                self.body.create_image(0, 0, anchor="nw", image=self.photo, tags="wall")
                self.body.tag_lower("wall")
        if self.kind == "rail":
            self.widget.configure(width=width)
            self.handle.configure(bg=self.t.accent)
            if width > 100:
                self.handle.place(relx=1, anchor="ne", relheight=1, width=7)
            else:
                self.handle.place_forget()

    def put(self, item, box, size):
        key = item.id
        t = self.t
        x, y, w, h = box
        if self.kind == "rail":
            w = max(1, w - 2)
        if key not in self.controls:
            if item.kind in ("heading", "number", "label", "hint"):
                c = tk.Label(
                    self.body,
                    anchor="e" if item.kind == "number" else "w",
                    justify="left",
                )
            elif item.kind == "input":
                c = tk.Entry(self.body)
                c.bind("<KeyRelease>", lambda e: self.invoke(key, c.get()))
                c.bind(
                    "<<Paste>>",
                    lambda e: c.after_idle(lambda: self.invoke(key, c.get())),
                )
            else:
                c = tk.Button(
                    self.body,
                    command=lambda: self.invoke(key),
                    compound="left",
                    cursor="hand2",
                )
                c.bind("<Return>", lambda e: c.invoke())
            c.frame = self.body.create_rectangle(x, y, x + w, y + h, width=0)
            c.slot = self.body.create_window(x, y, anchor="nw", window=c)
            c.bind("<MouseWheel>", self.wheel)
            c.bind("<FocusIn>", lambda e: self.ensure(c))
            self.controls[key] = c
        c = self.controls[key]
        selected = item.kind in ("choice", "card", "check") and item.value
        border = 0 if isinstance(c, tk.Label) else 2 if selected else 1
        self.body.coords(c.frame, x, y, x + w, y + h)
        self.body.itemconfigure(
            c.frame, fill=t.accent if selected else t.panel if border else self.bg
        )
        self.body.coords(c.slot, x + border, y + border)
        self.body.itemconfigure(
            c.slot, width=max(1, w - 2 * border), height=max(1, h - 2 * border)
        )
        primary = item.kind == "primary"
        c.configure(
            bg=t.accent if primary else self.bg,
            fg=("#111827" if t.scheme == "dark" else "white") if primary else t.text,
            highlightthickness=2,
            highlightcolor=t.text,
            highlightbackground=t.accent if selected else self.bg,
            font=("Segoe UI", -size, "bold" if item.kind == "heading" else "normal"),
            bd=0,
        )
        if isinstance(c, tk.Entry):
            c.configure(
                state="normal",
                insertbackground=t.text,
                relief="flat",
                bd=0,
                disabledbackground=t.panel,
            )
            if not hasattr(c, "hint"):
                c.hint = tk.Label(c, anchor="w")
                c.hint.bind("<Button-1>", lambda e: c.focus_set())
                c.bind("<FocusIn>", lambda e: c.hint.place_forget(), add="+")
                c.bind("<FocusOut>", lambda e: setattr(self, "last", None))
            c.hint.configure(
                text=item.label,
                bg=self.bg if item.enabled else t.panel,
                fg="#858c98",
                font=("Segoe UI", -size),
            )
            if not item.value and c.focus_get() != c:
                c.hint.place(x=3, relwidth=1, relheight=1)
            else:
                c.hint.place_forget()
            if c.get() != item.value:
                c.delete(0, "end")
                c.insert(0, item.value)
        else:
            c.configure(text=("✓ " if selected else "") + item.label)
            if isinstance(c, tk.Label):
                c.configure(wraplength=w)
            else:
                c.configure(
                    activebackground=t.panel,
                    activeforeground=t.text,
                    relief="flat",
                    bd=0,
                )
                if item.kind == "card":
                    c.photo = ImageTk.PhotoImage(
                        swatch(THEMES[key], self.a.zoom), master=c
                    )
                    c.configure(image=c.photo, anchor="w")
        c.configure(state="normal" if item.enabled else "disabled")

    def ensure(self, c):
        y = self.body.coords(c.slot)[1]
        if y < self.body.canvasy(0) or y + c.winfo_height() > self.body.canvasy(
            self.body.winfo_height()
        ):
            self.body.yview_moveto(max(0, y - 8) / self.height)

    def end(self, height):
        self.height = height
        self.body.configure(scrollregion=(0, 0, self.widget.winfo_width(), height))
        if self.kind != "bar" and height > self.widget.winfo_height() and self.items:
            self.scroll.place(
                relx=1,
                x=-7 if self.kind == "rail" else 0,
                anchor="ne",
                relheight=1,
                width=13,
            )
        else:
            self.scroll.place_forget()

    def remove(self, c):
        self.body.delete(c.slot)
        self.body.delete(c.frame)
        c.destroy()

    def close(self):
        for w in (self.body, self.scroll, getattr(self, "handle", None)):
            if w and w.winfo_exists():
                w.destroy()

    def focus_control(self, key):
        self.controls[key].focus_set()

    def focus(self):
        self.controls["menu"].focus_set()

    def menu(self, items):
        m = tk.Menu(self.widget, tearoff=False, bg=self.t.window, fg=self.t.text)
        for item in items:
            m.add_command(
                label=item.label,
                state="normal" if item.enabled and item.action else "disabled",
                command=lambda i=item: self.shell.desk.safe("menu", i.id, i.action),
            )
        b = self.controls["menu"]
        m.bind("<Unmap>", lambda e: m.after_idle(m.destroy))
        m.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())
        if m.winfo_exists():
            b.wait_window(m)


def run(root, d, seconds):
    w = root.host.root
    d.quit = w.quit

    def tick():
        d.host.tick()
        w.after(32, tick)

    def shortcut(e):
        chord = (
            "Mod+"
            + ("Shift+" if e.state & 1 else "")
            + ("/" if e.keysym == "slash" else e.keysym)
        )
        if not isinstance(e.widget, tk.Entry) and d.host.shortcut(chord):
            return "break"

    w.bind_all("<Control-Key>", shortcut, add="+")
    w.after(32, tick)
    if seconds:
        w.after(round(1000 * seconds), w.quit)
    return root.host.run()
