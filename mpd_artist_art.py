#!/usr/bin/env python3
import json, os, re, shutil, subprocess, sys, time, urllib.parse, urllib.request
from itertools import islice

def detect_music_dir():
    for cfg in (os.path.expanduser("~/.config/mpd/mpd.conf"), "/etc/mpd.conf"):
        if os.path.isfile(cfg):
            for l in open(cfg, encoding="utf-8", errors="ignore"):
                if l.strip().startswith("music_directory"):
                    parts = l.split("\"")
                    if len(parts) >= 2:
                        return os.path.expanduser(parts[1])
    for d in ("~/Music", "~/Музыка"):
        if os.path.isdir(os.path.expanduser(d)):
            return os.path.expanduser(d)
    return os.path.expanduser("~/Music")

MUSIC_DIR = detect_music_dir()
CACHE_DIR = os.path.expanduser("~/.cache/mpd_artists")
CURRENT_IMG = os.path.join(CACHE_DIR, "current.jpg")
TMP_IMG = os.path.join(CACHE_DIR, "tmp_cover.jpg")
os.makedirs(CACHE_DIR, exist_ok=True)

def fix_cp1251(s):
    if not s:
        return s
    s = "".join(ch for ch in s if ord(ch) >= 32)
    if not s:
        return s
    if any(0xC0 <= ord(c) <= 0xFF for c in s):
        try:
            return s.encode("latin1").decode("cp1251")
        except Exception:
            pass
    return s

def safe_name(text):
    clean = re.sub(r"[^a-zA-Zа-яА-ЯёЁ0-9]+", "_", text.strip().lower().replace("ё", "е"))
    return clean.strip("_") or "unknown"

def find_cached_photo(artist):
    key = safe_name(artist)
    if not key or key == "unknown":
        return None
    exact = os.path.join(CACHE_DIR, f"{key}.jpg")
    if os.path.exists(exact) and os.path.getsize(exact) > 2000:
        return exact
    for fn in os.listdir(CACHE_DIR):
        if not fn.lower().endswith((".jpg", ".jpeg", ".png")):
            continue
        if fn.startswith(("current", "tmp_", "notify_", "embedded_")):
            continue
        if safe_name(os.path.splitext(fn)[0]) == key:
            full = os.path.join(CACHE_DIR, fn)
            if os.path.getsize(full) > 2000:
                return full
    return None

def clean_artist_from_filename(fpath):
    base = os.path.splitext(os.path.basename(fpath))[0]
    base = re.sub(r"^\d{1,3}[\.\-\s_]+", "", base)
    base = re.split(r"[\(\[\{]", base)[0].replace("_", " ").strip()
    if " - " in base:
        left, right = base.split(" - ", 1)
        return left.strip(), right.strip()
    words = base.split()
    return " ".join(islice(words, 0, 2)).strip(), ""

def extract_embedded_art(rel_path):
    if not rel_path:
        return None
    full_path = os.path.join(MUSIC_DIR, rel_path)
    if not os.path.exists(full_path):
        return None
    if os.path.exists(TMP_IMG):
        os.remove(TMP_IMG)
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", full_path, "-an", "-vcodec", "mjpeg", "-f", "image2", TMP_IMG],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5
        )
        if os.path.exists(TMP_IMG) and os.path.getsize(TMP_IMG) > 1000:
            return TMP_IMG
    except Exception:
        pass
    return None

