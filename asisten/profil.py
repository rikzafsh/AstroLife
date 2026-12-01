"""Akses data profil: pengguna Telegram, lokasi utama, preferensi, kode tautan web, sesi web, dan slot percakapan.

Semua fungsi menerima koneksi `db` dan (bila bergantung waktu) `sekarang` agar mudah diuji."""
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

MASA_KODE = timedelta(minutes=10)
MASA_SESI = timedelta(days=90)
# kolom tabel preferensi beserta nilai bawaannya (satu-satunya daftar kolom; dipakai membaca dan menyimpan)
PREFERENSI_BAWAAN = {'metode': 'persatuanIslam', 'ihtiyat': 2, 'imsak': 10, 'kriteria': 'aritmetis',
                     'pengingat': 0, 'jam_pengingat': '06:00', 'salat_menit': 0}
MASA_SLOT = timedelta(minutes=30)               # setelah ini pertanyaan lanjutan dianggap topik baru


def _utc(sekarang=None) -> datetime:
    return sekarang or datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec='seconds')


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ── pengguna ────────────────────────────────────────────────────────
def pengguna_telegram(db, chat_id: int, nama: str = '', sekarang=None) -> dict:
    """Pengguna untuk chat Telegram ini; dibuat (beserta preferensi bawaan) bila belum ada. Pengguna yang kembali diaktifkan lagi."""
    with db:
        db.execute('INSERT OR IGNORE INTO pengguna (telegram_chat_id, nama, dibuat) VALUES (?, ?, ?)', (chat_id, nama[:80], _iso(_utc(sekarang))))
        db.execute("UPDATE pengguna SET aktif = 1, nama = CASE WHEN ? != '' THEN ? ELSE nama END WHERE telegram_chat_id = ?", (nama[:80], nama[:80], chat_id))
        p = db.execute('SELECT * FROM pengguna WHERE telegram_chat_id = ?', (chat_id,)).fetchone()
        db.execute('INSERT OR IGNORE INTO preferensi (pengguna_id) VALUES (?)', (p['id'],))
    return dict(p)


def pengguna_id(db, pid: int):
    r = db.execute('SELECT * FROM pengguna WHERE id = ?', (pid,)).fetchone()
    return dict(r) if r else None


def hapus_pengguna(db, pid: int) -> None:
    """Hapus semua data pengguna (tabel lain ikut terhapus lewat ON DELETE CASCADE)."""
    with db:
        db.execute('DELETE FROM pengguna WHERE id = ?', (pid,))


def tandai_tidak_aktif(db, chat_id: int) -> None:
    with db:
        db.execute('UPDATE pengguna SET aktif = 0 WHERE telegram_chat_id = ?', (chat_id,))


# ── lokasi & preferensi ─────────────────────────────────────────────
def lokasi_utama(db, pid: int):
    r = db.execute("SELECT nama, lat, lon, elev, tz FROM lokasi WHERE pengguna_id = ? AND peran = 'utama'", (pid,)).fetchone()
    return dict(r) if r else None


def simpan_lokasi_utama(db, pid: int, nama: str, lat: float, lon: float, elev: float, tz: float) -> None:
    if not (-90 <= lat <= 90 and -180 <= lon <= 180 and -12 <= tz <= 14):
        raise ValueError('Koordinat atau zona waktu di luar jangkauan.')
    with db:
        db.execute("DELETE FROM lokasi WHERE pengguna_id = ? AND peran = 'utama'", (pid,))
        db.execute("INSERT INTO lokasi (pengguna_id, nama, lat, lon, elev, tz, peran) VALUES (?, ?, ?, ?, ?, ?, 'utama') "
                   "ON CONFLICT (pengguna_id, nama) DO UPDATE SET lat=excluded.lat, lon=excluded.lon, elev=excluded.elev, tz=excluded.tz, peran='utama'",
                   (pid, (nama or 'Lokasi saya')[:60], lat, lon, elev or 0.0, tz))


def preferensi(db, pid: int) -> dict:
    r = db.execute(f"SELECT {', '.join(PREFERENSI_BAWAAN)} FROM preferensi WHERE pengguna_id = ?", (pid,)).fetchone()
    return dict(r) if r else dict(PREFERENSI_BAWAAN)


