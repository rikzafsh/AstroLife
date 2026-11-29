"""Logika bot Telegram (netral transport): perintah /slash, pesan bebas ke AstroBot, tombol, dan kiriman lokasi.

Satu objek `Asisten` menangani satu pembaruan Telegram. Klien disuntikkan sehingga tes memakai klien tiruan."""
import logging
import re
from datetime import datetime, timezone

from app.bot import jawab
from app.bot.kota import cari_lokasi
from app.persis import salat
from app.services import falak_service as F
from app.services.timezones import tz_from_lon

from asisten import profil, render
from asisten.telegram import GalatTelegram

log = logging.getLogger('asisten')

# (perintah, deskripsi) untuk menu Telegram dan /bantuan
PERINTAH = [
    ('salat', 'Jadwal salat (opsional: nama kota)'),
    ('kalender', 'Tanggal dalam berbagai kalender (opsional: tanggal)'),
    ('puasa', 'Puasa sunah dan hari penting'),
    ('langit', 'Fenomena astronomi mendatang'),
    ('lokasi', 'Lihat atau atur lokasi utama'),
    ('metode', 'Pilih metode jadwal salat'),
    ('kriteria', 'Pilih kriteria kalender Hijriah'),
    ('pengaturan', 'Ringkasan pengaturan Anda'),
    ('tautkan', 'Hubungkan akun ini dengan situs web'),
    ('hapusdata', 'Hapus semua data Anda'),
    ('bantuan', 'Daftar perintah'),
]
KUNCI_KRITERIA = ['aritmetis', *F.hisab.KRITERIA]
# perintah pintasan -> kalimat untuk AstroBot
PINTASAN = {
    'salat': lambda a: f'jadwal salat hari ini di {a}' if a else 'jadwal salat hari ini',
    'kalender': lambda a: f'konversi {a}' if a else 'tanggal hari ini',
    'puasa': lambda a: 'puasa sunah minggu ini',
    'langit': lambda a: 'fenomena astronomi minggu ini',
}
SAPAAN = ('Halo{nama}! Saya <b>AstroLife Assistant</b>, asisten falak dan astronomi Anda.\n\n'
          'Tanyakan apa saja, mis. <i>jadwal salat hari ini</i>, <i>tanggal 17 Agustus 2027 dalam kalender Jawa</i>, atau <i>kapan Ayyamul Bidh berikutnya</i>.\n\n'
          'Mulailah dengan mengatur lokasi: kirim <b>/lokasi nama kota</b> (mis. <i>/lokasi Surabaya</i>) atau kirim lokasi dari Telegram. '
          'Daftar perintah: /bantuan')


