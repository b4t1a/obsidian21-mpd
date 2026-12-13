#!/usr/bin/env bash
set -e
mkdir -p ~/.local/bin ~/.local/share/shazam-venv
cp -f mpd_desklet.py mpd_artist_art.py mpd_shazam.py obsidian_artist_picker.py ussm_mpd_list.py ~/.local/bin/
chmod +x ~/.local/bin/{mpd_desklet.py,mpd_artist_art.py,mpd_shazam.py,obsidian_artist_picker.py,ussm_mpd_list.py}

echo "Установка shazamio в ~/.local/share/shazam-venv..."
python3 -m venv ~/.local/share/shazam-venv
~/.local/share/shazam-venv/bin/pip install -q --upgrade pip shazamio
echo "✅ Установка завершена! Запускайте: mpd_desklet.py & и mpd_artist_art.py &"
