#!/usr/bin/env python3
import os, subprocess
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk

CSS = b"""
window { background-color: #16191e; border: 2px solid #478061; border-radius: 12px; }
label.title_lbl { color: #50fa7b; font-family: "MesloLGS NF", monospace; font-weight: bold; font-size: 10pt; }
label.sub_lbl { color: #8b9bb4; font-family: "MesloLGS NF", monospace; font-size: 8.5pt; }
entry.inp_box { background-color: #0f1216; color: #00ffcc; border: 1px solid #478061; border-radius: 7px; padding: 4px 8px; font-family: "MesloLGS NF", monospace; font-size: 9.5pt; }
treeview { background-color: #0f1216; color: #f8f8f2; font-family: "MesloLGS NF", monospace; font-size: 9.5pt; }
treeview:selected { background-color: #295340; color: #00ffcc; }
scrolledwindow { border: 1px solid #478061; border-radius: 7px; }
button.act_btn { background: #295340; color: #00ffcc; border: 1px solid #50fa7b; border-radius: 7px; font-family: "MesloLGS NF", monospace; font-weight: bold; font-size: 8.5pt; min-height: 26px; padding: 2px 8px; }
button.act_btn:hover { background: #478061; color: #ffffff; }
button.close_btn { background: transparent; color: #ff5555; border: none; font-weight: bold; font-size: 11pt; }
"""

def mpc_cmd(*args, stdin_text=None):
    p = subprocess.run(["mpc", *args], input=stdin_text, text=True, capture_output=True)
    return p.stdout

