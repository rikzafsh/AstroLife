"""Pencarian waktu jyotisa: masa (bulan lunar), batas tithi, dan kemunculan suatu tithi pada tahun-tahun berikutnya.

Dipakai prasasti Beranda (langit_service) dan ulang tahun kalender Jawa Kuno (peringatan_service). Tithi tidak mengikuti hari sipil,
jadi "tanggal" suatu tithi ditentukan dengan aturan udaya (tithi yang sedang berlaku saat Matahari terbit)."""
import math
from datetime import date, datetime, timedelta

from app.persis import core
from app.persis.salat import WaktuSalat
from app.services import astro_core as ac

_WS = WaktuSalat()
LAJU_ELONGASI = 12.190749           # derajat/hari rata-rata


def rasi_sidereal(jd: float) -> int:
    """Rasi sidereal Matahari (0 = Meṣa)."""
    return int(ac.norm360(ac.sun_position(jd)['longitude'] - ac.lahiri_ayanamsa(jd)) // 30)


def masa_lunar(jd: float) -> tuple:
    """(indeks masa 0-11 amanta, adhika?) — adhika bila Matahari tetap di satu rasi antara dua bulan baru berturut-turut."""
    a = ac.prev_new_moon(jd)
    b = ac.prev_new_moon(a + 31)
    return (rasi_sidereal(a) + 1) % 12, rasi_sidereal(a) == rasi_sidereal(b)


def nomor_tithi(jd: float) -> int:
    """Tithi 1-30 (1-15 śukla, 16-30 kṛṣṇa)."""
    return int(ac.elongation(jd) // 12) + 1


def waktu_elongasi(target: float, jd_perkiraan: float) -> float:
    """JD saat elongasi Bulan-Matahari mencapai `target` derajat (iterasi dengan laju rata-rata; konvergen karena laju asli 11-15 °/hari)."""
    jd = jd_perkiraan
    for _ in range(12):
        selisih = (target - ac.elongation(jd) + 180) % 360 - 180
        jd += selisih / LAJU_ELONGASI
        if abs(selisih) < 1e-6:
            break
    return jd


def batas_tithi(no: int, awal_bulan_baru: float, akhir_bulan_baru: float) -> tuple:
    """(JD mulai, JD selesai) tithi `no` pada lunasi yang diapit dua bulan baru."""
    mulai = awal_bulan_baru if no == 1 else waktu_elongasi((no - 1) * 12.0, awal_bulan_baru + (no - 1) * 0.984)
    selesai = akhir_bulan_baru if no == 30 else waktu_elongasi(no * 12.0, mulai + 0.98)
    return mulai, selesai


def terbit_terbenam(d: date, lok: dict) -> tuple:
    """(JD terbit, JD terbenam) Matahari pada tanggal lokal d; (None, None) bila tak terbit/terbenam (lintang ekstrem)."""
    sr = _WS.syuruk(d.day, d.month, d.year, lok['lon'], lok['lat'], lok['elev'], lok['tz'])
    ss = _WS.magrib(d.day, d.month, d.year, lok['lon'], lok['lat'], lok['elev'], lok['tz'])
    if not (sr.is_normal and ss.is_normal):
        return None, None
    return core.kmjd(d.day, d.month, d.year, sr.time, lok['tz']), core.kmjd(d.day, d.month, d.year, ss.time, lok['tz'])


def jd_ke_lokal(jd: float, tz: float) -> datetime:
    """JD (UT) -> waktu dinding lokal (naive datetime)."""
    x = jd + 0.5 + tz / 24
    cj = math.floor(x)
    y, m, d, _ = ac.from_jdn(cj)
    return datetime(y, m, d) + timedelta(days=x - cj)


def hari_udaya(mulai: float, selesai: float, lok: dict) -> tuple:
    """Hari sipil (tanggal lokal) tempat tithi [mulai, selesai) berlaku saat Matahari terbit.
    Hasil: (tanggal pertama, jumlah hari udaya). Bila tithi 'ksaya' (tak melewati terbit), kembalikan tanggal mulainya dengan jumlah 0."""
    tz = lok['tz']
    tgl_mulai = jd_ke_lokal(mulai, tz).date()
    hari = []
    for k in range(-1, int(selesai - mulai) + 3):
        d = tgl_mulai + timedelta(days=k)
        sr = terbit_terbenam(d, lok)[0]
        if sr is not None and mulai <= sr < selesai:
            hari.append(d)
    return (hari[0], len(hari)) if hari else (tgl_mulai, 0)


def kemunculan_tithi(masa: int, no_tithi: int, jd_dari: float, lok: dict, jumlah: int = 3, maks_lunasi: int = 60) -> list:
    """Kemunculan berikutnya (>= jd_dari) tithi `no_tithi` pada masa `masa` (nija, bukan adhika), paling banyak `jumlah` buah.
    Tiap item: {'mulai', 'selesai' (JD), 'tanggal' (date udaya), 'hari_udaya' (0 = ksaya, 2 = berlaku dua hari)}."""
    hasil = []
    nm = ac.prev_new_moon(jd_dari)
    for _ in range(maks_lunasi):
        nm_berikut = ac.prev_new_moon(nm + 31)
        idx, adhika = (rasi_sidereal(nm) + 1) % 12, rasi_sidereal(nm) == rasi_sidereal(nm_berikut)
        if idx == masa and not adhika:
            mulai, selesai = batas_tithi(no_tithi, nm, nm_berikut)
            if selesai >= jd_dari:
                tgl, n = hari_udaya(mulai, selesai, lok)
                hasil.append({'mulai': mulai, 'selesai': selesai, 'tanggal': tgl, 'hari_udaya': n})
                if len(hasil) >= jumlah:
                    break
        nm = nm_berikut
    return hasil
