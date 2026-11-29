"""Proses bot Telegram (long polling). Jalankan:  python -m asisten.bot_telegram

Butuh TELEGRAM_BOT_TOKEN di .env (dari @BotFather). ASTROLIFE_URL (mis. http://127.0.0.1:5000) dipakai untuk tautan pada pesan."""
import logging
import os
import time

from config import Config  # noqa: F401  (memuat .env)

from asisten import db as basisdata, profil
from asisten.pengingat import jalankan_pengingat, jalankan_pengingat_khusus, jalankan_pengingat_salat
from asisten.perintah import PERINTAH, Asisten
from asisten.telegram import GalatTelegram, KlienTelegram

log = logging.getLogger('asisten')


def proses_satu_putaran(db, klien, asisten, tunggu: int = 30) -> int:
    """Ambil dan tangani satu gelombang pembaruan; kembalikan jumlahnya. Offset disimpan agar tidak ada pesan terproses dua kali."""
    offset = int(profil.meta(db, 'telegram_offset', 0) or 0) or None
    pembaruan = klien.ambil_pembaruan(offset, tunggu)
    for p in pembaruan:
        try:
            asisten.tangani(p)
        except Exception:                                   # satu pesan bermasalah tidak boleh menghentikan bot atau diulang tanpa akhir
            log.exception('Gagal menangani pembaruan %s', p.get('update_id'))
        profil.atur_meta(db, 'telegram_offset', p['update_id'] + 1)
    return len(pembaruan)


def jalankan() -> None:
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    token = os.getenv('TELEGRAM_BOT_TOKEN', '')
    if not token:
        raise SystemExit('TELEGRAM_BOT_TOKEN belum diisi. Buat bot lewat @BotFather lalu tulis tokennya di berkas .env.')
    db, klien = basisdata.buka(), KlienTelegram(token)
    asisten = Asisten(db, klien, os.getenv('ASTROLIFE_URL') or None)
    try:
        klien.atur_perintah(PERINTAH)
    except GalatTelegram as e:
        log.warning('Menu perintah tidak terpasang: %s', e)
    log.info('Bot berjalan (Ctrl+C untuk berhenti). Basis data: %s', basisdata.lokasi_berkas())
    jeda, terakhir_ingat = 1, 0.0
    while True:
        try:
            proses_satu_putaran(db, klien, asisten)
            jeda = 1
            if time.monotonic() - terakhir_ingat >= 60:           # pengingat diperiksa tiap menit
                terakhir_ingat = time.monotonic()
                jalankan_pengingat(db, klien)
                jalankan_pengingat_salat(db, klien)
                jalankan_pengingat_khusus(db, klien)
        except GalatTelegram as e:                          # jaringan putus / pembatasan: tunggu lalu coba lagi, jeda makin panjang
            log.warning('%s; mencoba lagi dalam %d detik', e, jeda)
            time.sleep(jeda)
            jeda = min(jeda * 2, 60)
        except KeyboardInterrupt:
            log.info('Dihentikan.')
            return


if __name__ == '__main__':
    jalankan()
