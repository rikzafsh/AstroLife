"""Basis data SQLite asisten: lokasi berkas, koneksi, dan migrasi skema bertahap (PRAGMA user_version).

Tabel baru ditambahkan sebagai migrasi berikutnya pada MIGRASI; migrasi yang sudah dirilis tidak boleh diubah.
"""
import os
import sqlite3
from pathlib import Path

_DEFAULT = Path(__file__).resolve().parent.parent / 'data' / 'asisten.sqlite'

SKEMA_V1 = """
CREATE TABLE pengguna (
    id INTEGER PRIMARY KEY,
    telegram_chat_id INTEGER UNIQUE,                 -- identitas utama; NULL untuk profil yang hanya dibuat di web (belum ada)
    nama TEXT NOT NULL DEFAULT '',
    aktif INTEGER NOT NULL DEFAULT 1,                -- 0 bila pengguna memblokir bot (tidak dikirimi notifikasi)
    dibuat TEXT NOT NULL
);
CREATE TABLE lokasi (
    id INTEGER PRIMARY KEY,
    pengguna_id INTEGER NOT NULL REFERENCES pengguna(id) ON DELETE CASCADE,
    nama TEXT NOT NULL,
    lat REAL NOT NULL, lon REAL NOT NULL, elev REAL NOT NULL DEFAULT 0,
    tz REAL NOT NULL,
    peran TEXT NOT NULL DEFAULT 'utama',             -- utama | rumah | kampus | pengamatan | keluarga | lainnya
    UNIQUE (pengguna_id, nama)
);
CREATE UNIQUE INDEX satu_lokasi_utama ON lokasi (pengguna_id) WHERE peran = 'utama';
CREATE TABLE preferensi (
    pengguna_id INTEGER PRIMARY KEY REFERENCES pengguna(id) ON DELETE CASCADE,
    metode TEXT NOT NULL DEFAULT 'persatuanIslam',
    ihtiyat INTEGER NOT NULL DEFAULT 2,
    imsak INTEGER NOT NULL DEFAULT 10,
    kriteria TEXT NOT NULL DEFAULT 'aritmetis'
);
CREATE TABLE kode_tautan (                           -- kode sekali pakai untuk menautkan peramban ke akun Telegram
    kode TEXT PRIMARY KEY,
    pengguna_id INTEGER NOT NULL REFERENCES pengguna(id) ON DELETE CASCADE,
    kedaluwarsa TEXT NOT NULL
);
CREATE TABLE sesi_web (                              -- hanya hash token yang disimpan; token asli ada di cookie peramban
    token_hash TEXT PRIMARY KEY,
    pengguna_id INTEGER NOT NULL REFERENCES pengguna(id) ON DELETE CASCADE,
    dibuat TEXT NOT NULL
);
CREATE TABLE percakapan (                            -- slot terakhir AstroBot agar pertanyaan lanjutan ("kalau di Surabaya?") tetap nyambung
    pengguna_id INTEGER PRIMARY KEY REFERENCES pengguna(id) ON DELETE CASCADE,
    slots TEXT NOT NULL,
    diperbarui TEXT NOT NULL
);
CREATE TABLE meta (kunci TEXT PRIMARY KEY, nilai TEXT NOT NULL);
"""

SKEMA_V2 = """
CREATE TABLE orang (                                 -- tanggal lahir/wafat yang disimpan pengguna untuk peringatan dan pengingat
    id INTEGER PRIMARY KEY,
    pengguna_id INTEGER NOT NULL REFERENCES pengguna(id) ON DELETE CASCADE,
    nama TEXT NOT NULL,
    jenis TEXT NOT NULL CHECK (jenis IN ('lahir', 'wafat')),
    tgl TEXT NOT NULL,                               -- YYYY-MM-DD (Masehi)
    jam TEXT,                                        -- HH:MM, hanya untuk 'lahir' (memengaruhi hari Hijriah/Jawa)
    UNIQUE (pengguna_id, nama, jenis)
);
ALTER TABLE preferensi ADD COLUMN pengingat INTEGER NOT NULL DEFAULT 0;
ALTER TABLE preferensi ADD COLUMN jam_pengingat TEXT NOT NULL DEFAULT '06:00';
CREATE TABLE pengingat_log (                         -- satu ringkasan per pengguna per tanggal lokal
    pengguna_id INTEGER NOT NULL REFERENCES pengguna(id) ON DELETE CASCADE,
    tanggal TEXT NOT NULL,
    PRIMARY KEY (pengguna_id, tanggal)
);
"""

SKEMA_V3 = """
ALTER TABLE preferensi ADD COLUMN salat_menit INTEGER NOT NULL DEFAULT 0;     -- 0 = tanpa pengingat; selain itu: ingatkan N menit sebelum salat wajib
CREATE TABLE salat_log (                             -- satu pengingat per waktu salat (kunci = nama waktu + epoch ms)
    pengguna_id INTEGER NOT NULL REFERENCES pengguna(id) ON DELETE CASCADE,
    kunci TEXT NOT NULL,
    PRIMARY KEY (pengguna_id, kunci)
);
"""

SKEMA_V4 = """
CREATE TABLE pengingat_khusus (                      -- pengingat satu kali (dari tombol "Ingatkan di Telegram" di web atau bot)
    id INTEGER PRIMARY KEY,
    pengguna_id INTEGER NOT NULL REFERENCES pengguna(id) ON DELETE CASCADE,
    judul TEXT NOT NULL,
    catatan TEXT NOT NULL DEFAULT '',
    waktu TEXT NOT NULL,                             -- saat dikirim, ISO UTC (YYYY-MM-DDTHH:MM:SS)
    terkirim INTEGER NOT NULL DEFAULT 0,
    UNIQUE (pengguna_id, judul, waktu)
);
CREATE INDEX pengingat_khusus_waktu ON pengingat_khusus (terkirim, waktu);
"""

MIGRASI = [SKEMA_V1, SKEMA_V2, SKEMA_V3, SKEMA_V4]                                 # versi basis data = jumlah migrasi yang sudah diterapkan


def lokasi_berkas() -> Path:
    """Berkas basis data: variabel lingkungan ASISTEN_DB, bila tidak ada data/asisten.sqlite."""
    return Path(os.getenv('ASISTEN_DB') or _DEFAULT)


def buka(path=None) -> sqlite3.Connection:
    """Buka koneksi (dibuat dan dimigrasi bila perlu). ':memory:' didukung untuk tes."""
    path = str(path or lokasi_berkas())
    if path != ':memory:':
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    if path != ':memory:':
        db.execute('PRAGMA journal_mode = WAL')     # bot, worker, dan web boleh membuka berkas yang sama
    migrasi(db)
    return db


def migrasi(db: sqlite3.Connection) -> None:
    versi = db.execute('PRAGMA user_version').fetchone()[0]
    for i in range(versi, len(MIGRASI)):
        # Satu migrasi = satu transaksi: skema dan nomor versi berhasil bersama, atau batal bersama
        # (bila gagal di tengah, basis data tetap di versi lama dan migrasi bisa diulang dengan bersih).
        try:
            db.executescript(f'BEGIN;\n{MIGRASI[i]}\nPRAGMA user_version = {i + 1};\nCOMMIT;')
        except sqlite3.Error:
            if db.in_transaction:
                db.rollback()
            raise
