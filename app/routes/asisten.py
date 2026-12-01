"""Rute Asisten: menautkan peramban ke akun Telegram dengan kode sekali pakai, lalu membaca/menyimpan profil akun.

Sesi web = cookie HttpOnly berisi token acak (hanya hash-nya disimpan di basis data)."""
import time
from datetime import datetime, timezone
from collections import defaultdict, deque

from flask import Blueprint, current_app, g, jsonify, render_template, request

from app.persis import salat
from app.services import falak_service as F
from app.services import peringatan_service as PS
from asisten import db as basisdata, profil

asisten_bp = Blueprint('asisten', __name__)
COOKIE = 'astrolife_sesi'
_percobaan = defaultdict(lambda: deque(maxlen=10))              # IP -> waktu percobaan kode terakhir (batasi tebak-tebakan kode)
BATAS_PERCOBAAN, JENDELA = 8, 60


def db():
    """Koneksi basis data untuk satu permintaan (ditutup otomatis)."""
    if 'asisten_db' not in g:
        g.asisten_db = basisdata.buka()
    return g.asisten_db


@asisten_bp.teardown_app_request
def _tutup(_=None):
    d = g.pop('asisten_db', None)
    if d is not None:
        d.close()


def _pengguna():
    return profil.pengguna_dari_token(db(), request.cookies.get(COOKIE, ''))


def _terlalu_sering() -> bool:
    t = time.time()
    for ip in [ip for ip, r in _percobaan.items() if not r or t - r[-1] > JENDELA]:
        del _percobaan[ip]                                       # buang IP yang sudah tenang agar dict tidak membengkak
    riwayat = _percobaan[request.remote_addr or '-']
    while riwayat and t - riwayat[0] > JENDELA:
        riwayat.popleft()
    if len(riwayat) >= BATAS_PERCOBAAN:
        return True
    riwayat.append(t)
    return False


def _ringkas(p: dict) -> dict:
    """Profil untuk peramban, dalam bentuk yang sama dengan AstroPrefs (lokasi, salat, hijriah)."""
    pref = profil.preferensi(db(), p['id'])
    return {'terhubung': True, 'nama': p['nama'], 'lokasi': profil.lokasi_utama(db(), p['id']),
            'salat': {'metode': pref['metode'], 'ihtiyat': pref['ihtiyat'], 'imsak': pref['imsak']}, 'hijriah': {'kriteria': pref['kriteria']},
            'nama_metode': salat.METODE[pref['metode']].name if pref['metode'] in salat.METODE else pref['metode'], 'nama_kriteria': F.nama_kriteria(pref['kriteria'])}


@asisten_bp.route('/')
def index():
    return render_template('asisten/index.html', bot_username=current_app.config.get('TELEGRAM_BOT_USERNAME', ''))


@asisten_bp.route('/api/profil', methods=['GET'])
def baca_profil():
    p = _pengguna()
    return jsonify(_ringkas(p) if p else {'terhubung': False})


@asisten_bp.route('/api/tautkan', methods=['POST'])
def tautkan():
    if _terlalu_sering():
        return jsonify({'status': 'error', 'message': 'Terlalu banyak percobaan. Tunggu semenit lalu coba lagi.'}), 429
    kode = str((request.get_json(silent=True) or {}).get('kode', ''))
    token = profil.tautkan_web(db(), kode)
    if not token:
        return jsonify({'status': 'error', 'message': 'Kode salah atau sudah kedaluwarsa. Kirim /tautkan lagi ke bot untuk kode baru.'}), 400
    r = jsonify({'status': 'success', **_ringkas(profil.pengguna_dari_token(db(), token))})
    r.set_cookie(COOKIE, token, max_age=int(profil.MASA_SESI.total_seconds()), httponly=True, samesite='Lax', secure=request.is_secure)
    return r