def simpan_preferensi(db, pid: int, **nilai) -> None:
    """Ubah sebagian preferensi (metode, ihtiyat, imsak, kriteria, pengingat, jam_pengingat). Kunci lain diabaikan."""
    sah = {k: v for k, v in nilai.items() if k in PREFERENSI_BAWAAN and v is not None}
    if not sah:
        return
    with db:
        db.execute('INSERT OR IGNORE INTO preferensi (pengguna_id) VALUES (?)', (pid,))
        db.execute('UPDATE preferensi SET ' + ', '.join(f'{k} = ?' for k in sah) + ' WHERE pengguna_id = ?', (*sah.values(), pid))


def konteks_bot(db, pid: int) -> dict:
    """Konteks untuk app.bot.jawab (format yang sama dengan yang dikirim peramban)."""
    pref = preferensi(db, pid)
    ctx = {'salat': {'metode': pref['metode'], 'ihtiyat': pref['ihtiyat'], 'imsak': pref['imsak']}, 'hijriah': {'kriteria': pref['kriteria']}}
    lok = lokasi_utama(db, pid)
    if lok:
        ctx['lokasi'] = lok
    return ctx


# ── orang (lahir/wafat) & pengingat ─────────────────────────────────
MAKS_ORANG = 50


def simpan_orang(db, pid: int, nama: str, jenis: str, tgl: str, jam: str | None = None) -> dict:
    """Tambah atau perbarui (nama+jenis yang sama) satu entri; ValueError bila daftar penuh."""
    nama = nama.strip()[:60]
    with db:
        ada = db.execute('SELECT id FROM orang WHERE pengguna_id = ? AND nama = ? AND jenis = ?', (pid, nama, jenis)).fetchone()
        if not ada and db.execute('SELECT COUNT(*) FROM orang WHERE pengguna_id = ?', (pid,)).fetchone()[0] >= MAKS_ORANG:
            raise ValueError(f'Daftar penuh (maksimum {MAKS_ORANG} entri). Hapus sebagian dengan /lupakan.')
        db.execute('INSERT INTO orang (pengguna_id, nama, jenis, tgl, jam) VALUES (?, ?, ?, ?, ?) '
                   'ON CONFLICT (pengguna_id, nama, jenis) DO UPDATE SET tgl = excluded.tgl, jam = excluded.jam',
                   (pid, nama, jenis, tgl, jam if jenis == 'lahir' else None))
        r = db.execute('SELECT * FROM orang WHERE pengguna_id = ? AND nama = ? AND jenis = ?', (pid, nama, jenis)).fetchone()
    return dict(r)


def daftar_orang(db, pid: int) -> list:
    return [dict(r) for r in db.execute('SELECT * FROM orang WHERE pengguna_id = ? ORDER BY nama COLLATE NOCASE, jenis', (pid,))]


def hapus_orang(db, pid: int, oid: int) -> bool:
    with db:
        return db.execute('DELETE FROM orang WHERE id = ? AND pengguna_id = ?', (oid, pid)).rowcount > 0


def pengguna_pengingat(db) -> list:
    """Pengguna aktif yang menyalakan pengingat, beserta jam pengingat dan lokasi utamanya (bila ada)."""
    return [dict(r) for r in db.execute('SELECT p.*, f.jam_pengingat, f.kriteria FROM pengguna p JOIN preferensi f ON f.pengguna_id = p.id '
                                        'WHERE p.aktif = 1 AND f.pengingat = 1 AND p.telegram_chat_id IS NOT NULL')]


def sudah_diingatkan(db, pid: int, tanggal: str) -> bool:
    return db.execute('SELECT 1 FROM pengingat_log WHERE pengguna_id = ? AND tanggal = ?', (pid, tanggal)).fetchone() is not None


def catat_pengingat(db, pid: int, tanggal: str) -> None:
    with db:
        db.execute('INSERT OR IGNORE INTO pengingat_log (pengguna_id, tanggal) VALUES (?, ?)', (pid, tanggal))
        db.execute('DELETE FROM pengingat_log WHERE pengguna_id = ? AND tanggal < date(?, "-30 days")', (pid, tanggal))


