"""Peringatan pribadi: ulang tahun dalam berbagai kalender, dan hari-hari peringatan kematian (tradisi Jawa).

Ulang tahun
  * Masehi, Hijriah (kriteria pilihan), Jawa Mataraman (tanggal), weton (35 hari), wuku (210 hari), dan Jawa Kuno (tithi).
  * Hari Hijriah/Jawa dimulai saat magrib: lahir setelah magrib berarti "hari" kelahirannya adalah hari sipil berikutnya
    (tanggal, hari, pasaran, weton, dan wuku mengikuti hari itu). Tanggal yang ditampilkan adalah tanggal sipil siang hari tsb;
    bila lahir setelah magrib, field `malam` menyebut tanggal sipil malam sebelumnya saat hari itu sebenarnya dimulai.
  * Jawa Kuno: tithi dihitung pada saat lahir; "ulang tahun" = hari (menurut Matahari terbit, aturan udaya) ketika tithi yang
    sama berlaku pada masa (bulan lunar) yang sama di tahun-tahun berikutnya.

Kematian
  * Hari ke-1 = hari wafat, hari ke-n = wafat + (n-1) hari (hitungan inklusif); mendak = tanggal Jawa yang sama pada tahun-tahun berikutnya.
"""
from datetime import date, datetime, timedelta

from app.persis import core, hisab
from app.persis import kalender as pk
from app.services import astro_core as ac
from app.services import calendar_service as cs
from app.services import ejaan_jyotisa as EJ
from app.services import jyotisa_cari as JC
from app.services import langit_service
from app.services.falak_service import InputError
from app.services.waktu import utc_sekarang

TAHUN_MIN, TAHUN_MAKS = 1700, 2100          # jangkauan hisab yang sudah diuji
KRITERIA = ('aritmetis', *hisab.KRITERIA)
SEMUA_KALENDER = ('masehi', 'hijriah', 'jawa', 'weton', 'wuku', 'jawakuno')
JUMLAH_WETON, JUMLAH_WUKU = 8, 6


# ── pembantu tanggal ────────────────────────────────────────────────
def _cjdn(d: date) -> int:
    return ac.to_jdn(d.year, d.month, d.day)


def _tgl(cj: int) -> date:
    y, m, d, _ = ac.from_jdn(cj)
    return date(y, m, d)


def _hari_pasaran(cj: int) -> tuple:
    return cs.HARI[ac.weekday_index(cj)], cs.PASARAN[cs.pasaran_index(cj)]


def _masehi(cj: int) -> str:
    d = _tgl(cj)
    return f'{d.day} {cs.BULAN_MASEHI[d.month - 1]} {d.year}'


def _periksa_tahun(d: date, nama: str) -> None:
    if not TAHUN_MIN <= d.year <= TAHUN_MAKS:
        raise InputError(f'{nama} harus berada pada tahun {TAHUN_MIN}-{TAHUN_MAKS} (jangkauan hisab).')


def _jam_desimal(jam: str) -> float:
    try:
        h, m = (int(x) for x in jam.split(':')[:2])
        assert 0 <= h < 24 and 0 <= m < 60
    except (ValueError, AssertionError):
        raise InputError('Jam harus berformat HH:MM (00:00-23:59).') from None
    return h + m / 60


def _fmt_jam(jam_lokal: float) -> str:
    m = int(jam_lokal * 60 + 0.5)
    return f'{m // 60 % 24:02d}:{m % 60:02d}'


def _fmt_waktu(jd: float, tz: float) -> str:
    t = JC.jd_ke_lokal(jd, tz)
    return t.strftime('%d/%m %H:%M')


# ── Hijriah ─────────────────────────────────────────────────────────
def _hijri(cj: int, kriteria: str) -> dict:
    if kriteria == 'aritmetis':
        h = pk.cjdn_ke_hijri(cj)
    else:
        h = hisab.hijri_kriteria(cj, kriteria)
        if h is None:
            raise InputError('Tanggal di luar cakupan hisab Hijriah untuk kriteria itu.')
    return {'tgl': h['tgl'], 'bln': h['bln'], 'thn': h['thn'], 'nama_bulan': h['nama_bulan']}


def _hijri_ke_cjdn(tgl: int, bln: int, thn: int, kriteria: str) -> tuple:
    """(CJDN, dijepit?) — bila bulan itu hanya 29 hari, tanggal 30 dijepit ke hari terakhir."""
    if kriteria == 'aritmetis':
        cj = pk.hijri_ke_cjdn(tgl, bln, thn)
        if pk.cjdn_ke_hijri(cj)['tgl'] == tgl:
            return cj, False
        return pk.hijri_ke_cjdn(29, bln, thn), True
    f = hisab.KRITERIA[kriteria]
    awal = f(bln, thn)
    panjang = (f(bln + 1, thn) if bln < 12 else f(1, thn + 1)) - awal
    return (awal + panjang - 1, True) if tgl > panjang else (awal + tgl - 1, False)