@asisten_bp.route('/api/profil', methods=['PUT'])
def simpan_profil():
    """Simpan pengaturan peramban (lokasi, salat, hijriah) ke akun."""
    p = _pengguna()
    if not p:
        return jsonify({'status': 'error', 'message': 'Belum terhubung ke akun.'}), 401
    d = request.get_json(silent=True) or {}
    try:
        lok, s, h = d.get('lokasi') or {}, d.get('salat') or {}, d.get('hijriah') or {}
        if lok:
            profil.simpan_lokasi_utama(db(), p['id'], str(lok.get('nama') or 'Lokasi saya'), float(lok['lat']), float(lok['lon']),
                                       float(lok.get('elev') or 0), float(lok['tz']) if lok.get('tz') not in (None, '') else F.tz_from_lon(float(lok['lon'])))
        metode = s.get('metode') if s.get('metode') in salat.METODE else None
        kriteria = h.get('kriteria') if h.get('kriteria') in ('aritmetis', *F.hisab.KRITERIA) else None
        profil.simpan_preferensi(db(), p['id'], metode=metode, kriteria=kriteria,
                                 ihtiyat=max(0, min(10, int(s['ihtiyat']))) if 'ihtiyat' in s else None,
                                 imsak=max(0, min(60, int(s['imsak']))) if 'imsak' in s else None)
    except (KeyError, TypeError, ValueError) as e:
        return jsonify({'status': 'error', 'message': f'Data tidak valid: {e}'}), 400
    return jsonify({'status': 'success', **_ringkas(p)})


@asisten_bp.route('/api/keluar', methods=['POST'])
def keluar():
    profil.akhiri_sesi(db(), request.cookies.get(COOKIE, ''))
    r = jsonify({'status': 'success'})
    r.delete_cookie(COOKIE)
    return r


@asisten_bp.route('/api/akun', methods=['DELETE'])
def hapus_akun():
    p = _pengguna()
    if not p:
        return jsonify({'status': 'error', 'message': 'Belum terhubung ke akun.'}), 401
    profil.hapus_pengguna(db(), p['id'])
    r = jsonify({'status': 'success'})
    r.delete_cookie(COOKIE)
    return r


# ── daftar lahir/wafat (dipakai halaman Peringatan dan bot) ─────────
@asisten_bp.route('/api/orang', methods=['GET'])
def daftar_orang():
    p = _pengguna()
    if not p:
        return jsonify({'status': 'error', 'message': 'Belum terhubung ke akun.'}), 401
    return jsonify({'status': 'success', 'orang': profil.daftar_orang(db(), p['id'])})


@asisten_bp.route('/api/orang', methods=['POST'])
def simpan_orang():
    p = _pengguna()
    if not p:
        return jsonify({'status': 'error', 'message': 'Belum terhubung ke akun.'}), 401
    d = request.get_json(silent=True) or {}
    jenis, nama, jam = d.get('jenis'), str(d.get('nama') or '').strip(), (str(d.get('jam') or '').strip() or None)
    try:
        if jenis not in ('lahir', 'wafat') or not nama:
            raise F.InputError('Nama dan jenis (lahir/wafat) wajib diisi.')
        tgl = F.parse_tanggal(d.get('tgl'))
        if jenis == 'lahir':
            PS.data_lahir(tgl, jam, {'lat': -7.7956, 'lon': 110.3695, 'elev': 0.0, 'tz': 7.0}, 'aritmetis')      # uji jam & jangkauan hisab
        else:
            PS.kematian(tgl)
        o = profil.simpan_orang(db(), p['id'], nama, jenis, tgl.isoformat(), jam)
    except (F.InputError, ValueError) as e:
        return jsonify({'status': 'error', 'message': str(e)}), 400
    return jsonify({'status': 'success', 'orang': o})


@asisten_bp.route('/api/orang/<int:oid>', methods=['DELETE'])
def hapus_orang(oid):
    p = _pengguna()
    if not p:
        return jsonify({'status': 'error', 'message': 'Belum terhubung ke akun.'}), 401
    if not profil.hapus_orang(db(), p['id'], oid):
        return jsonify({'status': 'error', 'message': 'Entri tidak ditemukan.'}), 404
    return jsonify({'status': 'success'})


# ── pengingat satu kali dari tombol "Ingatkan di Telegram" ──────────
def _json_pengingat(r: dict) -> dict:
    return {'id': r['id'], 'judul': r['judul'], 'catatan': r['catatan'], 'waktu_utc': r['waktu'] + 'Z'}


