"""Logika bot Telegram (netral transport): perintah /slash, pesan bebas ke AstroBot, tombol, dan kiriman lokasi.

Satu objek `Asisten` menangani satu pembaruan Telegram. Klien disuntikkan sehingga tes memakai klien tiruan."""
import logging
import html
import re
from datetime import datetime, timedelta, timezone

from app.bot import jawab
from app.bot.kota import cari_lokasi
from app.persis import salat
from app.services import falak_service as F
from app.services import calendar_service as cs
from app.services import langit_service
from app.services import peringatan_service as PS
from app.services.falak_service import InputError
from app.services.timezones import tz_from_lon

from asisten import peringatan_bot as PB, profil, render
from asisten.telegram import GalatTelegram

log = logging.getLogger('asisten')

# (perintah, deskripsi) untuk menu Telegram dan /bantuan
PERINTAH = [
    ('salat', 'Jadwal salat (opsional: nama kota)'),
    ('kalender', 'Tanggal dalam berbagai kalender (opsional: tanggal)'),
    ('puasa', 'Puasa sunah dan hari penting'),
    ('langit', 'Fenomena astronomi mendatang'),
    ('prasasti', 'Penanggalan Jawa Kuno gaya prasasti: /prasasti 2-12-2026 11:35 Surabaya'),
    ('ultah', 'Simpan tanggal lahir: /ultah Nama 5 Februari 1999 18:30'),
    ('wafat', 'Simpan tanggal wafat: /wafat Nama 1 Januari 2001'),
    ('daftar', 'Daftar tanggal yang tersimpan'),
    ('peringatan', 'Ulang tahun dan peringatan terdekat'),
    ('pengingat', 'Pengingat harian: /pengingat on|mati|07:00'),
    ('pengingatsalat', 'Pengingat sebelum salat: /pengingatsalat 15|mati'),
    ('pengingatku', 'Daftar pengingat yang sudah dijadwalkan'),
    ('batal', 'Batalkan pengingat: /batal nomor'),
    ('lupakan', 'Hapus entri: /lupakan nomor'),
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
    # nama perintah Telegram -> nama metode penanganannya (perintah pintasan ada di PINTASAN)
    AKSI = {'start': '_mulai', 'mulai': '_mulai', 'bantuan': '_bantuan', 'help': '_bantuan', 'tautkan': '_tautkan',
            'ultah': '_ultah', 'wafat': '_wafat', 'daftar': '_daftar', 'peringatan': '_peringatan', 'prasasti': '_prasasti',
            'pengingat': '_pengingat', 'pengingatsalat': '_pengingat_salat', 'pengingatku': '_pengingatku', 'batal': '_batal',
            'lupakan': '_lupakan', 'lokasi': '_lokasi', 'metode': '_pilih_metode', 'kriteria': '_pilih_kriteria',
            'pengaturan': '_pengaturan', 'hapusdata': '_minta_hapus'}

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
        metode = self.AKSI.get(nama)
        if metode:
            return getattr(self, metode)(user, arg)
        self._kirim(user, 'Perintah itu belum dikenal. Kirim /bantuan untuk melihat daftar perintah.')

    def _mulai(self, user, arg):
        nama = f", {html.escape(user['nama'])}" if user['nama'] else ''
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
                           f"Kriteria Hijriah: {F.nama_kriteria(pref['kriteria'])}\n"
                           f"Pengingat harian: {'menyala, pukul ' + pref['jam_pengingat'] if pref['pengingat'] else 'mati'}\n"
                           f"Pengingat salat: {str(pref['salat_menit']) + ' menit sebelum waktu salat' if pref['salat_menit'] else 'mati'}\n\n"
                           'Ubah: /lokasi, /metode, /kriteria, /pengingat, /pengingatsalat'))

    # ── peringatan ──────────────────────────────────────────────────
    def _simpan_orang(self, user, arg, jenis):
        try:
            nama, tgl, jam = PB.baca_entri(arg, jenis == 'lahir')
            if jenis == 'lahir':
                PS.data_lahir(tgl, jam, PB.LOK_BAWAAN, 'aritmetis')            # uji hisab: tanggal di luar jangkauan ditolak sekarang
            else:
                PS.kematian(tgl)
            o = profil.simpan_orang(self.db, user['id'], nama, jenis, tgl.isoformat(), jam)
        except (InputError, ValueError) as e:
            return self._kirim(user, f'{html.escape(str(e))}\n\nContoh: <b>/{"ultah Ibu 5 Februari 1999 18:30" if jenis == "lahir" else "wafat Kakek 1 Januari 2001"}</b>')
        self._kirim(user, f"Tersimpan: <b>{html.escape(o['nama'])}</b> ({jenis}), nomor {o['id']}. Lihat /peringatan atau nyalakan /pengingat on."
                          + (' Jam lahir tidak ditulis; dianggap tengah hari (hari Hijriah/Jawa bisa meleset bila lahir sekitar magrib).' if jenis == 'lahir' and not jam else ''))

    def _ultah(self, user, arg): self._simpan_orang(user, arg, 'lahir')
    def _wafat(self, user, arg): self._simpan_orang(user, arg, 'wafat')

    def _daftar(self, user, arg):
        self._kirim(user, PB.teks_daftar(profil.daftar_orang(self.db, user['id'])))

    def _lupakan(self, user, arg):
        if not arg.strip().isdigit():
            return self._kirim(user, 'Tulis nomor entri, mis. /lupakan 3. Lihat nomor lewat /daftar.')
        self._kirim(user, 'Entri dihapus.' if profil.hapus_orang(self.db, user['id'], int(arg)) else 'Nomor itu tidak ada di daftar Anda.')

    def _peringatan(self, user, arg):
        orang = profil.daftar_orang(self.db, user['id'])
        if not orang:
            return self._kirim(user, PB.teks_daftar(orang))
        lok = profil.lokasi_utama(self.db, user['id']) or PB.LOK_BAWAAN
        hari_ini = (self.sekarang().astimezone(timezone.utc) + timedelta(hours=lok['tz'])).date()
        self._kirim(user, PB.teks_kejadian(PB.kejadian(orang, hari_ini, lok, profil.preferensi(self.db, user['id'])['kriteria'], batas_hari=120), 'Terdekat (120 hari ke depan)'))

    def _pengingat(self, user, arg):
        a = arg.strip().lower()
        pref = profil.preferensi(self.db, user['id'])
        if re.fullmatch(r'([01]?\d|2[0-3])[:.][0-5]\d', a):
            h, m = re.split(r'[:.]', a)
            profil.simpan_preferensi(self.db, user['id'], pengingat=1, jam_pengingat=f'{int(h):02d}:{m}')
            return self._kirim(user, f'Pengingat menyala, dikirim sekitar pukul <b>{int(h):02d}:{m}</b> waktu lokasi Anda.')
        if a in ('on', 'nyala', 'hidup', 'ya'):
            profil.simpan_preferensi(self.db, user['id'], pengingat=1)
            return self._kirim(user, f"Pengingat menyala (pukul {pref['jam_pengingat']}). Anda diberi tahu pada hari H, 1, 3, dan 7 hari sebelumnya. Ubah jam: /pengingat 07:00")
        if a in ('off', 'mati', 'tidak'):
            profil.simpan_preferensi(self.db, user['id'], pengingat=0)
            return self._kirim(user, 'Pengingat dimatikan.')
        self._kirim(user, f"Pengingat harian: <b>{'menyala' if pref['pengingat'] else 'mati'}</b> (pukul {pref['jam_pengingat']}).\nPakai: /pengingat on, /pengingat mati, atau /pengingat 07:00")

    def _prasasti(self, user, arg):
        """/prasasti [tanggal] [jam] [kota]: tanpa argumen = saat ini; hanya tanggal = tanpa muhurta dan rasi (jam tak diketahui)."""
        try:
            tgl, jam, sisa = PB.baca_waktu(arg)
            lok = profil.lokasi_utama(self.db, user['id']) or PB.LOK_BAWAAN
            nama_lok = lok.get('nama') or 'Yogyakarta'
            if sisa:
                r = cari_lokasi(sisa)
                if not r or r['status'] not in ('ok', 'koordinat'):
                    return self._kirim(user, 'Lokasi <b>' + html.escape(sisa) + '</b> tidak saya kenali atau ambigu. Tulis nama kota (mis. Surabaya) atau koordinat (-7.25 112.75), atau kosongkan untuk memakai lokasi utama.')
                lok, nama_lok = {'lat': r['lat'], 'lon': r['lon'], 'elev': r.get('elev') or 0.0, 'tz': r['tz']}, r['nama']
            lok = {**lok, 'elev': lok.get('elev') or 0.0}
            sekarang = self.sekarang()
            lokal_kini = (sekarang.astimezone(timezone.utc) + timedelta(hours=lok['tz'])).replace(tzinfo=None)
            if tgl is None and jam is None:
                ms, tgl, jam_ada = int(sekarang.timestamp() * 1000), lokal_kini.date(), True
                jam = lokal_kini.strftime('%H:%M')
            elif jam is None:                                                       # hanya tanggal
                PS._periksa_tahun(tgl, 'Tanggal')
                ms, jam_ada = langit_service.ms_udaya(tgl, lok), False
            else:                                                                   # jam (tanggal bawaan: hari ini)
                tgl = tgl or lokal_kini.date()
                PS._periksa_tahun(tgl, 'Tanggal')
                h, m = int(jam[:2]), int(jam[3:])
                ms, jam_ada = int((datetime(tgl.year, tgl.month, tgl.day, h, m) - timedelta(hours=lok['tz']) - datetime(1970, 1, 1)).total_seconds() * 1000), True
            hasil = langit_service.prasasti(ms, lok, jam_ada)
        except InputError as e:
            return self._kirim(user, html.escape(str(e)) + '\n\nContoh: /prasasti, /prasasti 2-12-2026, /prasasti 2 Desember 2026 11:35, /prasasti 2-12-2026 05:29 Surabaya')
        tz = f"UTC{lok['tz']:+g}"
        waktu = (f'{tgl.day} {cs.BULAN_MASEHI[tgl.month - 1]} {tgl.year} pukul {jam} ({tz})' if jam_ada
                 else f'{tgl.day} {cs.BULAN_MASEHI[tgl.month - 1]} {tgl.year}')
        catatan = '' if jam_ada else '\n\n<i>Jam tidak diberikan: tithi, nakṣatra, yoga, dan karaṇa dihitung pada saat Matahari terbit hari itu; muhūrta dan rāśi tidak ditampilkan.</i>'
        self._kirim(user, f'📜 <b>Prasasti</b>\n{waktu}, {html.escape(nama_lok)}\n\n{html.escape(hasil["teks"])}{catatan}')

    def _pengingat_salat(self, user, arg):
        a = arg.strip().lower()
        pref = profil.preferensi(self.db, user['id'])
        if a.isdigit() and 1 <= int(a) <= 120:
            profil.simpan_preferensi(self.db, user['id'], salat_menit=int(a))
            return self._kirim(user, f'Anda akan diingatkan <b>{int(a)} menit</b> sebelum tiap salat wajib (Subuh, Zuhur, Asar, Magrib, Isya), sesuai lokasi dan metode Anda.')
        if a in ('off', 'mati', 'tidak', '0'):
            profil.simpan_preferensi(self.db, user['id'], salat_menit=0)
            return self._kirim(user, 'Pengingat salat dimatikan.')
        self._kirim(user, f"Pengingat salat: <b>{str(pref['salat_menit']) + ' menit sebelumnya' if pref['salat_menit'] else 'mati'}</b>.\nPakai: /pengingatsalat 15 (1-120 menit) atau /pengingatsalat mati")

    def _pengingatku(self, user, arg):
        daftar = profil.daftar_pengingat(self.db, user['id'])
        if not daftar:
            return self._kirim(user, 'Belum ada pengingat terjadwal. Tambahkan lewat tombol <b>Ingatkan di Telegram</b> di situs AstroLife (tautkan dulu dengan /tautkan).')
        lok = profil.lokasi_utama(self.db, user['id']) or PB.LOK_BAWAAN
        baris = [f"<b>{r['id']}</b>. {html.escape(r['judul'])} - {(datetime.fromisoformat(r['waktu']) + timedelta(hours=lok['tz'])).strftime('%d/%m/%Y %H:%M')}" for r in daftar[:30]]
        self._kirim(user, '<b>Pengingat terjadwal</b> (waktu lokal lokasi Anda)\n' + '\n'.join(baris) + '\n\nBatalkan: /batal nomor')

    def _batal(self, user, arg):
        if not arg.strip().isdigit():
            return self._kirim(user, 'Tulis nomor pengingat, mis. /batal 3. Lihat nomor lewat /pengingatku.')
        self._kirim(user, 'Pengingat dibatalkan.' if profil.batalkan_pengingat(self.db, user['id'], int(arg)) else 'Nomor itu tidak ada di daftar pengingat Anda.')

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
    def _kirim(self, user: dict, isi: str, tombol=None, ada_pengguna=True) -> None:
        """Kirim pesan HTML ke pengguna; pemblokiran bot menandai pengguna tidak aktif (kecuali datanya baru dihapus)."""
        try:
            self.klien.kirim_pesan(user['telegram_chat_id'], isi, tombol)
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
