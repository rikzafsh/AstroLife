"""'Langit hari ini' di Beranda: waktu salat sekarang + hitung mundur, dan penanggalan Jawa Kuno gaya prasasti.

Rumus prasasti mengikuti persis-times-js (js/app/tab_tithi.js, fungsi teks()): urutan frasa, tahun Śaka 'atīta' (berlalu),
hari (wāra) berganti saat Matahari terbit, muhūrta = 15 bagian siang atau malam, dan lagna-rāśi = rasi sidereal di ufuk timur.
"""
import math
from datetime import date, datetime, timedelta

from app.persis import core
from app.persis.salat import WaktuSalat
from app.services import astro_core as ac
from app.services import calendar_service as cs
from app.services import ejaan_jyotisa as EJ
from app.services import falak_service as F

WAKTU_WAJIB = ('subuh', 'zuhur', 'asar', 'magrib', 'isya')          # tujuan hitung mundur
NAMA_WAKTU = {'subuh': 'Subuh', 'syuruk': 'Syuruk', 'duha': 'Duha', 'zuhur': 'Zuhur', 'asar': 'Asar', 'magrib': 'Magrib', 'isya': 'Isya'}
_WS = WaktuSalat()


# ── waktu salat ─────────────────────────────────────────────────────
def _epoch_ms(d: date, jam: str, tz: float) -> int:
    """'HH:MM' pada tanggal lokal d (zona tz) -> milidetik epoch UTC."""
    h, m = map(int, jam.split(':'))
    lokal = datetime(d.year, d.month, d.day) + timedelta(hours=h, minutes=m)
    return int((lokal - timedelta(hours=tz) - datetime(1970, 1, 1)).total_seconds() * 1000)


def _titik_waktu(d: date, lok: dict, metode, ihtiyat: int, imsak: int) -> list:
    """[(kunci, epoch_ms)] hari d yang tersedia (lintang ekstrem dapat kehilangan sebagian waktu)."""
    jadwal = F.jadwal_salat(d, lok, metode, ihtiyat, imsak)['waktu']
    return [(w['kunci'], _epoch_ms(d, w['jadwal']['jam'], lok['tz'])) for w in jadwal
            if w['kunci'] in NAMA_WAKTU and w['jadwal']['status'] == 'normal' and w['jadwal']['jam']]


def salat_sekarang(now_ms: int, lok: dict, metode, ihtiyat: int = 2, imsak: int = 10) -> dict:
    """Waktu salat yang sedang berlaku dan salat wajib berikutnya (epoch ms agar peramban dapat menghitung mundur sendiri)."""
    hari = (datetime(1970, 1, 1) + timedelta(milliseconds=now_ms, hours=lok['tz'])).date()
    titik = sum((_titik_waktu(hari + timedelta(days=i), lok, metode, ihtiyat, imsak) for i in (-1, 0, 1)), [])
    titik.sort(key=lambda x: x[1])
    lalu = [t for t in titik if t[1] <= now_ms]
    depan = [t for t in titik if t[1] > now_ms and t[0] in WAKTU_WAJIB]
    kini = next((t for t in reversed(lalu)), None)
    return {
        'sekarang': {'kunci': kini[0], 'nama': NAMA_WAKTU[kini[0]], 'mulai_ms': kini[1]} if kini else None,
        'berikut': {'kunci': depan[0][0], 'nama': NAMA_WAKTU[depan[0][0]], 'ms': depan[0][1]} if depan else None,
        'metode': metode.name,
    }


# ── prasasti ────────────────────────────────────────────────────────
def _ayanamsa(jd: float) -> float:
    """Ayanāṃśa Lahiri rata-rata (rumus panchanga_service.js)."""
    def pr(t): return (5028.796195 * t + 1.1054348 * t * t + 0.00007964 * t ** 3) / 3600
    t = (jd + core.delta_t(jd) / 86400 - 2451545) / 36525
    return 23.245524743 + pr(t) - pr((2435553.5 - 2451545) / 36525)