def pengguna_pengingat_salat(db) -> list:
    return [dict(r) for r in db.execute('SELECT p.id, p.telegram_chat_id, f.* FROM pengguna p JOIN preferensi f ON f.pengguna_id = p.id '
                                        'WHERE p.aktif = 1 AND f.salat_menit > 0 AND p.telegram_chat_id IS NOT NULL')]


def catat_salat(db, pid: int, kunci: str) -> bool:
    """True bila kunci ini baru dicatat (belum pernah diingatkan)."""
    with db:
        baru = db.execute('INSERT OR IGNORE INTO salat_log (pengguna_id, kunci) VALUES (?, ?)', (pid, kunci)).rowcount > 0
        db.execute('DELETE FROM salat_log WHERE pengguna_id = ? AND rowid NOT IN (SELECT rowid FROM salat_log WHERE pengguna_id = ? ORDER BY rowid DESC LIMIT 20)', (pid, pid))
    return baru


# ── pengingat satu kali ─────────────────────────────────────────────
MAKS_PENGINGAT = 100
JANGKAUAN_PENGINGAT = timedelta(days=366 * 3)
TOLERANSI_TERLAMBAT = timedelta(hours=12)       # pengingat yang terlewat lebih lama dari ini (bot mati) dibuang, bukan dikirim basi


def tambah_pengingat(db, pid: int, judul: str, waktu: datetime, catatan: str = '', sekarang=None) -> dict:
    """Jadwalkan satu pesan. ValueError bila waktu sudah lewat/terlalu jauh atau jatah penuh. Judul/waktu yang sama tidak digandakan."""
    t = _utc(sekarang)
    waktu = waktu.astimezone(timezone.utc).replace(microsecond=0)
    judul = ' '.join(judul.split())[:120]
    if not judul:
        raise ValueError('Judul pengingat kosong.')
    if waktu <= t:
        raise ValueError('Waktu pengingat itu sudah lewat.')
    if waktu > t + JANGKAUAN_PENGINGAT:
        raise ValueError('Pengingat maksimum 3 tahun ke depan.')
    with db:
        ada = db.execute('SELECT id FROM pengingat_khusus WHERE pengguna_id = ? AND judul = ? AND waktu = ?', (pid, judul, _iso(waktu)[:19])).fetchone()
        if not ada and db.execute('SELECT COUNT(*) FROM pengingat_khusus WHERE pengguna_id = ? AND terkirim = 0', (pid,)).fetchone()[0] >= MAKS_PENGINGAT:
            raise ValueError(f'Jatah pengingat penuh ({MAKS_PENGINGAT}). Batalkan sebagian dengan /batal.')
        db.execute('INSERT OR IGNORE INTO pengingat_khusus (pengguna_id, judul, catatan, waktu) VALUES (?, ?, ?, ?)', (pid, judul, catatan[:300], _iso(waktu)[:19]))
        r = db.execute('SELECT * FROM pengingat_khusus WHERE pengguna_id = ? AND judul = ? AND waktu = ?', (pid, judul, _iso(waktu)[:19])).fetchone()
    return dict(r)


def daftar_pengingat(db, pid: int) -> list:
    return [dict(r) for r in db.execute('SELECT * FROM pengingat_khusus WHERE pengguna_id = ? AND terkirim = 0 ORDER BY waktu', (pid,))]


def batalkan_pengingat(db, pid: int, rid: int) -> bool:
    with db:
        return db.execute('DELETE FROM pengingat_khusus WHERE id = ? AND pengguna_id = ? AND terkirim = 0', (rid, pid)).rowcount > 0


def pengingat_jatuh_tempo(db, sekarang=None) -> list:
    t = _utc(sekarang)
    return [dict(r) for r in db.execute('SELECT k.*, p.telegram_chat_id FROM pengingat_khusus k JOIN pengguna p ON p.id = k.pengguna_id '
                                        'WHERE k.terkirim = 0 AND k.waktu <= ? AND p.aktif = 1 AND p.telegram_chat_id IS NOT NULL ORDER BY k.waktu', (_iso(t)[:19],))]


