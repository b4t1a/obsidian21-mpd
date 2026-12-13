# ◈ Obsidian21 MPD Suite (`obsidian21-mpd`)

Лёгкий настольный комплекс для **MPD (Music Player Daemon)** в карбоновом стиле **Obsidian21** для Openbox / X11 на Linux:

- **`mpd_desklet.py`** — полупрозрачный карбоновый GTK3-десклет на рабочий стол с управлением воспроизведением, прогресс-баром, выбором плейлистов/папок и заменой фото кликом по обложке.
- **`mpd_artist_art.py`** — фоновый демон, который следит за сменой треков, извлекает встроенные обложки (`ffmpeg`), автоматически находит и кэширует портреты исполнителей (**iTunes + RU/EN Wikipedia + Deezer**) и отправляет уведомления `notify-send`.
- **`mpd_shazam.py`** — распознаватель безымянных треков по звуку (`shazamio`, **без API-ключей и регистрации**) с автоматической записью найденных `Artist` и `Title` в ID3-теги MP3-файлов (`ffmpeg -codec copy`) и скачиванием обложек.
- **`obsidian_artist_picker.py`** — окно ручного поиска и выбора фото исполнителя.
- **`ussm_mpd_list.py`** — быстрый визуальный конструктор плейлистов MPD с живым поиском.

## Быстрая установка
```bash
git clone https://github.com
cd obsidian21-mpd
./install.sh
```

## Полезные команды
- Фоновое наполнение кэша портретов для всей медиатеки:
  ```bash
  python3 ~/.local/bin/mpd_artist_art.py --scan-all
  ```
- Распознавание безымянных файлов (`Track01.mp3` и т.п.) в папках `Classic` / `instrumental` с записью ID3-тегов:
  ```bash
  python3 ~/.local/bin/mpd_shazam.py --scan-classic
  ```
