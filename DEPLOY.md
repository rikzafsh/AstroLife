# Deploy AstroLife (web + bot Telegram)

Dua proses berjalan terus di satu server Linux: **web** (gunicorn di belakang Caddy untuk HTTPS) dan **bot** (long polling, tanpa port masuk).
Keduanya memakai folder proyek dan berkas SQLite yang sama.

## 1. Server
VPS kecil cukup (1 vCPU, 1 GB RAM; Ubuntu 22.04/24.04). Siapkan domain yang A/AAAA-nya mengarah ke server.
```bash
sudo apt update && sudo apt install -y python3-venv sqlite3 git caddy
sudo useradd -r -m -d /opt/astrolife astrolife
```

## 2. Kode
```bash
sudo -u astrolife git clone <URL-repo-anda> /opt/astrolife      # atau unggah zip kode lalu unzip
cd /opt/astrolife
sudo -u astrolife python3 -m venv venv
sudo -u astrolife venv/bin/pip install -r requirements.txt
```
Folder `data/` (katalog event) tidak ikut di zip/git. Setelah web hidup, buka **Katalog Event** lalu tekan **Buat katalog** (atau salin `data/catalog/` dari komputer Anda).

## 3. Konfigurasi (`/opt/astrolife/.env`, hak akses 600)
```
ASTROLIFE_PRODUCTION=1
TRUST_PROXY=1
SECRET_KEY=<hasil: python3 -c "import secrets; print(secrets.token_hex(32))">
TELEGRAM_BOT_TOKEN=<dari @BotFather>
TELEGRAM_BOT_USERNAME=NamaBotAnda_bot
ASTROLIFE_URL=https://astrolife.contoh.id
ASISTEN_DB=/opt/astrolife/data/asisten.sqlite
```
`ASTROLIFE_PRODUCTION=1` membuat aplikasi menolak start bila `SECRET_KEY` masih bawaan. `TRUST_PROXY=1` hanya boleh dinyalakan di belakang Caddy/Nginx
(supaya IP klien, https, dan cookie sesi benar; tanpa ini, pembatas percobaan kode tautan menganggap semua orang satu IP).
Jangan jalankan `run.py` langsung di produksi (mode debug).

## 4. Layanan
```bash
sudo cp deploy/astrolife-web.service deploy/astrolife-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now astrolife-web astrolife-bot
sudo cp deploy/Caddyfile /etc/caddy/Caddyfile          # ganti domainnya
sudo systemctl reload caddy
```
Pakai satu proses bot saja (dua proses dengan token yang sama akan berebut pesan).

## 5. Pemeriksaan
```bash
systemctl status astrolife-web astrolife-bot
journalctl -u astrolife-bot -f          # log bot
curl -I https://astrolife.contoh.id/
```
Lalu di Telegram: `/start`, `/tautkan`, masukkan kode di `https://domain/asisten/`.

## 6. Cadangan dan pembaruan
- Cadangan harian SQLite: `chmod +x deploy/cadangkan.sh` lalu cron `0 2 * * * /opt/astrolife/deploy/cadangkan.sh` (perlu `sqlite3`).
- Pembaruan: `git pull && venv/bin/pip install -r requirements.txt && sudo systemctl restart astrolife-web astrolife-bot`.
  Migrasi basis data berjalan otomatis saat bot/web dibuka.
- Windows (pengembangan): `python run.py` dan `python -m asisten.bot_telegram` di dua terminal, seperti sekarang.

## Catatan
- Server perlu akses keluar ke `api.telegram.org` (bot), `api.open-meteo.com` (cuaca), dan situs pustaka CDN yang dipakai halaman (Tailwind, Lucide).
- Alternatif tanpa server sendiri: PaaS (Railway, Render, Fly.io) dengan dua proses (web dan worker bot) dan **volume persisten** untuk `ASISTEN_DB`;
  tanpa volume, akun dan pengingat hilang setiap deploy.
