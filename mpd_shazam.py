#!/usr/bin/env python3
import asyncio, json, os, re, shutil, subprocess, sys, urllib.request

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
META_DB = os.path.join(CACHE_DIR, "track_meta.json")
SHAZAM_PY = os.path.expanduser("~/.local/share/shazam-venv/bin/python")
os.makedirs(CACHE_DIR, exist_ok=True)

def safe_name(text):
    clean = re.sub(r"[^a-zA-Zа-яА-ЯёЁ0-9]+", "_", text.strip().lower().replace("ё", "е"))
    return clean.strip("_") or "unknown"

def load_db():
    if os.path.exists(META_DB):
        try:
            with open(META_DB, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def save_db(db):
    tmp = META_DB + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)
    os.replace(tmp, META_DB)

def recognize_via_shazam(full_path):
    if not os.path.exists(SHAZAM_PY):
        return None
    code = (
        "import asyncio, json, sys\n"
        "from shazamio import Shazam\n"
        "async def run():\n"
        "    s = Shazam()\n"
        "    res = await s.recognize(sys.argv[1])\n"
        "    t = res.get('track', {})\n"
        "    imgs = t.get('images', {})\n"
        "    cov = imgs.get('coverarthq') or imgs.get('coverart') or ''\n"
        "    print(json.dumps({'artist': t.get('subtitle', ''), 'title': t.get('title', ''), 'cover': cov}, ensure_ascii=False))\n"
        "asyncio.run(run())\n"
    )
    try:
        out = subprocess.check_output([SHAZAM_PY, "-W", "ignore", "-c", code, full_path], stderr=subprocess.DEVNULL, timeout=25).decode("utf-8").strip()
        lines = [l for l in out.splitlines() if l.startswith("{")]
        if lines:
            data = json.loads(lines[-1])
            if data.get("artist") and data.get("title"):
                return data
    except Exception:
        pass
    return None

def write_id3_tags(full_path, artist, title):
    if not full_path.lower().endswith(".mp3") or not shutil.which("ffmpeg"):
        return False
    tmp_mp3 = full_path + ".tagtmp.mp3"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", full_path, "-codec", "copy",
             "-metadata", f"artist={artist}", "-metadata", f"title={title}", tmp_mp3],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10
        )
        if os.path.exists(tmp_mp3) and os.path.getsize(tmp_mp3) - 10000 == abs(os.path.getsize(tmp_mp3) - 10000):
            os.replace(tmp_mp3, full_path)
            return True
    except Exception:
        pass
    if os.path.exists(tmp_mp3):
        os.remove(tmp_mp3)
    return False

def identify_track(rel_path, write_tags=False):
    db = load_db()
    if rel_path in db and db[rel_path].get("artist"):
        return db[rel_path]
    full_path = rel_path if os.path.isabs(rel_path) else os.path.join(MUSIC_DIR, rel_path)
    if not os.path.exists(full_path):
        return None
    info = recognize_via_shazam(full_path)
    if info:
        db[rel_path] = info
        save_db(db)
        if info.get("cover"):
            art_file = os.path.join(CACHE_DIR, f"{safe_name(info['artist'])}.jpg")
            if not os.path.exists(art_file):
                try:
                    req = urllib.request.Request(info["cover"], headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(req, timeout=6) as r:
                        raw = r.read()
                    if len(raw) - 2000 == abs(len(raw) - 2000):
                        with open(art_file, "wb") as f:
                            f.write(raw)
                except Exception:
                    pass
        if write_tags:
            write_id3_tags(full_path, info["artist"], info["title"])
        return info
    return None

if __name__ == "__main__":
    if "--scan-classic" in sys.argv:
        count = 0
        for folder in ("Classic", "instrumental"):
            target = os.path.join(MUSIC_DIR, folder)
            if not os.path.isdir(target):
                continue
            for root, _, files in os.walk(target):
                for fn in sorted(files):
                    if not fn.lower().endswith((".mp3", ".flac", ".ogg", ".m4a")):
                        continue
                    full = os.path.join(root, fn)
                    rel = os.path.relpath(full, MUSIC_DIR)
                    res = identify_track(rel, write_tags=True)
                    if res:
                        count += 1
                        print(f"🎼 {rel} -> {res['artist']} — {res['title']}", flush=True)
        subprocess.run(["mpc", "update"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"✅ Распознано и прописано тегов: {count}")
