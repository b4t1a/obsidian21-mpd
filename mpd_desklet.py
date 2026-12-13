#!/usr/bin/env python3
import subprocess
import os, re, socket, threading, time
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib
from itertools import islice

CURRENT_IMG = os.path.expanduser("~/.cache/mpd_artists/current.jpg")

CSS = b"""
window {
    background-color: rgba(33, 33, 33, 0.90);
    border: 1px solid rgba(110, 110, 110, 0.65);
    border-radius: 14px;
}
label.artist {
    color: #9ee7dc;
    font-weight: bold;
    font-size: 11pt;
}
label.title {
    color: #e6eaee;
    font-size: 10pt;
}
label.time {
    color: #b0bec5;
    font-size: 8.5pt;
}
progressbar trough {
    background-color: rgba(58, 58, 58, 0.85);
    border-radius: 4px;
    min-height: 6px;
}
progressbar progress {
    background-color: #9ee7dc;
    border-radius: 4px;
    min-height: 6px;
}
button.ctrl {
    background-color: rgba(48, 48, 48, 0.90);
    background-image: none;
    color: #e6eaee;
    border: 1px solid #4a4a4a;
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 10pt;
    font-weight: bold;
}
button.ctrl:hover {
    background-color: #3d3d3d;
    background-image: none;
    color: #ffffff;
    border-color: #9ee7dc;
}
"""

def mpd_query(commands):
    res = {}
    try:
        with socket.create_connection(("127.0.0.1", 6600), timeout=0.5) as s:
            s.recv(128)
            payload = "\n".join(commands) + "\nclose\n"
            s.sendall(payload.encode("utf-8"))
            chunks = []
            while True:
                data = s.recv(4096)
                if not data:
                    break
                chunks.append(data.decode("utf-8", errors="ignore"))
            for line in "".join(chunks).splitlines():
                if ": " in line:
                    k, v = line.split(": ", 1)
                    res[k.strip()] = v.strip()
    except Exception:
        pass
    return res

def mpd_list_sources():
    playlists, dirs = [], []
    try:
        with socket.create_connection(("127.0.0.1", 6600), timeout=0.6) as s:
            s.recv(128)
            s.sendall(b"listplaylists\nlsinfo \"\"\nclose\n")
            chunks = []
            while True:
                data = s.recv(4096)
                if not data:
                    break
                chunks.append(data.decode("utf-8", errors="ignore"))
            for line in "".join(chunks).splitlines():
                if line.startswith("playlist: "):
                    playlists.append(line.split(": ", 1)[1].strip())
                elif line.startswith("directory: "):
                    dirs.append(line.split(": ", 1)[1].strip())
    except Exception:
        pass
    return sorted(playlists), sorted(dirs)

def fix_cp1251(s):
    if not s: return s
    s = "".join(ch for ch in s if ord(ch) >= 32)
    if not s:
        return s
    if any(0xC0 <= ord(c) <= 0xFF for c in s):
        try:
            return s.encode("latin1").decode("cp1251")
        except Exception:
            pass
    return s