# ── Jawa ────────────────────────────────────────────────────────────
def _jawa(cj: int) -> dict:
    j = pk.jd_ke_jawa(cj - 0.5)
    return {'tgl': j['tanggal'], 'bln': j['bulan'], 'thn': j['tahun']}


def _jawa_ke_cjdn(tgl: int, bln: int, thn: int) -> tuple:
    """(CJDN, dijepit?) — bila bulan itu hanya 29 hari, tanggal 30 dijepit ke hari terakhir."""
    cj = pk.jawa_ke_cjdn(tgl, bln, thn)
    return (cj, False) if cj is not None else (pk.jawa_ke_cjdn(tgl - 1, bln, thn), True)


def _teks_jawa(j: dict) -> str:
    return f"{j['tgl']} {cs.BULAN_JAWA[j['bln'] - 1]} {j['thn']} AJ"


# ── Jawa Kuno ───────────────────────────────────────────────────────
def _tahun_saka(masa_idx: int, d: date) -> int:
    """Tahun Śaka berjalan (aturan sakaYear panchanga_service.js: masa Puṣā-Phālguna pada Jan-Mei masih tahun sebelumnya)."""
    return d.year - (79 if masa_idx >= 9 and d.month <= 5 else 78)


def _ringkas_saka(tithi: int, masa_idx: int, saka: int) -> str:
    n, pendek = (tithi, 'š') if tithi <= 15 else (tithi - 15, 'k')
    return f'{n}{pendek} {EJ.MASA[masa_idx]} {saka} AS'


# ── data kelahiran ──────────────────────────────────────────────────
def data_lahir(d: date, jam: str | None, lok: dict, kriteria: str) -> dict:
    """Keadaan saat lahir: batas hari (magrib), tanggal di tiap kalender, weton/wuku, dan unsur Jawa Kuno saat itu juga."""
    _periksa_tahun(d, 'Tanggal lahir')
    if kriteria not in KRITERIA:
        raise InputError('Kriteria Hijriah tidak dikenal.')
    jam_diisi = bool(jam)
    jam_des = _jam_desimal(jam) if jam_diisi else 12.0
    jd = core.kmjd(d.day, d.month, d.year, jam_des, lok['tz'])
    sr, ss = JC.terbit_terbenam(d, lok)
    setelah = ss is not None and jd >= ss
    cj_sipil = _cjdn(d)
    cj = cj_sipil + (1 if setelah else 0)                        # hari Hijriah/Jawa dimulai magrib

    h = _hijri(cj, kriteria)
    jw = cs.javanese_info(cj)
    tn, (masa, adhika) = JC.nomor_tithi(jd), JC.masa_lunar(jd)
    saka = _tahun_saka(masa, d)
    utc = datetime(d.year, d.month, d.day) + timedelta(hours=jam_des - lok['tz'])
    prasasti = langit_service.prasasti(int((utc - datetime(1970, 1, 1)).total_seconds() * 1000), lok)['teks']
    hari, pas = _hari_pasaran(cj_sipil)
    return {
        'masehi': {'teks': _masehi(cj_sipil), 'hari': hari, 'pasaran': pas, 'jam': jam if jam_diisi else None, 'jam_diasumsikan': not jam_diisi},
        'magrib': _fmt_jam((ss - core.kmjd(d.day, d.month, d.year, 0.0, lok['tz'])) * 24) if ss is not None else None,
        'setelah_magrib': setelah,
        'hijriah': {'teks': f"{h['tgl']} {h['nama_bulan']} {h['thn']} H", 'kriteria': kriteria},
        'jawa': {'teks': _teks_jawa(_jawa(cj)), 'weton': jw['weton'], 'neptu': jw['neptu'], 'neptu_rincian': jw['neptu_rincian'],
                 'wuku': jw['wuku'], 'tahun_windu': jw['tahun_windu']},
        'jawa_kuno': {'ringkas': _ringkas_saka(tn, masa, saka), 'tithi': EJ.TITHI[(tn - 1) % 15], 'paksa': EJ.paksa(tn), 'masa': EJ.MASA[masa],
                      'adhika': adhika, 'prasasti': prasasti},
        '_dalam': {'cj_sipil': cj_sipil, 'cj': cj, 'jd': jd, 'hijri': h, 'jawa': _jawa(cj), 'tithi': tn, 'masa': masa, 'saka': saka, 'setelah': setelah},
    }