class UssmMpdBuilder(Gtk.Window):
    def __init__(self):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.set_title("Плейлисты MPD • USSM")
        self.set_decorated(False)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_default_size(540, 480)
        self.set_resizable(False)

        self.all_tracks = [line.strip() for line in mpc_cmd("listall").splitlines() if line.strip()]
        self.selected_set = set()

        pr = Gtk.CssProvider()
        pr.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), pr, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.connect("key-press-event", lambda _, e: Gtk.main_quit() if e.keyval == Gdk.KEY_Escape else False)
        self.connect("button-press-event", self.on_drag)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        root.set_margin_top(10); root.set_margin_bottom(12); root.set_margin_start(12); root.set_margin_end(12)
        self.add(root)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl_t = Gtk.Label(label="🎵 MPD PLAYLIST BUILDER • USSM")
        lbl_t.get_style_context().add_class("title_lbl")
        self.lbl_cnt = Gtk.Label(label=f"Треков: {len(self.all_tracks)} | Выбрано: 0")
        self.lbl_cnt.get_style_context().add_class("sub_lbl")
        btn_x = Gtk.Button(label="✕"); btn_x.get_style_context().add_class("close_btn")
        btn_x.connect("clicked", lambda *_: Gtk.main_quit())
        top.pack_start(lbl_t, False, False, 0); top.pack_start(self.lbl_cnt, True, True, 6); top.pack_end(btn_x, False, False, 0)
        root.pack_start(top, False, False, 0)

        f_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        self.ent_search = Gtk.Entry()
        self.ent_search.set_placeholder_text("🔍 Фильтр по исполнителю, альбому или названию...")
        self.ent_search.get_style_context().add_class("inp_box")
        self.ent_search.connect("changed", lambda *_: self.refill_list())

        b_all = Gtk.Button(label="☑ Видимые"); b_all.get_style_context().add_class("act_btn")
        b_all.connect("clicked", self.select_visible)
        b_none = Gtk.Button(label="☐ Сброс"); b_none.get_style_context().add_class("act_btn")
        b_none.connect("clicked", self.clear_all)
        f_row.pack_start(self.ent_search, True, True, 0)
        f_row.pack_start(b_all, False, False, 0)
        f_row.pack_start(b_none, False, False, 0)
        root.pack_start(f_row, False, False, 0)

        self.store = Gtk.ListStore(bool, str, str)
        self.tree = Gtk.TreeView(model=self.store)
        self.tree.set_headers_visible(False)

        r_tog = Gtk.CellRendererToggle()
        r_tog.connect("toggled", self.on_toggle)
        self.tree.append_column(Gtk.TreeViewColumn("", r_tog, active=0))

        r_txt = Gtk.CellRendererText()
        self.tree.append_column(Gtk.TreeViewColumn("Трек", r_txt, text=1))
        self.tree.connect("row-activated", self.on_row_activate)

        sc = Gtk.ScrolledWindow(); sc.add(self.tree)
        root.pack_start(sc, True, True, 2)

        s_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        self.ent_pl = Gtk.Entry()
        self.ent_pl.set_placeholder_text("Имя нового плейлиста (например: Вечерний_рок)")
        self.ent_pl.get_style_context().add_class("inp_box")

        b_save = Gtk.Button(label="💾 Сохранить")
        b_save.get_style_context().add_class("act_btn")
        b_save.connect("clicked", self.save_playlist)
        s_row.pack_start(self.ent_pl, True, True, 0)
        s_row.pack_start(b_save, False, False, 0)
        root.pack_start(s_row, False, False, 0)

        b_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6); b_row.set_homogeneous(True)
        b_play = Gtk.Button(label="▶ Играть выбранные")
        b_add = Gtk.Button(label="➕ В конец очереди")
        for b in (b_play, b_add):
            b.get_style_context().add_class("act_btn")
            b_row.pack_start(b, True, True, 0)
        b_play.connect("clicked", lambda *_: self.apply_queue(replace=True))
        b_add.connect("clicked", lambda *_: self.apply_queue(replace=False))
        root.pack_start(b_row, False, False, 2)

        self.refill_list()
        self.show_all()

    def on_drag(self, _, e):
        if e.button == 1 and e.y < 36:
            self.begin_move_drag(e.button, int(e.x_root), int(e.y_root), e.time)
        return False

    def update_counter(self):
        self.lbl_cnt.set_text(f"Треков: {len(self.all_tracks)} | Выбрано: {len(self.selected_set)}")

    def refill_list(self):
        q = self.ent_search.get_text().strip().lower()
        self.store.clear()
        for path in self.all_tracks:
            if not q or q in path.lower():
                pretty, _ = os.path.splitext(os.path.basename(path))
                folder = os.path.basename(os.path.dirname(path))
                label = f"{folder} — {pretty}" if folder and folder != "." else pretty
                self.store.append([path in self.selected_set, label, path])
        self.update_counter()

    def on_toggle(self, _, row_path):
        it = self.store.get_iter(row_path)
        cur_val, _, track = self.store.get(it, 0, 1, 2)
        new_val = not cur_val
        self.store.set_value(it, 0, new_val)
        if new_val: self.selected_set.add(track)
        else: self.selected_set.discard(track)
        self.update_counter()

    def on_row_activate(self, _, row_path, __):
        self.on_toggle(None, row_path)

    def select_visible(self, _):
        it = self.store.get_iter_first()
        while it:
            _, _, track = self.store.get(it, 0, 1, 2)
            self.store.set_value(it, 0, True)
            self.selected_set.add(track)
            it = self.store.iter_next(it)
        self.update_counter()

    def clear_all(self, _):
        self.selected_set.clear()
        it = self.store.get_iter_first()
        while it:
            self.store.set_value(it, 0, False)
            it = self.store.iter_next(it)
        self.update_counter()

    def ordered_selected(self):
        return [t for t in self.all_tracks if t in self.selected_set]

    def apply_queue(self, replace=True):
        tracks = self.ordered_selected()
        if not tracks:
            self.lbl_cnt.set_text("Сначала отметь треки галочками!")
            return
        if replace:
            mpc_cmd("clear")
        mpc_cmd("add", stdin_text="\n".join(tracks) + "\n")
        if replace:
            mpc_cmd("play")
        self.lbl_cnt.set_text(f"{'Запущено' if replace else 'Добавлено'}: {len(tracks)} треков!")

    def save_playlist(self, _):
        tracks = self.ordered_selected()
        name = self.ent_pl.get_text().strip().replace("/", "_")
        if not tracks or not name:
            self.lbl_cnt.set_text("Отметь треки и введи имя плейлиста!")
            return
        pl_dir = os.path.expanduser("~/.config/mpd/playlists")
        os.makedirs(pl_dir, exist_ok=True)
        fn = os.path.join(pl_dir, f"{name}.m3u")
        with open(fn, "w", encoding="utf-8") as f:
            f.write("\n".join(tracks) + "\n")
        self.lbl_cnt.set_text(f"Сохранено: {name}.m3u ({len(tracks)} тр.)")

if __name__ == "__main__":
    w = UssmMpdBuilder()
    w.connect("destroy", Gtk.main_quit)
    Gtk.main()
