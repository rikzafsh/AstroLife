"""Pengingat harian proaktif: sekali sehari (pada jam pilihan pengguna, waktu lokal lokasinya) mengirim ringkasan ulang tahun dan
peringatan kematian yang jatuh hari ini, besok, 3 hari lagi, atau 7 hari lagi. Tidak mengirim apa pun bila tidak ada kejadian."""
import logging
from datetime import datetime, timedelta, timezone

from app.persis import salat
from app.services import langit_service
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


def jalankan_pengingat_salat(db, klien, sekarang=None) -> int:
    """Kirim "salat X N menit lagi" sekali per waktu salat wajib bagi pengguna yang menyalakannya. Dipanggil tiap menit."""
    sekarang = sekarang or datetime.now(timezone.utc)
    ms = int(sekarang.timestamp() * 1000)
    terkirim = 0
    for u in profil.pengguna_pengingat_salat(db):
        try:
            lok = profil.lokasi_utama(db, u['id']) or PB.LOK_BAWAAN
            metode = salat.METODE.get(u['metode'], salat.METODE['persatuanIslam'])
            b = langit_service.salat_sekarang(ms, lok, metode, u['ihtiyat'], u['imsak'])['berikut']
            if not b or b['ms'] - ms > u['salat_menit'] * 60000 or not profil.catat_salat(db, u['id'], f"{b['kunci']}:{b['ms']}"):
                continue
            jam = (datetime(1970, 1, 1) + timedelta(milliseconds=b['ms'], hours=lok['tz'])).strftime('%H:%M')
            sisa = max(1, round((b['ms'] - ms) / 60000))
            klien.kirim_pesan(u['telegram_chat_id'], f"⏰ <b>{b['nama']}</b> pukul {jam} ({sisa} menit lagi)\nMatikan: /pengingatsalat mati")
            terkirim += 1
        except GalatTelegram as e:
            log.warning('Pengingat salat gagal untuk %s: %s', u['telegram_chat_id'], e)
            if e.diblokir:
                profil.tandai_tidak_aktif(db, u['telegram_chat_id'])
        except Exception:
            log.exception('Pengingat salat gagal untuk pengguna %s', u['id'])
    return terkirim


def jalankan_pengingat_khusus(db, klien, sekarang=None) -> int:
    """Kirim pengingat satu kali yang sudah jatuh tempo (dari tombol di web atau bot). Yang terlewat > 12 jam dibuang tanpa dikirim."""
    import html
    sekarang = sekarang or datetime.now(timezone.utc)
    terkirim = 0
    for r in profil.pengingat_jatuh_tempo(db, sekarang):
        try:
            waktu = datetime.fromisoformat(r['waktu']).replace(tzinfo=timezone.utc)
            if sekarang - waktu <= profil.TOLERANSI_TERLAMBAT:
                klien.kirim_pesan(r['telegram_chat_id'], f"🔔 <b>{html.escape(r['judul'])}</b>" + (f"\n{html.escape(r['catatan'])}" if r['catatan'] else ''))
                terkirim += 1
            profil.tandai_pengingat(db, r['id'])
        except GalatTelegram as e:
            log.warning('Pengingat gagal untuk %s: %s', r['telegram_chat_id'], e)
            if e.diblokir:
                profil.tandai_tidak_aktif(db, r['telegram_chat_id'])
        except Exception:
            log.exception('Pengingat %s gagal', r['id'])
    return terkirim
