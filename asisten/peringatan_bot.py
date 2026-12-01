"""Peringatan untuk bot: baca tanggal dari teks, kumpulkan kejadian mendatang (ulang tahun semua kalender, hari peringatan kematian),
dan susun teks Telegram. Murni (tanpa jaringan/basis data) agar mudah diuji."""
import html
import re
from datetime import date

from app.services import calendar_service as cs
from app.services import peringatan_service as PS
from app.services.falak_service import InputError

LOK_BAWAAN = {'lat': -7.7956, 'lon': 110.3695, 'elev': 0.0, 'tz': 7.0}
NAMA_KAL = {'masehi': 'Masehi', 'hijriah': 'Hijriah', 'jawa': 'Jawa', 'weton': 'Weton', 'wuku': 'Wuku', 'jawakuno': 'Jawa Kuno'}
_BULAN = {n.lower(): i + 1 for i, n in enumerate(cs.BULAN_MASEHI)} | {'agu': 8, 'agt': 8, 'ags': 8, 'sep': 9, 'okt': 10, 'des': 12, 'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'jun': 6, 'jul': 7, 'nov': 11, 'mei': 5}
_POLA_TGL = [
    (re.compile(r'(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)'), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
    (re.compile(r'(?<![\d.:])(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})(?!\d)'), lambda m: (int(m[3]), int(m[2]), int(m[1]))),
    (re.compile(r'(?<!\d)(\d{1,2})\s+([A-Za-z]{3,10})\s+(\d{4})(?!\d)'), lambda m: (int(m[3]), _BULAN.get(m[2].lower(), 0), int(m[1]))),
]
_KOORDINAT = re.compile(r'\d{1,3}[.,]\d{2,}\s*[,;/]?\s*-?\d{1,3}[.,]\d{2,}')
_JAM = re.compile(r'(?<![\d/.\-])([01]?\d|2[0-3])[:.]([0-5]\d)(?![\d/.\-])')


def baca_entri(arg: str, dengan_jam: bool) -> tuple:
    """'Ibu Sari 5 Februari 1999 18:30' -> ('Ibu Sari', date, '18:30'|None). InputError bila nama/tanggal tak terbaca."""
    sisa, tgl = arg, None
    for pola, ambil in _POLA_TGL:
        m = pola.search(sisa)
        if m:
            y, mo, d = ambil(m)
            try:
                tgl = date(y, mo, d)
            except ValueError:
                raise InputError('Tanggal itu tidak valid.') from None
            sisa = sisa[:m.start()] + ' ' + sisa[m.end():]
            break
    if tgl is None:
        raise InputError('Tanggal tidak terbaca. Tulis mis. 5 Februari 1999, 5-2-1999, atau 1999-02-05.')
    jam = None
    if dengan_jam:
        m = _JAM.search(sisa)
        if m:
            jam, sisa = f'{int(m[1]):02d}:{m[2]}', sisa[:m.start()] + ' ' + sisa[m.end():]
    nama = ' '.join(sisa.split())
    if not nama:
        raise InputError('Nama belum ditulis.')
    return nama, tgl, jam


def _lagi(n: int) -> str:
    return 'hari ini' if n == 0 else 'besok' if n == 1 else f'{n} hari lagi'


def kejadian(orang: list, hari_ini: date, lok: dict, kriteria: str = 'aritmetis', batas_hari: int = 400) -> list:
    """Kejadian mendatang (0..batas_hari hari) dari semua entri, urut terdekat: [{'iso','n','nama','jenis','ket'}]."""
    hasil = []
    for o in orang:
        d = date.fromisoformat(o['tgl'])
        try:
            if o['jenis'] == 'lahir':
                r = PS.ulang_tahun(d, o['jam'], lok, kriteria, dari=hari_ini, jumlah_tahun=2)
                for g in r['grup']:
                    for b in g['daftar']:
                        hasil.append({'iso': b['iso'], 'nama': o['nama'], 'jenis': 'lahir', 'ket': (f"ulang {NAMA_KAL[g['kalender']].lower()} ke-{b['ke']}" if g['kalender'] in ('weton', 'wuku')
                                                                                          else f"ulang tahun ke-{b['ke']} ({NAMA_KAL[g['kalender']]})")})
            else:
                for b in PS.kematian(d)['butir']:
                    hasil.append({'iso': b['iso'], 'nama': o['nama'], 'jenis': 'wafat', 'ket': f"peringatan {b['label'].lower()} ({b['weton']})"})
        except InputError:
            continue                                                  # tanggal di luar jangkauan hisab: lewati entri itu
    for h in hasil:
        h['n'] = (date.fromisoformat(h['iso']) - hari_ini).days
    return sorted((h for h in hasil if 0 <= h['n'] <= batas_hari), key=lambda h: (h['iso'], h['nama'], h['ket']))


def teks_daftar(orang: list) -> str:
    if not orang:
        return 'Belum ada yang disimpan. Tambahkan dengan <b>/ultah Nama 5 Februari 1999 18:30</b> atau <b>/wafat Nama 1 Januari 2001</b>.'
    baris = []
    for o in orang:
        d = date.fromisoformat(o['tgl'])
        ket = f"lahir {d.day} {cs.BULAN_MASEHI[d.month - 1]} {d.year}" + (f" pukul {o['jam']}" if o['jam'] else '') if o['jenis'] == 'lahir' else f"wafat {d.day} {cs.BULAN_MASEHI[d.month - 1]} {d.year}"
        baris.append(f"<b>{o['id']}</b>. {html.escape(o['nama'])} - {ket}")
    return '<b>Tersimpan</b>\n' + '\n'.join(baris) + '\n\nHapus: /lupakan nomor'


def teks_kejadian(daftar: list, judul: str, maks: int = 12) -> str:
    if not daftar:
        return f'<b>{judul}</b>\nTidak ada.'
    baris = []
    for k in daftar[:maks]:
        d = date.fromisoformat(k['iso'])
        baris.append(f"{'🥀' if k['jenis'] == 'wafat' else '🎂'} <b>{html.escape(k['nama'])}</b>: {k['ket']}\n    {d.day} {cs.BULAN_MASEHI[d.month - 1]} {d.year} - {_lagi(k['n'])}")
    lebih = f'\n\n(+{len(daftar) - maks} lainnya)' if len(daftar) > maks else ''
    return f'<b>{judul}</b>\n' + '\n'.join(baris) + lebih


def baca_waktu(arg: str) -> tuple:
    """'2-12-2026 05:29 Surabaya' -> (date|None, 'HH:MM'|None, 'Surabaya'). Semua bagian opsional; urutannya bebas.
    Tanggal tak valid -> InputError. Sisa teks (setelah tanggal dan jam dibuang) dikembalikan apa adanya untuk dibaca sebagai lokasi."""
    sisa, tgl = arg, None
    for pola, ambil in _POLA_TGL:
        m = pola.search(sisa)
        if m:
            y, mo, d = ambil(m)
            try:
                tgl = date(y, mo, d)
            except ValueError:
                raise InputError('Tanggal itu tidak valid.') from None
            sisa = sisa[:m.start()] + ' ' + sisa[m.end():]
            break
    jam, m = None, (None if _KOORDINAT.search(sisa) else _JAM.search(sisa))          # "7.25 112.75" adalah koordinat, bukan jam 07:25
    if m:
        jam, sisa = f'{int(m[1]):02d}:{m[2]}', sisa[:m.start()] + ' ' + sisa[m.end():]
    return tgl, jam, ' '.join(sisa.split())