def _lagna_rasi(jd: float, lat: float, lon: float) -> int:
    """Rasi sidereal (0 = Meša) yang sedang terbit di ufuk timur."""
    dt = core.delta_t(jd)
    th = math.radians(core.Sun().last(jd, dt, lon))
    eps, ph = math.radians(core.true_obliquity(jd, dt)), math.radians(lat)
    asc = ac.norm360(math.degrees(math.atan2(math.cos(th), -(math.sin(th) * math.cos(eps) + math.tan(ph) * math.sin(eps)))))
    return int(ac.norm360(asc - core.nutation_longitude(jd, dt) - _ayanamsa(jd)) // 30)


def _terbit_terbenam(d: date, lok: dict) -> tuple:
    """(JD terbit, JD terbenam) Matahari pada tanggal lokal d; None bila tak terbit/terbenam."""
    sr = _WS.syuruk(d.day, d.month, d.year, lok['lon'], lok['lat'], lok['elev'], lok['tz'])
    ss = _WS.magrib(d.day, d.month, d.year, lok['lon'], lok['lat'], lok['elev'], lok['tz'])
    if not (sr.is_normal and ss.is_normal):
        return None, None
    return core.kmjd(d.day, d.month, d.year, sr.time, lok['tz']), core.kmjd(d.day, d.month, d.year, ss.time, lok['tz'])


def _pawukon(d: date) -> dict:
    """Wuku & wāra (rumus JS: hari ke-0 = Minggu 17-12-2023, siklus 210 hari)."""
    n = (d - date(2023, 12, 17)).days % 210
    return {'wuku': EJ.WUKU[n // 7], 'saptawara': EJ.VARA[n % 7], 'pancawara': EJ.PANCAWARA[(n + 1) % 5], 'sadwara': EJ.SADWARA[n % 6]}


def _muhurta(jd: float, hari: date, lok: dict) -> str | None:
    """Nama muhūrta pada jd: siang = terbit→terbenam, malam = terbenam→terbit berikutnya, masing-masing 15 bagian."""
    sr, ss = _terbit_terbenam(hari, lok)
    sr2 = _terbit_terbenam(hari + timedelta(days=1), lok)[0]
    if None in (sr, ss, sr2):
        return None
    awal, akhir = (sr, ss) if jd < ss else (ss, sr2)
    return EJ.MUHURTA[min(14, int((jd - awal) / (akhir - awal) * 15))]


def _masa(jd: float) -> tuple:
    """(indeks masa 0-11 amanta, adhika?) — adhika bila Matahari tetap di satu rasi antara dua bulan baru berturut-turut."""
    a = ac.prev_new_moon(jd)
    b = ac.prev_new_moon(a + 31)
    def rasi(t): return int(ac.norm360(ac.sun_position(t)['longitude'] - ac.lahiri_ayanamsa(t)) // 30)
    return (rasi(a) + 1) % 12, rasi(a) == rasi(b)


def prasasti(now_ms: int, lok: dict) -> dict:
    """Penanggalan Jawa Kuno saat ini dalam gaya prasasti (semua huruf kecil, ejaan JS)."""
    utc = datetime(1970, 1, 1) + timedelta(milliseconds=now_ms)
    lokal = utc + timedelta(hours=lok['tz'])
    jd = core.kmjd(utc.day, utc.month, utc.year, utc.hour + utc.minute / 60 + utc.second / 3600, 0.0)
    sr_hari, _ = _terbit_terbenam(lokal.date(), lok)
    hari = lokal.date() if sr_hari is None or jd >= sr_hari else lokal.date() - timedelta(days=1)       # wāra berganti saat terbit

    sun, bln = ac.sun_position(jd)['longitude'], ac.moon_longitude(jd)
    ayan = ac.lahiri_ayanamsa(jd)
    elong = ac.norm360(bln - sun)
    t_no = int(elong // 12) + 1
    nak = int(ac.norm360(bln - ayan) // (360 / 27)) + 1
    yoga = int(ac.norm360(sun + bln - 2 * ayan) // (360 / 27)) + 1
    karana = int(elong // 6) + 1
    masa_idx, adhika = _masa(jd)
    saka = lokal.year - (79 if masa_idx >= 9 and lokal.month <= 5 else 78) - 1                 # war̀ṣâtīta = tahun yang telah berlalu
    w = _pawukon(hari)
    muhurta = _muhurta(jd, hari, lok)

    bagian = ['swasti šaka war̀ṣâtīta %d' % saka, ('adhika ' if adhika else '') + EJ.MASA[masa_idx] + ' māsa',
              'tiŧī ' + EJ.TITHI[(t_no - 1) % 15], EJ.paksa(t_no) + ' pakṣa', w['sadwara'], w['pancawara'], w['saptawara'], 'wāra', w['wuku'],
              EJ.NAKSATRA[nak - 1] + ' nakṣatꭉa', EJ.DEWATA[(nak - 1) % 27] + ' déwatā', EJ.MANDALA[(nak - 1) % 27] + ' maṇḍala',
              EJ.YOGA[yoga - 1] + ' yoga', EJ.nama_karana(karana) + ' karaṇa']
    if muhurta:
        bagian.append(muhurta + ' muhūr̀tta')
    bagian += [EJ.RASI[_lagna_rasi(jd, lok['lat'], lok['lon'])] + ' rāšī', 'ïrika diwasani']
    return {'teks': ', '.join(bagian).lower(), 'tahun_saka_atita': saka}