class MpdDesklet(Gtk.Window):
    def __init__(self):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.set_title("MPD Desklet")
        self.set_decorated(False)
        self.set_deletable(False)
        self.connect("delete-event", lambda w, e: True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.DESKTOP)
        self.set_keep_below(True)
        self.stick()
        self.set_resizable(False)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual and screen.is_composited():
            self.set_visual(visual)
        self.set_app_paintable(True)

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        self.last_img_mtime = 0
        self.random_state = "0"

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_left(12)
        root.set_margin_right(14)
        self.add(root)

        self.cover = Gtk.Image()
        self.cover.set_size_request(96, 96)
        cov_btn = Gtk.Button()
        cov_btn.set_relief(Gtk.ReliefStyle.NONE)
        cov_btn.set_can_focus(False)
        cov_btn.set_tooltip_text("Нажмите, чтобы выбрать фото исполнителя")
        cov_btn.add(self.cover)
        cov_btn.connect("clicked", lambda *_: self.open_picker())
        root.pack_start(cov_btn, False, False, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        right.set_size_request(240, -1)
        root.pack_start(right, True, True, 0)

        self.lbl_artist = Gtk.Label(label="MPD Музыка")
        self.lbl_artist.get_style_context().add_class("artist")
        self.lbl_artist.set_xalign(0.0)
        self.lbl_artist.set_ellipsize(3)
        self.lbl_artist.set_max_width_chars(26)
        right.pack_start(self.lbl_artist, False, False, 0)

        self.lbl_title = Gtk.Label(label="Ожидание...")
        self.lbl_title.get_style_context().add_class("title")
        self.lbl_title.set_xalign(0.0)
        self.lbl_title.set_ellipsize(3)
        self.lbl_title.set_max_width_chars(28)
        right.pack_start(self.lbl_title, False, False, 0)

        self.pbar = Gtk.ProgressBar()
        right.pack_start(self.pbar, False, False, 2)

        bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        right.pack_start(bottom, False, False, 0)

        self.lbl_time = Gtk.Label(label="⏹ 0:00 / 0:00")
        self.lbl_time.get_style_context().add_class("time")
        bottom.pack_start(self.lbl_time, False, False, 0)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        bottom.pack_end(btns, False, False, 0)

        for ico, tip, act in [
            ("◀◀", "Предыдущий трек", "prev"),
            ("▶❚❚", "Пауза / Играть", "toggle"),
            ("■", "Стоп", "stop"),
            ("▶▶", "Следующий трек", "next"),
            ("⇄", "Случайный порядок", "random"),
            ("☰", "Выбрать плейлист / папку", "playlists"),
        ]:
            b = Gtk.Button(label=ico)
            b.set_tooltip_text(tip)
            b.get_style_context().add_class("ctrl")
            b.connect("clicked", self.on_btn, act)
            btns.pack_start(b, False, False, 0)

        self.set_default_cover()
        self.add_events(Gdk.EventMask.ALL_EVENTS_MASK)
        self.show_all()

        mon = screen.get_primary_monitor()
        geom = screen.get_monitor_workarea(mon)
        w, h = self.get_size()
        self.move(30, screen.get_height() - 125)

        t = threading.Thread(target=self.bg_loop, daemon=True)
        t.start()

    def on_btn(self, _widget, act):
        if act == "playlists":
            self.show_playlists_menu(_widget)
            return
        def send():
            if act == "prev":
                mpd_query(("previous",))
            elif act == "next":
                mpd_query(("next",))
            elif act == "stop":
                mpd_query(("stop",))
            elif act == "toggle":
                st = mpd_query(("status",)).get("state", "stop")
                mpd_query(("pause 1",) if st == "play" else ("play",))
            elif act == "random":
                nxt = "0" if self.random_state == "1" else "1"
                mpd_query((f"random {nxt}",))
            self.poll_once()
        threading.Thread(target=send, daemon=True).start()

    def set_default_cover(self):
        try:
            pb = Gtk.IconTheme.get_default().load_icon("audio-x-generic", 84, 0)
            self.cover.set_from_pixbuf(pb)
        except Exception:
            self.cover.set_from_icon_name("audio-x-generic", Gtk.IconSize.DIALOG)

    def refresh_cover(self):
        if os.path.exists(CURRENT_IMG):
            try:
                sig = (os.path.getmtime(CURRENT_IMG), os.path.getsize(CURRENT_IMG))
                if sig != self.last_img_mtime:
                    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(CURRENT_IMG, 96, 96, True)
                    self.cover.set_from_pixbuf(pb)
                    self.last_img_mtime = sig
                return
            except Exception:
                pass
        if self.last_img_mtime != -1:
            self.set_default_cover()
            self.last_img_mtime = -1

    def on_cover_click(self, _widget, event):
        if event.button == 1:
            self.open_picker()
            return True
        return False

    def open_picker(self):
        art = self.lbl_artist.get_text().strip()
        if art in ("MPD Плеер", "MPD Музыка", "Неизвестный исполнитель"):
            art = ""
        subprocess.Popen((os.path.expanduser("~/.local/bin/obsidian_artist_picker.py"), art), start_new_session=True)

    def poll_once(self):
        data = mpd_query(("status", "currentsong"))
        GLib.idle_add(self.apply_ui, data)

    def show_playlists_menu(self, widget):
        menu = Gtk.Menu()
        playlists, dirs = mpd_list_sources()

        item_all = Gtk.MenuItem(label="🎵 Вся фонотека")
        item_all.connect("activate", lambda *_: mpd_query(["clear", 'add ""', "play"]))
        menu.append(item_all)

        if playlists:
            menu.append(Gtk.SeparatorMenuItem())
            for pl in playlists:
                it = Gtk.MenuItem(label=f"📜 {pl}")
                it.connect("activate", lambda _, name=pl: mpd_query(["clear", f'load "{name}"', "play"]))
                menu.append(it)

        if dirs:
            menu.append(Gtk.SeparatorMenuItem())
            for d in dirs:
                it = Gtk.MenuItem(label=f"📁 {d}")
                it.connect("activate", lambda _, folder=d: mpd_query(["clear", f'add "{folder}"', "play"]))
                menu.append(it)

        menu.append(Gtk.SeparatorMenuItem())
        item_pic = Gtk.MenuItem(label="🖼 Выбрать фото исполнителя")
        item_pic.connect("activate", lambda *_: self.open_picker())
        menu.append(item_pic)

        item_upd = Gtk.MenuItem(label="🔄 Обновить базу MPD")
        item_upd.connect("activate", lambda *_: mpd_query(["update"]))
        menu.append(item_upd)

        menu.show_all()
        menu.popup_at_widget(widget, Gdk.Gravity.NORTH_EAST, Gdk.Gravity.SOUTH_EAST, None)

    def bg_loop(self):
        while True:
            self.poll_once()
            time.sleep(1.5)

    def apply_ui(self, data):
        st = data.get("state", "stop")
        self.random_state = data.get("random", "0")
        fpath = data.get("file", "").strip()
        if fpath.startswith("Best/"):
            base = re.sub(r"^\d+[\s._-]+", "", os.path.splitext(os.path.basename(fpath))[0]).strip()
            if " - " in base:
                a_f, t_f = base.split(" - ", 1)
                self.lbl_artist.set_text(a_f.strip())
                self.lbl_title.set_text(t_f.strip())
                data["Artist"], data["Title"] = a_f.strip(), t_f.strip()
        artist = data.get("Artist", "").strip()
        title = data.get("Title", "").strip()
        fpath = data.get("file", "").strip()

        if not artist and fpath:
            base = os.path.splitext(os.path.basename(fpath)).pop(0)
            base = base.split("(").pop(0).replace("_", " ").strip()
            if " - " in base:
                artist, title_f = base.split(" - ", 1)
                if not title:
                    title = title_f.strip()
            else:
                artist = base

        if st == "stop" and not fpath:
            self.lbl_artist.set_text("MPD Плеер")
            self.lbl_title.set_text("Музыка остановлена")
        else:
            self.lbl_artist.set_text(fix_cp1251(artist) or "Неизвестный исполнитель")
            self.lbl_title.set_text(fix_cp1251(title) or "Без названия")

        ico = "▶" if st == "play" else ("⏸" if st == "pause" else "⏹")
        el_s, dur_s = 0.0, 0.0
        if "time" in data and ":" in data.get("time", ""):
            parts = data.get("time").split(":")
            el_s = float(next(islice(parts, 0, 1), 0))
            dur_s = float(next(islice(parts, 1, 2), 0))
        elif "elapsed" in data:
            el_s = float(data.get("elapsed", 0))
            dur_s = float(data.get("duration", 0))

        frac = min(1.0, el_s / dur_s) if dur_s > 0 else 0.0
        em, es = divmod(int(el_s), 60)
        dm, ds = divmod(int(dur_s), 60)
        self.lbl_time.set_text(f"{ico} {em}:{es:02d} / {dm}:{ds:02d}")
        self.pbar.set_fraction(frac)
        self.refresh_cover()
        return False

win = MpdDesklet()
win.connect("destroy", Gtk.main_quit)
Gtk.main()