@asisten_bp.route('/api/pengingat', methods=['GET'])
def daftar_pengingat():
    p = _pengguna()
    if not p:
        return jsonify({'status': 'error', 'message': 'Belum terhubung ke akun.'}), 401
    return jsonify({'status': 'success', 'pengingat': [_json_pengingat(r) for r in profil.daftar_pengingat(db(), p['id'])]})


@asisten_bp.route('/api/pengingat', methods=['POST'])
def tambah_pengingat():
    """JSON: judul, waktu_utc (ISO, mis. 2026-12-24T23:00:00Z), catatan (opsional)."""
    p = _pengguna()
    if not p:
        return jsonify({'status': 'error', 'message': 'Belum terhubung ke akun. Kirim /tautkan ke bot Telegram, lalu masukkan kodenya di halaman AstroBot di Telegram.'}), 401
    d = request.get_json(silent=True) or {}
    try:
        waktu = datetime.fromisoformat(str(d.get('waktu_utc', '')).replace('Z', '+00:00'))
        if waktu.tzinfo is None:
            waktu = waktu.replace(tzinfo=timezone.utc)
        r = profil.tambah_pengingat(db(), p['id'], str(d.get('judul') or ''), waktu, str(d.get('catatan') or ''))
    except (TypeError, ValueError) as e:
        return jsonify({'status': 'error', 'message': str(e) if 'waktu' in str(e).lower() or 'pengingat' in str(e).lower() or 'judul' in str(e).lower() else 'Waktu pengingat tidak valid.'}), 400
    return jsonify({'status': 'success', 'pengingat': _json_pengingat(r)})


@asisten_bp.route('/api/pengingat/<int:rid>', methods=['DELETE'])
def batal_pengingat(rid):
    p = _pengguna()
    if not p:
        return jsonify({'status': 'error', 'message': 'Belum terhubung ke akun.'}), 401
    if not profil.batalkan_pengingat(db(), p['id'], rid):
        return jsonify({'status': 'error', 'message': 'Pengingat tidak ditemukan.'}), 404
    return jsonify({'status': 'success'})


# ── pengaturan notifikasi otomatis ──────────────────────────────────
def _json_notifikasi(pid: int) -> dict:
    pref = profil.preferensi(db(), pid)
    return {'harian': {'aktif': bool(pref['pengingat']), 'jam': pref['jam_pengingat']}, 'salat_menit': pref['salat_menit']}


@asisten_bp.route('/api/notifikasi', methods=['GET'])
def baca_notifikasi():
    p = _pengguna()
    if not p:
        return jsonify({'status': 'error', 'message': 'Belum terhubung ke akun.'}), 401
    return jsonify({'status': 'success', **_json_notifikasi(p['id'])})


@asisten_bp.route('/api/notifikasi', methods=['PUT'])
def simpan_notifikasi():
    """JSON: harian {aktif, jam 'HH:MM'} dan/atau salat_menit (0 = mati, 1-120)."""
    p = _pengguna()
    if not p:
        return jsonify({'status': 'error', 'message': 'Belum terhubung ke akun.'}), 401
    d = request.get_json(silent=True) or {}
    try:
        isi = {}
        if 'harian' in d:
            h = d['harian'] or {}
            isi['pengingat'] = 1 if h.get('aktif') else 0
            if h.get('jam') is not None:
                jam = str(h['jam'])
                if not (len(jam) == 5 and jam[2] == ':' and jam[:2].isdigit() and jam[3:].isdigit() and int(jam[:2]) < 24 and int(jam[3:]) < 60):
                    raise ValueError('Jam harus berformat HH:MM.')
                isi['jam_pengingat'] = jam
        if 'salat_menit' in d:
            m = int(d['salat_menit'])
            if not 0 <= m <= 120:
                raise ValueError('Pengingat salat: 0 (mati) sampai 120 menit.')
            isi['salat_menit'] = m
    except (TypeError, ValueError) as e:
        return jsonify({'status': 'error', 'message': str(e) if 'Jam' in str(e) or 'salat' in str(e) else 'Data tidak valid.'}), 400
    profil.simpan_preferensi(db(), p['id'], **isi)
    return jsonify({'status': 'success', **_json_notifikasi(p['id'])})
