<h1 align="center">📻 RadioGit</h1>

<p align="center">
  <img src="https://img.shields.io/badge/version-2.0-blue" alt="Version">

  <a href="https://www.enigma2.net">
    <img src="https://img.shields.io/badge/Enigma2-Plugin-ff6600.svg" alt="Enigma2">
  </a>

  <img src="https://img.shields.io/badge/Python3-only-orange.svg" alt="Python">

  <img src="https://img.shields.io/badge/Skin-HD%20%7C%20FHD%20%7C%20WQHD%20%7C%20UHD-ff6d3d.svg" alt="Hybrid skin">

  <a href="https://www.gnu.org/licenses/gpl-3.0.html">
    <img src="https://img.shields.io/badge/License-GPLv3-blue.svg" alt="License">
  </a>

  <a href="https://github.com/OwnerPlugins/RadioGit/actions/workflows/pylint.yml">
    <img src="https://github.com/OwnerPlugins/RadioGit/actions/workflows/pylint.yml/badge.svg" alt="Python package">
  </a>
</p>

<p align="center">
  <a href="https://github.com/Belfagor2005">
    <img src="https://komarev.com/ghpvc/?username=Belfagor2005&label=Repository%20Views&color=blueviolet" alt="Visitors">
  </a>
</p>

<p align="center">
  <a href="https://ko-fi.com/lululla">
    <img src="https://img.shields.io/badge/_-Donate-red.svg?logo=githubsponsors&labelColor=555555&style=for-the-badge" alt="Ko-fi">
  </a>

  <a href="https://paypal.me/belfagor2005">
    <img src="https://img.shields.io/badge/_-Donate-green.svg?logo=githubsponsors&labelColor=555555&style=for-the-badge" alt="PayPal">
  </a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/playlists-junguler%2Fm3u--radio--music--playlists-blue" alt="Playlist source">
</p>

---

**Enigma2 plugin to browse and play M3U radio playlists stored in a GitHub repository.**

The default source is
[junguler/m3u-radio-music-playlists](https://github.com/junguler/m3u-radio-music-playlists):
thousands of free internet radio stations sorted by genre, country, language
and directory.

<p align="center">
  <img src="docs/screenshots/main_fhd.png" width="720">
</p>

---

## ✨ Features

- Browse the repository **folders and playlists** at any depth, including
  folders with thousands of playlists
- Station **logo** and details in the side panel
- **Play** stations, **CH+ / CH-** for the next / previous station
- **Search** inside any folder or playlist
- **Export** a playlist to a favourites bouquet
- **Hybrid skin**: one layout for HD, FHD, WQHD and UHD
- Non-blocking network: the GUI never freezes while loading
- Info screen with two "buy me a coffee" QR codes (PayPal and Ko-fi)
- **15 languages**: en, it, fr, de, es, pt, ru, zh, ja, ar, tr, ko, pl, uk, fa

---

## 📥 Installation

**Online installer** (from the receiver's telnet / SSH console):

```sh
wget -q --no-check-certificate https://raw.githubusercontent.com/OwnerPlugins/RadioGit/main/installer.sh -O - | /bin/sh
```

**Package:** install `enigma2-plugin-extensions-radiogit_2.0_all.ipk` from the
[Releases](https://github.com/OwnerPlugins/RadioGit/releases) page, then restart Enigma2.

> Requires a **Python 3** image.

---

## 🎮 Usage

The plugin is in **Plugins** and in the **Extensions** menu (*RadioGit*).

| Screen | Key | Action |
|---|---|---|
| List | OK | open folder / playlist, play station |
| List | EXIT | back (or clear the search) |
| List | RED | close the plugin |
| List | YELLOW | export the playlist to a bouquet |
| List | BLUE | search in the current list |
| List | INFO | info screen |
| Player | CH+ / CH- or ▲ / ▼ | next / previous station |
| Player | INFO | stream details |
| Player | STOP / EXIT | back to the list |

Exported bouquets are written as `/etc/enigma2/userbouquet.lululla_<name>.tv`
(`.radio` when the playlist name contains "radio"); exporting the same
playlist again replaces the old bouquet.

---

## 🎨 Hybrid skin

Every screen is designed **once** at 1920×1080 in `skin/templates/*.xml` and
scaled at runtime by `lib/skin_scaler.py` to the real framebuffer width
(HD 1280 · FHD 1920 · WQHD 2560 · UHD 3840). Bitmaps are pre-rendered for each
resolution (`skin/images/*_hd|fhd|wqhd|uhd.png`), so nothing gets upscaled.

<p align="center">
  <img src="docs/screenshots/info_fhd.png" width="560">
</p>

For skinners and developers:

- edit **only** the templates, using FHD coordinates; `@PATH@` and `@RES@` are filled in by the plugin
- regenerate the graphics: `pip install cairocffi && python3 tools/make_skin_assets.py`
- preview every resolution without a receiver: `python3 tools/preview_skin.py`

---

## 🌍 Translations

Translations live in `locale/<lang>/LC_MESSAGES/RadioGit.po`. The
**Update Translations** workflow keeps the 15 languages listed in
`DEFAULT_KEEP_LANGS` (`update_translations.py`); to change the list set the
`KEEP_LANGS` environment variable, e.g. `KEEP_LANGS=en,it,de`.

---

## 🛠️ Troubleshooting

- **"GitHub request limit reached":** GitHub allows 60 folder listings per
  hour from the same IP address without an account. Wait one hour.
- **Nothing loads:** check the internet connection, then look in the Enigma2
  log for lines starting with `[RadioGit]`.
- **A station does not play:** many stations in the playlists are offline;
  try the next one with CH+.
- **Old version still running after a manual copy:** delete `__pycache__` in
  the plugin folder and restart Enigma2.

---

## 📝 Changelog

**2.0**

- Folders are listed with the GitHub git trees API: folders with more than
  1000 playlists are now shown in full (the old contents API stopped at 1000)
- One browser screen for every level, with breadcrumb and counter
- New M3U parser: names with commas, `tvg-logo` / `group-title` attributes
- Station logo and details in the side panel
- Search in folders as well as in playlists
- Bouquet export rewritten: no duplicate lines, works from the folder list too
- Network calls in background threads: no more GUI freezes
- New hybrid skin (HD / FHD / WQHD / UHD) and new graphics
- Info screen with two "buy me a coffee" QR codes (PayPal and Ko-fi)
- 15 languages
- Fixed: crash on network errors or empty folders, crash on the GitHub rate
  limit, WQHD boxes getting the HD skin

---

## ☕ Support

Do you like RadioGit? Buy me a coffee:
[PayPal](https://paypal.me/belfagor2005) · [Ko-fi](https://ko-fi.com/lululla)
(the QR codes are also on the plugin's Info screen).

---

## ⚖️ Legal Disclaimer

This plugin stores no audio files and no playlists. It reads public M3U
playlists from GitHub and plays links that point to publicly available radio
streams. We have **no control** over the destination of those links.

---

## 👨‍💻 Author

Created by **Lululla** — playlists by **junguler**.