# ── ulang tahun ─────────────────────────────────────────────────────
def _butir(ke: int, cj: int, kalender: str = '', catatan: str = '', malam: bool = False, **tambahan) -> dict:
    hari, pas = _hari_pasaran(cj)
    return {'ke': ke, 'iso': _tgl(cj).isoformat(), 'hari': hari, 'pasaran': pas, 'tanggal': _masehi(cj), 'kalender': kalender,
            'catatan': catatan, 'malam': f'{cs.HARI[ac.weekday_index(cj - 1)]}, {_masehi(cj - 1)}' if malam else '', **tambahan}


def _grup(kunci: str, judul: str, keterangan: str, daftar: list) -> dict:
    return {'kalender': kunci, 'judul': judul, 'keterangan': keterangan, 'daftar': daftar}


def ulang_tahun(d: date, jam: str | None, lok: dict, kriteria: str = 'aritmetis', dari: date | None = None,
                jumlah_tahun: int = 3, kalender=SEMUA_KALENDER) -> dict:
    """Ulang tahun mendatang (>= `dari`, bawaan hari ini menurut zona lokasi) pada kalender yang diminta."""
    if not 1 <= jumlah_tahun <= 10:
        raise InputError('Jumlah tahun harus 1-10.')
    kalender = [k for k in SEMUA_KALENDER if k in kalender]
    if not kalender:
        raise InputError('Pilih setidaknya satu kalender.')
    lahir = data_lahir(d, jam, lok, kriteria)
    L = lahir.pop('_dalam')
    dari = dari or (utc_sekarang() + timedelta(hours=lok['tz'])).date()
    cj_dari, malam = _cjdn(dari), L["setelah"]
    grup = []

    if 'masehi' in kalender:
        daftar, y = [], max(d.year + 1, dari.year)
        while len(daftar) < jumlah_tahun and y <= TAHUN_MAKS + 10:
            tgl, catatan = d.day, ''
            if (d.month, d.day) == (2, 29) and not (y % 4 == 0 and (y % 100 or y % 400 == 0)):
                tgl, catatan = 28, 'Bukan tahun kabisat: dirayakan 28 Februari.'
            cj = ac.to_jdn(y, d.month, tgl)
            if cj >= cj_dari:
                daftar.append(_butir(y - d.year, cj, catatan=catatan))
            y += 1
        grup.append(_grup('masehi', 'Masehi', 'Tanggal dan bulan Masehi yang sama setiap tahun.', daftar))

    if 'hijriah' in kalender:
        h, daftar, hy = L['hijri'], [], max(L['hijri']['thn'] + 1, _hijri(cj_dari, kriteria)['thn'])
        while len(daftar) < jumlah_tahun and hy < L['hijri']['thn'] + 400:
            cj, dijepit = _hijri_ke_cjdn(h['tgl'], h['bln'], hy, kriteria)
            if cj >= cj_dari:
                daftar.append(_butir(hy - h['thn'], cj, f"{h['tgl'] - 1 if dijepit else h['tgl']} {h['nama_bulan']} {hy} H", 'Bulan itu hanya 29 hari: dijepit ke hari terakhir.' if dijepit else '', malam))
            hy += 1
        grup.append(_grup('hijriah', f"Hijriah ({'aritmetis/urfi' if kriteria == 'aritmetis' else _nama_kriteria(kriteria)})",
                          'Tanggal dan bulan Hijriah yang sama; hari dimulai saat magrib.', daftar))

    if 'jawa' in kalender:
        j, daftar, jy = L['jawa'], [], max(L['jawa']['thn'] + 1, _jawa(cj_dari)['thn'])
        while len(daftar) < jumlah_tahun and jy < L['jawa']['thn'] + 400:
            cj, dijepit = _jawa_ke_cjdn(j['tgl'], j['bln'], jy)
            if cj >= cj_dari:
                daftar.append(_butir(jy - j['thn'], cj, _teks_jawa({'tgl': j['tgl'] - 1 if dijepit else j['tgl'], 'bln': j['bln'], 'thn': jy}), 'Bulan itu hanya 29 hari: dijepit ke hari terakhir.' if dijepit else '', malam))
            jy += 1
        grup.append(_grup('jawa', 'Jawa Mataraman', 'Tanggal dan bulan Jawa (Sultan Agungan) yang sama; hari dimulai saat magrib.', daftar))

    for kunci, siklus, jumlah, judul, ket in (('weton', 35, JUMLAH_WETON, 'Weton (35 hari)', 'Hari dan pasaran yang sama, setiap 35 hari (selapan).'),
                                              ('wuku', 210, JUMLAH_WUKU, 'Wuku (210 hari)', 'Hari, pasaran, dan wuku yang sama, setiap 210 hari (satu putaran pawukon).')):
        if kunci not in kalender:
            continue
        k = max(1, -(-(cj_dari - L['cj']) // siklus))
        daftar = []
        for n in range(k, k + jumlah):
            cj = L['cj'] + n * siklus
            info = cs.javanese_info(cj)
            daftar.append(_butir(n, cj, f"Wuku {info['wuku']}" if kunci == 'weton' else _teks_jawa(_jawa(cj)), malam=malam))
        grup.append(_grup(kunci, judul, ket + ' Hari dimulai saat magrib.', daftar))

    if 'jawakuno' in kalender:
        jd_dari = max(core.kmjd(dari.day, dari.month, dari.year, 0.0, lok['tz']), L['jd'] + 30)
        daftar = []
        for m in JC.kemunculan_tithi(L['masa'], L['tithi'], jd_dari, lok, jumlah_tahun + 2):
            tgl = m['tanggal']
            saka = _tahun_saka(L['masa'], tgl)
            if saka <= L['saka']:
                continue
            catatan = {0: 'Tithi ini ksaya (berakhir sebelum Matahari terbit): tanggal menunjukkan hari tithi dimulai.',
                       2: 'Tithi berlaku saat terbit pada dua hari berturut-turut: tanggal pertama ditampilkan.'}.get(m['hari_udaya'], '')
            daftar.append(_butir(saka - L['saka'], _cjdn(tgl), _ringkas_saka(L['tithi'], L['masa'], saka), catatan,
                                 berlaku=f"{_fmt_waktu(m['mulai'], lok['tz'])} - {_fmt_waktu(m['selesai'], lok['tz'])}"))
        grup.append(_grup('jawakuno', 'Jawa Kuno (Śaka)', 'Tithi dan masa yang sama; tanggal = hari tithi itu berlaku saat Matahari terbit.', daftar[:jumlah_tahun]))
    return {'lahir': lahir, 'grup': grup, 'dari': dari.isoformat()}


def _nama_kriteria(kunci: str) -> str:
    return hisab.NAMA_KRITERIA[list(hisab.KRITERIA).index(kunci)]


# ── kematian ────────────────────────────────────────────────────────
JUDUL_KEMATIAN, PENANDA, PEMISAH = '🗓 Peringatan Kematian', '🥀', '-'
HARI_PERINGATAN = (('Wafat', 1), ('3 hari', 3), ('7 hari', 7), ('40 hari', 40), ('100 hari', 100))
MENDAK = (('Mendak Pisan', 1), ('Mendak Pindo', 2))
SEWU = ('1000 hari', 1000)


def kematian(d: date) -> dict:
    """Hari-hari peringatan kematian untuk tanggal wafat (Gregorian) `d`, beserta teks siap salin."""
    _periksa_tahun(d, 'Tanggal wafat')
    cj0, butir = _cjdn(d), []

    def tambah(label: str, cj: int, catatan: str = '') -> None:
        hari, pas = _hari_pasaran(cj)
        j = _jawa(cj)
        butir.append({'label': label, 'iso': _tgl(cj).isoformat(), 'weton': f'{hari} {pas}', 'hari': hari, 'pasaran': pas,
                      'masehi': _masehi(cj), 'jawa': f"{j['tgl']} {cs.BULAN_JAWA[j['bln'] - 1]} {j['thn']}", 'catatan': catatan})

    for label, n in HARI_PERINGATAN:
        tambah(label, cj0 + n - 1)
    asal = _jawa(cj0)
    for label, n in MENDAK:
        cj, dijepit = _jawa_ke_cjdn(asal['tgl'], asal['bln'], asal['thn'] + n)
        tambah(label, cj, 'Bulan itu hanya 29 hari: dijepit ke hari terakhir.' if dijepit else '')
    tambah(*SEWU[:1], cj0 + SEWU[1] - 1)
    return {'judul': JUDUL_KEMATIAN, 'butir': butir, 'teks': teks_kematian(butir)}


def teks_kematian(butir: list) -> str:
    """Teks siap salin (gaya WhatsApp/Telegram: tanggal dalam `monospasi`)."""
    blok = []
    for i, b in enumerate(butir):
        awal = f'{PENANDA} ' if i == 0 else ''
        blok.append(f"{awal}{b['label']} {PEMISAH} {b['weton']}\n`Masehi : {b['masehi']}`\n`Jawa : {b['jawa']}`")
    return JUDUL_KEMATIAN + '\n\n' + '\n\n'.join(blok)
