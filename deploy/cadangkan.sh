#!/bin/sh
# Cadangan basis data asisten (SQLite) yang aman walau bot sedang berjalan. Jalankan dari cron, mis. tiap hari 02:00:
#   0 2 * * * /opt/astrolife/deploy/cadangkan.sh
set -e
BERKAS="${ASISTEN_DB:-/opt/astrolife/data/asisten.sqlite}"
TUJUAN="${CADANGAN_DIR:-/opt/astrolife/cadangan}"
mkdir -p "$TUJUAN"
sqlite3 "$BERKAS" ".backup '$TUJUAN/asisten-$(date +%F).sqlite'"
find "$TUJUAN" -name 'asisten-*.sqlite' -mtime +14 -delete
