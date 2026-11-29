"""Pengingat harian proaktif: sekali sehari (pada jam pilihan pengguna, waktu lokal lokasinya) mengirim ringkasan ulang tahun dan
peringatan kematian yang jatuh hari ini, besok, 3 hari lagi, atau 7 hari lagi. Tidak mengirim apa pun bila tidak ada kejadian."""
import logging
from datetime import datetime, timedelta, timezone

from asisten import peringatan_bot as PB, profil
from asisten.telegram import GalatTelegram

log = logging.getLogger('asisten')
TITIK_INGAT = (0, 1, 3, 7)


def _lokal(sekarang: datetime, tz: float) -> datetime:
    return (sekarang.astimezone(timezone.utc) + timedelta(hours=tz)).replace(tzinfo=None)


def jalankan_pengingat(db, klien, sekarang=None) -> int:
    """Proses semua pengguna yang berhak; kembalikan jumlah pesan terkirim. Galat satu pengguna tidak memengaruhi yang lain."""
    sekarang = sekarang or datetime.now(timezone.utc)
    terkirim = 0
    for u in profil.pengguna_pengingat(db):
        try:
            lok = profil.lokasi_utama(db, u['id']) or PB.LOK_BAWAAN
            lokal = _lokal(sekarang, lok['tz'])
            tanggal = lokal.date().isoformat()
            if lokal.strftime('%H:%M') < u['jam_pengingat'] or profil.sudah_diingatkan(db, u['id'], tanggal):
                continue
            ada = [k for k in PB.kejadian(profil.daftar_orang(db, u['id']), lokal.date(), lok, u['kriteria'], batas_hari=max(TITIK_INGAT)) if k['n'] in TITIK_INGAT]
            if ada:
                klien.kirim_pesan(u['telegram_chat_id'], PB.teks_kejadian(ada, '🔔 Pengingat', maks=15) + '\n\nMatikan: /pengingat mati')
                terkirim += 1
            profil.catat_pengingat(db, u['id'], tanggal)
        except GalatTelegram as e:
            log.warning('Pengingat gagal untuk %s: %s', u['telegram_chat_id'], e)
            if e.diblokir:
                profil.tandai_tidak_aktif(db, u['telegram_chat_id'])
        except Exception:
            log.exception('Pengingat gagal untuk pengguna %s', u['id'])
    return terkirim