def tandai_pengingat(db, rid: int) -> None:
    with db:
        db.execute('UPDATE pengingat_khusus SET terkirim = 1 WHERE id = ?', (rid,))
        db.execute("DELETE FROM pengingat_khusus WHERE terkirim = 1 AND waktu < datetime('now', '-30 days')")


# ── tautan web ──────────────────────────────────────────────────────
def buat_kode_tautan(db, pid: int, sekarang=None) -> str:
    """Kode 6 digit sekali pakai (berlaku 10 menit); kode lama pengguna yang sama dibatalkan."""
    t = _utc(sekarang)
    with db:
        db.execute('DELETE FROM kode_tautan WHERE pengguna_id = ? OR kedaluwarsa < ?', (pid, _iso(t)))
        while True:
            kode = f'{secrets.randbelow(10 ** 6):06d}'
            if not db.execute('SELECT 1 FROM kode_tautan WHERE kode = ?', (kode,)).fetchone():
                break
        db.execute('INSERT INTO kode_tautan (kode, pengguna_id, kedaluwarsa) VALUES (?, ?, ?)', (kode, pid, _iso(t + MASA_KODE)))
    return kode


def tautkan_web(db, kode: str, sekarang=None):
    """Tukar kode dengan token sesi (None bila kode salah/kedaluwarsa). Kode langsung hangus."""
    t = _utc(sekarang)
    kode = ''.join(c for c in str(kode) if c.isdigit())
    with db:
        r = db.execute('SELECT pengguna_id, kedaluwarsa FROM kode_tautan WHERE kode = ?', (kode,)).fetchone()
        if not r:
            return None
        db.execute('DELETE FROM kode_tautan WHERE kode = ?', (kode,))
        if r['kedaluwarsa'] < _iso(t):
            return None
        db.execute('DELETE FROM sesi_web WHERE dibuat < ?', (_iso(t - MASA_SESI),))      # sapu sesi kedaluwarsa
        token = secrets.token_urlsafe(32)
        db.execute('INSERT INTO sesi_web (token_hash, pengguna_id, dibuat) VALUES (?, ?, ?)', (_hash(token), r['pengguna_id'], _iso(t)))
    return token


def pengguna_dari_token(db, token: str, sekarang=None):
    if not token:
        return None
    r = db.execute('SELECT p.*, s.dibuat AS sesi_dibuat FROM sesi_web s JOIN pengguna p ON p.id = s.pengguna_id WHERE s.token_hash = ?', (_hash(token),)).fetchone()
    if not r or r['sesi_dibuat'] < _iso(_utc(sekarang) - MASA_SESI):
        return None
    return dict(r)


def akhiri_sesi(db, token: str) -> None:
    with db:
        db.execute('DELETE FROM sesi_web WHERE token_hash = ?', (_hash(token or ''),))


# ── percakapan & meta ───────────────────────────────────────────────
def ambil_slots(db, pid: int, sekarang=None) -> dict:
    r = db.execute('SELECT slots, diperbarui FROM percakapan WHERE pengguna_id = ?', (pid,)).fetchone()
    if not r or r['diperbarui'] < _iso(_utc(sekarang) - MASA_SLOT):
        return {}
    try:
        return json.loads(r['slots'])
    except ValueError:
        return {}


def simpan_slots(db, pid: int, slots: dict, sekarang=None) -> None:
    with db:
        db.execute('INSERT INTO percakapan (pengguna_id, slots, diperbarui) VALUES (?, ?, ?) '
                   'ON CONFLICT (pengguna_id) DO UPDATE SET slots = excluded.slots, diperbarui = excluded.diperbarui',
                   (pid, json.dumps(slots or {}, ensure_ascii=False), _iso(_utc(sekarang))))


def meta(db, kunci: str, bawaan=None):
    r = db.execute('SELECT nilai FROM meta WHERE kunci = ?', (kunci,)).fetchone()
    return r['nilai'] if r else bawaan


def atur_meta(db, kunci: str, nilai) -> None:
    with db:
        db.execute('INSERT INTO meta (kunci, nilai) VALUES (?, ?) ON CONFLICT (kunci) DO UPDATE SET nilai = excluded.nilai', (kunci, str(nilai)))