def query_wiki_photo(artist, lang="ru"):
    try:
        q = urllib.parse.quote(artist)
        s_url = f"https://{lang}.wikipedia.org/w/api.php?action=query&list=search&srsearch={q}&srlimit=3&format=json"
        req = urllib.request.Request(s_url, headers={"User-Agent": "Obsidian21-MPD/1.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for h in data.get("query", {}).get("search", []):
            title = urllib.parse.quote(h["title"].replace(" ", "_"))
            sum_url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{title}"
            req2 = urllib.request.Request(sum_url, headers={"User-Agent": "Obsidian21-MPD/1.0"})
            with urllib.request.urlopen(req2, timeout=4) as resp2:
                sdata = json.loads(resp2.read().decode("utf-8"))
            thumb = sdata.get("originalimage", {}).get("source") or sdata.get("thumbnail", {}).get("source")
            if thumb and not thumb.lower().endswith(".svg"):
                return thumb
    except Exception:
        pass
    return None

def fetch_online_photo(artist):
    cached = find_cached_photo(artist)
    if cached:
        return cached
    fname = os.path.join(CACHE_DIR, f"{safe_name(artist)}.jpg")
    q = urllib.parse.quote(artist)
    pic_url = None
    try:
        host = ".".join(("itunes", "apple", "com"))
        req = urllib.request.Request(f"https://{host}/search?term={q}&entity=song&limit=1", headers={"User-Agent": "Obsidian21-MPD/1.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            first = next(iter(json.loads(resp.read().decode("utf-8")).get("results", [])), None)
        if first and first.get("artworkUrl100"):
            pic_url = first.get("artworkUrl100").replace("100x100bb", "500x500bb")
    except Exception:
        pass
    if not pic_url:
        pic_url = query_wiki_photo(artist, "ru") or query_wiki_photo(artist, "en")
    if not pic_url:
        try:
            host_d = ".".join(("api", "deezer", "com"))
            req_d = urllib.request.Request(f"https://{host_d}/search/artist?q={q}&limit=1", headers={"User-Agent": "Obsidian21-MPD/1.0"})
            with urllib.request.urlopen(req_d, timeout=4) as resp_d:
                first_d = next(iter(json.loads(resp_d.read().decode("utf-8")).get("data", [])), None)
            if first_d:
                pic_url = first_d.get("picture_big") or first_d.get("picture_medium")
        except Exception:
            pass
    if not pic_url and any(sep in artist for sep in ("&", ",", "feat", "ft.")):
        main_a = re.split(r"\s*(?:&amp;|&|,|feat\.?|ft\.?)\s*", artist, flags=re.I)[0].strip()
        if main_a and main_a != artist:
            return fetch_online_photo(main_a)
    if not pic_url:
        return None
    try:
        req_img = urllib.request.Request(pic_url, headers={"User-Agent": "Obsidian21-MPD/1.0"})
        with urllib.request.urlopen(req_img, timeout=6) as r_img:
            raw = r_img.read()
        if len(raw) > 2000:
            with open(fname, "wb") as f:
                f.write(raw)
            return fname
    except Exception:
        pass
    return None

def scan_all_library(limit=500):
    junk = {"разные", "various", "various artists", "сборник", "va", "unknown", "неизвестный исполнитель", ""}
    artists = set()
    try:
        out = subprocess.check_output(["mpc", "list", "artist"], stderr=subprocess.DEVNULL).decode("utf-8", errors="ignore")
        for line in out.splitlines():
            a = fix_cp1251(line.strip())
            if a and a.lower() not in junk:
                artists.add(a)
        files_out = subprocess.check_output(["mpc", "listall"], stderr=subprocess.DEVNULL).decode("utf-8", errors="ignore")
        for fpath in files_out.splitlines():
            if fpath.startswith("Best/"):
                a, _ = clean_artist_from_filename(fpath)
                if a and a.lower() not in junk:
                    artists.add(a)
    except Exception:
        pass
    downloaded = 0
    for a in sorted(artists):
        if find_cached_photo(a):
            continue
        res = fetch_online_photo(a)
        if res:
            downloaded += 1
            print(f"🎨 Найдено фото: {a} -> {os.path.basename(res)}", flush=True)
            if downloaded >= limit:
                break
    print(f"✅ Готово! Докачано новых портретов: {downloaded}")

last_file = ""

def on_track_change():
    global last_file
    try:
        state = subprocess.check_output(["mpc", "status"], stderr=subprocess.DEVNULL).decode("utf-8", errors="ignore")
        if "playing" not in state and "paused" not in state:
            return
        fpath = subprocess.check_output(["mpc", "current", "-f", "%file%"], stderr=subprocess.DEVNULL).decode("utf-8", errors="ignore").strip()
        if not fpath:
            return
        artist = fix_cp1251(subprocess.check_output(["mpc", "current", "-f", "%artist%"], stderr=subprocess.DEVNULL).decode("utf-8", errors="ignore").strip())
        title = fix_cp1251(subprocess.check_output(["mpc", "current", "-f", "%title%"], stderr=subprocess.DEVNULL).decode("utf-8", errors="ignore").strip())
        album = fix_cp1251(subprocess.check_output(["mpc", "current", "-f", "%album%"], stderr=subprocess.DEVNULL).decode("utf-8", errors="ignore").strip())
        if fpath == last_file and os.path.exists(CURRENT_IMG):
            return
        last_file = fpath
        if fpath.startswith("Best/"):
            artist = ""
        junk = {"разные", "various", "various artists", "сборник", "va", "unknown", "неизвестный исполнитель"}
        if (not artist or artist.lower() in junk) and fpath:
            try:
                import mpd_shazam
                sh = mpd_shazam.identify_track(fpath, write_tags=True)
                if sh and sh.get("artist"):
                    artist, title = sh["artist"], sh["title"]
            except Exception:
                pass
        if (not artist or artist.lower() in junk) and fpath:
            artist, title_f = clean_artist_from_filename(fpath)
            if not title and title_f:
                title = title_f
        if not title:
            title = "Без названия"
        photo = find_cached_photo(artist) if artist else None
        if not photo:
            photo = extract_embedded_art(fpath)
            if photo and artist and artist.lower() not in junk:
                saved_art = os.path.join(CACHE_DIR, f"{safe_name(artist)}.jpg")
                try:
                    shutil.copyfile(photo, saved_art)
                    photo = saved_art
                except Exception:
                    pass
        if not photo and artist:
            photo = fetch_online_photo(artist)
        if photo and os.path.exists(photo):
            shutil.copyfile(photo, TMP_IMG + ".swap")
            os.replace(TMP_IMG + ".swap", CURRENT_IMG)
            notify_img = os.path.join(CACHE_DIR, f"notify_{int(time.time() * 1000)}.jpg")
            for old_n in os.listdir(CACHE_DIR):
                if old_n.startswith("notify_"):
                    try:
                        os.remove(os.path.join(CACHE_DIR, old_n))
                    except Exception:
                        pass
            shutil.copyfile(photo, notify_img)
            ico_arg = ["-i", notify_img]
        else:
            if os.path.exists(CURRENT_IMG):
                os.remove(CURRENT_IMG)
            ico_arg = ["-i", "audio-x-generic"]
        if "playing" in state:
            a_ok = fix_cp1251(artist) or "MPD"
            t_ok = fix_cp1251(title)
            al_ok = fix_cp1251(album)
            body = f"{t_ok}\n<i>{al_ok}</i>" if al_ok else t_ok
            subprocess.run(("notify-send", "-a", "MPD", *ico_arg, a_ok, body), stderr=subprocess.DEVNULL)
    except Exception:
        pass

if __name__ == "__main__":
    if "--scan-all" in sys.argv:
        scan_all_library(limit=500)
        sys.exit(0)
    for _ in range(15):
        try:
            subprocess.check_output(["mpc", "status"], stderr=subprocess.DEVNULL)
            break
        except Exception:
            time.sleep(1)
    on_track_change()
    while True:
        try:
            subprocess.run(["mpc", "idle", "player"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
            on_track_change()
        except Exception:
            time.sleep(2)