class Asisten:
    def __init__(self, db, klien, base_url: str | None = None, sekarang=None):
        self.db, self.klien, self.base_url = db, klien, base_url
        self.sekarang = sekarang or (lambda: datetime.now(timezone.utc))

    # ── masuk ───────────────────────────────────────────────────────
    def tangani(self, pembaruan: dict) -> None:
        """Satu pembaruan Telegram (pesan atau tombol). Galat di sini tidak boleh menghentikan pemanggil."""
        if 'callback_query' in pembaruan:
            return self._tombol(pembaruan['callback_query'])
        pesan = pembaruan.get('message') or {}
        chat = pesan.get('chat') or {}
        if chat.get('type') != 'private' or not chat.get('id'):
            return                                                          # hanya obrolan pribadi
        user = profil.pengguna_telegram(self.db, chat['id'], (pesan.get('from') or {}).get('first_name', ''), self.sekarang())
        if pesan.get('location'):
            return self._terima_lokasi(user, pesan['location'])
        teks = (pesan.get('text') or '').strip()
        if not teks:
            return
        if teks.startswith('/'):
            nama, _, arg = teks.partition(' ')
            return self._perintah(user, nama[1:].split('@')[0].lower(), arg.strip())
        self._tanya(user, teks)

    def _tombol(self, cb: dict) -> None:
        chat_id = ((cb.get('message') or {}).get('chat') or {}).get('id') or (cb.get('from') or {}).get('id')
        self._aman(lambda: self.klien.jawab_callback(cb['id']))
        if not chat_id:
            return
        user = profil.pengguna_telegram(self.db, chat_id, (cb.get('from') or {}).get('first_name', ''), self.sekarang())
        jenis, _, isi = (cb.get('data') or '').partition(':')
        if jenis == 'tanya':
            self._tanya(user, isi)
        elif jenis == 'metode' and isi in salat.METODE:
            profil.simpan_preferensi(self.db, user['id'], metode=isi)
            self._kirim(user, f'Metode jadwal salat: <b>{salat.METODE[isi].name}</b>.')
        elif jenis == 'kriteria' and isi in KUNCI_KRITERIA:
            profil.simpan_preferensi(self.db, user['id'], kriteria=isi)
            self._kirim(user, f'Kriteria Hijriah: <b>{F.nama_kriteria(isi)}</b>.')
        elif jenis == 'hapus':
            if isi == 'ya':
                profil.hapus_pengguna(self.db, user['id'])
                self._kirim(user, 'Semua data Anda sudah dihapus. Kirim /mulai bila ingin memakai asisten lagi.', ada_pengguna=False)
            else:
                self._kirim(user, 'Penghapusan dibatalkan.')

    # ── perintah ────────────────────────────────────────────────────
    def _perintah(self, user: dict, nama: str, arg: str) -> None:
        if nama in PINTASAN:
            return self._tanya(user, PINTASAN[nama](arg))
        aksi = {'start': self._mulai, 'mulai': self._mulai, 'bantuan': self._bantuan, 'help': self._bantuan, 'tautkan': self._tautkan,
                'lokasi': self._lokasi, 'metode': self._pilih_metode, 'kriteria': self._pilih_kriteria,
                'pengaturan': self._pengaturan, 'hapusdata': self._minta_hapus}.get(nama)
        if aksi:
            return aksi(user, arg)
        self._kirim(user, 'Perintah itu belum dikenal. Kirim /bantuan untuk melihat daftar perintah.')

    def _mulai(self, user, arg):
        nama = f", {user['nama']}" if user['nama'] else ''
        self._kirim(user, SAPAAN.format(nama=nama))

    def _bantuan(self, user, arg):
        daftar = '\n'.join(f'/{c} - {d}' for c, d in PERINTAH)
        self._kirim(user, f'<b>Perintah</b>\n{daftar}\n\nAnda juga bisa langsung bertanya dengan kalimat biasa.')

    def _tautkan(self, user, arg):
        kode = profil.buat_kode_tautan(self.db, user['id'], self.sekarang())
        alamat = f"{(self.base_url or '').rstrip('/')}/asisten/" if self.base_url else 'halaman Asisten di situs AstroLife'
        self._kirim(user, f'Kode tautan Anda: <b>{kode}</b>\nBerlaku 10 menit dan hanya sekali pakai.\n\nMasukkan kode ini di {alamat} untuk menghubungkan peramban dengan akun Telegram ini.')

    def _lokasi(self, user, arg):
        if not arg:
            lok = profil.lokasi_utama(self.db, user['id'])
            teks = (f"Lokasi utama: <b>{lok['nama']}</b> ({lok['lat']:.4f}, {lok['lon']:.4f}), zona UTC{lok['tz']:+g}.\n\n" if lok
                    else 'Lokasi utama belum diatur (sementara memakai Yogyakarta).\n\n')
            return self._kirim(user, teks + 'Ubah dengan <b>/lokasi nama kota</b>, <b>/lokasi -7.25 112.75</b>, atau kirim lokasi dari Telegram.')
        r = cari_lokasi(arg)
        if not r:
            return self._kirim(user, 'Saya tidak menemukan nama kota atau koordinat pada pesan itu. Contoh: /lokasi Surabaya atau /lokasi -7.25 112.75')
        if r['status'] == 'ambigu':
            return self._kirim(user, f"Ada beberapa <b>{r['nama']}</b>: {', '.join(r['pilihan'])}. Tulis juga provinsinya, mis. /lokasi {r['nama']} {r['pilihan'][0]}.")
        if r['status'] == 'tak_dikenal':
            return self._kirim(user, f"Kota <b>{r['nama']}</b> belum ada di daftar saya. Kirim koordinatnya: /lokasi -7.25 112.75")
        profil.simpan_lokasi_utama(self.db, user['id'], r['nama'], r['lat'], r['lon'], r.get('elev') or 0.0, r['tz'])
        self._kirim(user, f"Lokasi utama: <b>{r['nama']}</b> ({r['lat']:.4f}, {r['lon']:.4f}), zona UTC{r['tz']:+g}.")

    def _terima_lokasi(self, user, loc: dict):
        lat, lon = float(loc['latitude']), float(loc['longitude'])
        tz = tz_from_lon(lon)
        profil.simpan_lokasi_utama(self.db, user['id'], f'{lat:.3f}, {lon:.3f}', lat, lon, 0.0, tz)
        self._kirim(user, f'Lokasi utama diperbarui ke koordinat Anda ({lat:.4f}, {lon:.4f}), zona UTC{tz:+g}. Elevasi dianggap 0 m.')

    def _pilih_metode(self, user, arg):
        tombol = [[{'teks': m.name, 'data': f'metode:{k}'}] for k, m in salat.METODE.items()]
        self._kirim(user, 'Pilih metode jadwal salat:', tombol)

    def _pilih_kriteria(self, user, arg):
        tombol = [[{'teks': F.nama_kriteria(k), 'data': f'kriteria:{k}'}] for k in KUNCI_KRITERIA]
        self._kirim(user, 'Pilih kriteria kalender Hijriah:', tombol)

    def _pengaturan(self, user, arg):
        lok, pref = profil.lokasi_utama(self.db, user['id']), profil.preferensi(self.db, user['id'])
        self._kirim(user, (f"<b>Pengaturan</b>\nLokasi: {lok['nama'] if lok else 'belum diatur (Yogyakarta)'}\n"
                           f"Metode salat: {salat.METODE.get(pref['metode'], salat.METODE['persatuanIslam']).name} (ihtiyat {pref['ihtiyat']} mnt, imsak {pref['imsak']} mnt)\n"
                           f"Kriteria Hijriah: {F.nama_kriteria(pref['kriteria'])}\n\nUbah: /lokasi, /metode, /kriteria"))

    def _minta_hapus(self, user, arg):
        self._kirim(user, 'Semua data Anda (lokasi, preferensi, tautan web) akan dihapus permanen. Lanjutkan?',
                    [[{'teks': 'Ya, hapus semua', 'data': 'hapus:ya'}, {'teks': 'Batal', 'data': 'hapus:batal'}]])

    # ── tanya AstroBot ──────────────────────────────────────────────
    def _tanya(self, user: dict, teks: str) -> None:
        self._aman(lambda: self.klien.aksi_mengetik(user['telegram_chat_id']))
        try:
            balasan = jawab(teks, profil.konteks_bot(self.db, user['id']), profil.ambil_slots(self.db, user['id'], self.sekarang()), self.sekarang())
        except Exception:                                                   # mesin bot tidak boleh menjatuhkan loop polling
            log.exception('AstroBot gagal untuk %r', teks)
            return self._kirim(user, 'Maaf, terjadi kendala saat menjawab. Coba rumuskan ulang pertanyaannya.')
        profil.simpan_slots(self.db, user['id'], balasan.get('slots'), self.sekarang())
        pesan = render.ke_pesan(balasan, self.base_url)
        for i, bagian in enumerate(pesan['bagian']):
            self._kirim(user, bagian, pesan['tombol'] if i == len(pesan['bagian']) - 1 else None)

    # ── keluar ──────────────────────────────────────────────────────
    def _kirim(self, user: dict, html: str, tombol=None, ada_pengguna=True) -> None:
        try:
            self.klien.kirim_pesan(user['telegram_chat_id'], html, tombol)
        except GalatTelegram as e:
            log.warning('Gagal mengirim ke %s: %s', user['telegram_chat_id'], e)
            if e.diblokir and ada_pengguna:
                profil.tandai_tidak_aktif(self.db, user['telegram_chat_id'])

    @staticmethod
    def _aman(fn) -> None:
        try:
            fn()
        except GalatTelegram:
            pass
