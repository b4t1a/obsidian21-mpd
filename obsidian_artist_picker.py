#!/usr/bin/env python3
import sys, os, re, json, shutil, hashlib, threading, urllib.request, urllib.parse
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib

CACHE_DIR = os.path.expanduser("~/.cache/mpd_artists")
CURRENT_IMG = os.path.join(CACHE_DIR, "current.jpg")
UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
os.makedirs(CACHE_DIR, exist_ok=True)

def safe_name(name):
    clean = "".join(ch if ch.isalnum() else "_" for ch in name.strip())
    return clean.strip("_") or "unknown"

CSS = b"""
window { background-color: #0f1318; border: 1px solid #2c3542; }
entry { background-color: #151a21; color: #ffffff; border: 1px solid #2c3542; border-radius: 5px; padding: 5px 8px; }
button.obs-btn { background-color: #18202a; color: #9ee7dc; border: 1px solid #2c3542; border-radius: 5px; padding: 4px 10px; font-weight: bold; }
button.obs-btn:hover { background-color: #232c38; border-color: #9ee7dc; }
button.pic-btn { background-color: #151a21; border: 1px solid #2c3542; border-radius: 8px; padding: 6px; }
button.pic-btn:hover { background-color: #1c2430; border-color: #9ee7dc; }
label.dim { color: #8b98a8; font-size: 9pt; }
label.cap { color: #e6eaee; font-size: 8pt; }
"""

class ArtistPicker(Gtk.Window):
    def __init__(self, artist_name=""):
        super().__init__(title="Obsidian21 :: Выбор фото исполнителя")
        self.set_default_size(580, 440)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.target_artist = artist_name.strip()

        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root.set_margin_top(10); root.set_margin_bottom(10); root.set_margin_start(10); root.set_margin_end(10)
        self.add(root)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.ent = Gtk.Entry()
        self.ent.set_text(self.target_artist)
        self.ent.set_placeholder_text("Имя исполнителя или группы...")
        self.ent.connect("activate", lambda *_: self.do_search())
        top.pack_start(self.ent, True, True, 0)

        b_find = Gtk.Button(label="🔍 Найти фото")
        b_find.get_style_context().add_class("obs-btn")
        b_find.connect("clicked", lambda *_: self.do_search())
        top.pack_start(b_find, False, False, 0)
        root.pack_start(top, False, False, 0)

        self.grid = Gtk.FlowBox()
        self.grid.set_valign(Gtk.Align.START)
        self.grid.set_max_children_per_line(4)
        self.grid.set_min_children_per_line(2)
        self.grid.set_selection_mode(Gtk.SelectionMode.NONE)
        self.grid.set_row_spacing(8)
        self.grid.set_column_spacing(8)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.add(self.grid)
        root.pack_start(sw, True, True, 0)

        self.st = Gtk.Label(label="Кликните по понравившемуся портрету, чтобы установить в плеер")
        self.st.get_style_context().add_class("dim")
        self.st.set_xalign(0.0)
        root.pack_start(self.st, False, False, 0)

        self.connect("key-press-event", lambda w, e: self.destroy() if e.keyval == Gdk.KEY_Escape else False)
        self.show_all()
        if self.target_artist:
            self.do_search()

    def fetch_urls(self, query):
        results = []
        # 1. Deezer Artist API (прямые квадратные портреты 500x500)
        try:
            host = "https://" + ".".join(("api", "deezer", "com"))
            u = host + "/search/artist?q=" + urllib.parse.quote(query) + "&limit=6"
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            data = json.loads(urllib.request.urlopen(req, timeout=8).read().decode("utf-8", errors="ignore"))
            for a in data.get("data", []):
                pic = a.get("picture_big") or a.get("picture_medium")
                if pic and "artist//" not in pic:
                    results.append((a.get("name", query), pic))
        except Exception:
            pass
        # 2. Wikimedia Commons (если меньше 6 фото или редкий классический композитор)
        if len(results) < 6:
            try:
                whost = "https://" + ".".join(("commons", "wikimedia", "org"))
                params = urllib.parse.urlencode({
                    "action": "query", "generator": "search", "gsrsearch": f"filetype:bitmap {query}",
                    "gsrnamespace": 6, "gsrlimit": 6, "prop": "imageinfo", "iiprop": "url",
                    "iiurlwidth": 300, "format": "json"
                })
                req = urllib.request.Request(whost + "/w/api.php?" + params, headers={"User-Agent": UA})
                wdata = json.loads(urllib.request.urlopen(req, timeout=8).read().decode("utf-8", errors="ignore"))
                for page in wdata.get("query", {}).get("pages", {}).values():
                    ii = page.get("imageinfo", [{}])[0]
                    turl = ii.get("thumburl") or ii.get("url")
                    if turl:
                        results.append((page.get("title", "").replace("File:", "")[:24], turl))
            except Exception:
                pass
        return results[:8]

    def do_search(self):
        q = self.ent.get_text().strip()
        if not q: return
        if not self.target_artist:
            self.target_artist = q
        for ch in self.grid.get_children():
            self.grid.remove(ch)
        self.st.set_text(f"⏳ Ищу фото для «{q}»...")

        def worker():
            items = self.fetch_urls(q)
            if not items:
                GLib.idle_add(self.st.set_text, "Фото не найдены — попробуйте уточнить имя латиницей или по-русски")
                return
            loaded = 0
            for idx, (label, url) in enumerate(items):
                tmp_f = os.path.join(CACHE_DIR, f"pick_{idx}.jpg")
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": UA})
                    with urllib.request.urlopen(req, timeout=8) as r, open(tmp_f, "wb") as f:
                        f.write(r.read())
                    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(tmp_f, 118, 118, True)
                    GLib.idle_add(self.add_card, label, tmp_f, pb)
                    loaded += 1
                except Exception:
                    pass
            GLib.idle_add(self.st.set_text, f"Найдено вариантов: {loaded}. Нажмите на фото, чтобы применить.")

        threading.Thread(target=worker, daemon=True).start()

    def add_card(self, label, img_path, pixbuf):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        img = Gtk.Image.new_from_pixbuf(pixbuf)
        lbl = Gtk.Label(label=label[:18])
        lbl.get_style_context().add_class("cap")
        box.pack_start(img, False, False, 0)
        box.pack_start(lbl, False, False, 0)

        btn = Gtk.Button()
        btn.get_style_context().add_class("pic-btn")
        btn.add(box)
        btn.connect("clicked", lambda *_: self.apply_photo(img_path))
        self.grid.add(btn)
        self.grid.show_all()

    def apply_photo(self, chosen_file):
        target = self.target_artist or self.ent.get_text().strip()
        if target:
            dest = os.path.join(CACHE_DIR, f"{safe_name(target)}.jpg")
            shutil.copy2(chosen_file, dest)
        shutil.copy2(chosen_file, CURRENT_IMG)
        self.destroy()

if __name__ == "__main__":
    name = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else ""
    win = ArtistPicker(name)
    win.connect("destroy", Gtk.main_quit)
    Gtk.main()
