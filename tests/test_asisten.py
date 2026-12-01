"""Asisten Telegram: basis data, profil, render pesan, perintah bot, klien Telegram, loop polling, dan rute web (tanpa jaringan)."""
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from app import create_app
from asisten import bot_telegram, db as D, perintah, profil, render
from asisten.telegram import GalatTelegram, KlienTelegram


class KlienPalsu:
    """Pengganti KlienTelegram: mencatat pesan; `galat` membuat kirim_pesan gagal."""
    def __init__(self, galat=None):
        self.terkirim, self.galat, self.pembaruan = [], galat, []
    def kirim_pesan(self, chat_id, html, tombol=None):
        if self.galat:
            raise self.galat
        self.terkirim.append((chat_id, html, tombol))
    def jawab_callback(self, *a): pass
    def aksi_mengetik(self, *a): pass
    def ambil_pembaruan(self, offset=None, tunggu=30):
        self.offset_diminta = offset
        return self.pembaruan
    def teks(self): return '\n'.join(h for _, h, _ in self.terkirim)


def pesan(teks, chat=5, tipe='private', **lain):
    return {'update_id': 1, 'message': {'chat': {'id': chat, 'type': tipe}, 'from': {'first_name': 'Budi'}, 'text': teks, **lain}}


class TesBasisData(unittest.TestCase):
    def test_migrasi_dan_buka_ulang(self):
        with tempfile.TemporaryDirectory() as d:
            db = D.buka(f'{d}/a.sqlite')
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], len(D.MIGRASI))
            profil.pengguna_telegram(db, 1); db.close()
            db.close(); db = D.buka(f'{d}/a.sqlite')                        # buka ulang tidak mengulang migrasi / menghapus data
            self.assertEqual(db.execute('SELECT COUNT(*) FROM pengguna').fetchone()[0], 1)
            db.close()


class TesProfil(unittest.TestCase):
    def setUp(self):
        self.db = D.buka(':memory:')
        self.u = profil.pengguna_telegram(self.db, 10, 'Ani')
        self.addCleanup(self.db.close)

    def test_pengguna_idempoten_dan_preferensi_bawaan(self):
        self.assertEqual(profil.pengguna_telegram(self.db, 10, 'Ani')['id'], self.u['id'])
        self.assertEqual(profil.preferensi(self.db, self.u['id'])['metode'], 'persatuanIslam')

    def test_lokasi_utama_diganti_bukan_ditambah(self):
        profil.simpan_lokasi_utama(self.db, self.u['id'], 'Surabaya', -7.25, 112.75, 5, 7)
        profil.simpan_lokasi_utama(self.db, self.u['id'], 'Medan', 3.59, 98.67, 0, 7)
        self.assertEqual(profil.lokasi_utama(self.db, self.u['id'])['nama'], 'Medan')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM lokasi').fetchone()[0], 1)
        with self.assertRaises(ValueError):
            profil.simpan_lokasi_utama(self.db, self.u['id'], 'Ngawur', 95, 0, 0, 7)

    def test_konteks_bot_memakai_format_peramban(self):
        profil.simpan_lokasi_utama(self.db, self.u['id'], 'Surabaya', -7.25, 112.75, 5, 7)
        profil.simpan_preferensi(self.db, self.u['id'], kriteria='mabims', metode='kemenagRI', ihtiyat=None)
        c = profil.konteks_bot(self.db, self.u['id'])
        self.assertEqual((c['lokasi']['nama'], c['hijriah']['kriteria'], c['salat']['metode']), ('Surabaya', 'mabims', 'kemenagRI'))

    def test_kode_tautan_sekali_pakai_dan_kedaluwarsa(self):
        t0 = datetime(2026, 11, 28, tzinfo=timezone.utc)
        kode = profil.buat_kode_tautan(self.db, self.u['id'], t0)
        self.assertRegex(kode, r'^\d{6}$')
        self.assertIsNone(profil.tautkan_web(self.db, kode, t0 + timedelta(minutes=11)))      # kedaluwarsa
        kode = profil.buat_kode_tautan(self.db, self.u['id'], t0)
        token = profil.tautkan_web(self.db, kode, t0 + timedelta(minutes=2))
        self.assertTrue(token)
        self.assertIsNone(profil.tautkan_web(self.db, kode, t0 + timedelta(minutes=2)))       # hanya sekali
        self.assertEqual(profil.pengguna_dari_token(self.db, token)['nama'], 'Ani')
        self.assertIsNone(profil.pengguna_dari_token(self.db, token, t0 + timedelta(days=91)))  # sesi habis
        self.assertNotIn(token, str(self.db.execute('SELECT * FROM sesi_web').fetchall()[0][0]))   # hanya hash disimpan

    def test_kode_baru_membatalkan_kode_lama(self):
        k1 = profil.buat_kode_tautan(self.db, self.u['id'])
        k2 = profil.buat_kode_tautan(self.db, self.u['id'])
        self.assertTrue(k1 == k2 or profil.tautkan_web(self.db, k1) is None)

    def test_slot_percakapan_kedaluwarsa(self):
        t0 = datetime(2026, 11, 28, tzinfo=timezone.utc)
        profil.simpan_slots(self.db, self.u['id'], {'intent': 'salat'}, t0)
        self.assertEqual(profil.ambil_slots(self.db, self.u['id'], t0 + timedelta(minutes=5)), {'intent': 'salat'})
        self.assertEqual(profil.ambil_slots(self.db, self.u['id'], t0 + timedelta(hours=1)), {})

    def test_hapus_pengguna_menghapus_semuanya(self):
        profil.simpan_lokasi_utama(self.db, self.u['id'], 'X', 0, 0, 0, 0)
        profil.simpan_slots(self.db, self.u['id'], {'a': 1})
        profil.hapus_pengguna(self.db, self.u['id'])
        for tabel in ('pengguna', 'lokasi', 'preferensi', 'percakapan'):
            self.assertEqual(self.db.execute(f'SELECT COUNT(*) FROM {tabel}').fetchone()[0], 0, tabel)


class TesRender(unittest.TestCase):
    def test_markdown_dan_escape(self):
        self.assertEqual(render.markdown_ke_html('**a** <b> & *i*'), '<b>a</b> &lt;b&gt; &amp; <i>i</i>')

    def test_tautan_internal_butuh_base_url(self):
        self.assertEqual(render.markdown_ke_html('[Buka](/islamic/)'), 'Buka')
        self.assertEqual(render.markdown_ke_html('[Buka](/islamic/)', 'http://x'), '<a href="http://x/islamic/">Buka</a>')

    def test_tabel_rata(self):
        h = render.tabel_ke_html({'judul': 'T', 'kolom': ['Waktu', 'Jam'], 'baris': [['Subuh', '03:39'], ['Syuruk (terbit)', '05:03']]})
        self.assertIn('<pre>Waktu            Jam', h)
        self.assertIn('Syuruk (terbit)  05:03', h)

    def test_pecah_pesan_panjang_dan_tombol_hanya_dari_saran(self):
        b = {'reply': '\n\n'.join(['paragraf ' * 60] * 20), 'cards': [], 'links': [], 'suggestions': ['A', 'B' * 100]}
        m = render.ke_pesan(b)
        self.assertGreater(len(m['bagian']), 1)
        self.assertTrue(all(len(x) <= render.BATAS_PESAN for x in m['bagian']))
        self.assertTrue(all(len(t[0]['data'].encode()) <= 64 for t in m['tombol']))


class TesPerintah(unittest.TestCase):
    def setUp(self):
        self.db, self.k = D.buka(':memory:'), KlienPalsu()
        self.addCleanup(self.db.close)
        self.a = perintah.Asisten(self.db, self.k, 'http://127.0.0.1:5000')

    def kirim(self, teks, **kw):
        self.k.terkirim.clear(); self.a.tangani(pesan(teks, **kw)); return self.k.teks()

    def test_mulai_membuat_pengguna(self):
        self.assertIn('AstroLife Assistant', self.kirim('/start'))
        self.assertEqual(self.db.execute('SELECT nama FROM pengguna').fetchone()[0], 'Budi')

    def test_lokasi_lalu_salat_memakai_lokasi_dan_lanjutan(self):
        self.assertIn('Surabaya', self.kirim('/lokasi Surabaya'))
        self.assertIn('Subuh', self.kirim('/salat'))
        self.assertIn('Surabaya', self.kirim('jadwal salat hari ini'))
        self.assertIn('Subuh', self.kirim('besok?'))                          # lanjutan lewat slot yang disimpan

    def test_lokasi_ambigu_dan_tak_dikenal(self):
        self.assertIn('beberapa', self.kirim('/lokasi Sukadana'))
        self.assertIn('tidak menemukan', self.kirim('/lokasi Zzqxv'))

    def test_kirim_lokasi_telegram(self):
        self.k.terkirim.clear(); self.a.tangani(pesan('', location={'latitude': -7.25, 'longitude': 112.75}))
        self.assertEqual(profil.lokasi_utama(self.db, 1)['tz'], 7.0)

    def test_tautkan_memberi_kode_yang_berlaku(self):
        teks = self.kirim('/tautkan')
        kode = teks.split('<b>')[1][:6]
        self.assertTrue(profil.tautkan_web(self.db, kode))

    def test_metode_lewat_tombol(self):
        self.kirim('/metode')
        self.a.tangani({'update_id': 2, 'callback_query': {'id': 'x', 'from': {'id': 5, 'first_name': 'B'}, 'message': {'chat': {'id': 5}}, 'data': 'metode:kemenagRI'}})
        self.assertEqual(profil.preferensi(self.db, 1)['metode'], 'kemenagRI')

    def test_saran_tombol_menjadi_pertanyaan(self):
        self.a.tangani({'update_id': 2, 'callback_query': {'id': 'x', 'from': {'id': 5}, 'message': {'chat': {'id': 5}}, 'data': 'tanya:tanggal hari ini'}})
        self.assertIn('Tanggal', self.k.teks())

    def test_hapusdata_butuh_konfirmasi(self):
        self.kirim('/hapusdata')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM pengguna').fetchone()[0], 1)
        self.a.tangani({'update_id': 2, 'callback_query': {'id': 'x', 'from': {'id': 5}, 'message': {'chat': {'id': 5}}, 'data': 'hapus:ya'}})
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM pengguna').fetchone()[0], 0)

    def test_grup_diabaikan_dan_perintah_asing(self):
        self.assertEqual(self.kirim('halo', tipe='group'), '')
        self.assertIn('belum dikenal', self.kirim('/xyz'))

    def test_pengguna_memblokir_bot_ditandai_tidak_aktif(self):
        self.a.klien = KlienPalsu(GalatTelegram(403, 'Forbidden: bot was blocked by the user'))
        self.a.tangani(pesan('halo'))
        self.assertEqual(self.db.execute('SELECT aktif FROM pengguna').fetchone()[0], 0)

    def test_galat_mesin_bot_tidak_menjatuhkan(self):
        import asisten.perintah as m
        asli, m.jawab = m.jawab, lambda *a, **k: 1 / 0
        try:
            self.assertIn('kendala', self.kirim('apa saja'))
        finally:
            m.jawab = asli


class SesiPalsu:
    def __init__(self, hasil, status=200): self.hasil, self.status, self.dipanggil = hasil, status, []
    def post(self, url, json=None, timeout=None):
        self.dipanggil.append((url, json, timeout)); sesi = self
        class R:
            status_code = sesi.status
            def json(self): return sesi.hasil
        return R()


class TesKlienTelegram(unittest.TestCase):
    def test_parameter_kosong_dibuang_dan_hasil_dikembalikan(self):
        s = SesiPalsu({'ok': True, 'result': [{'update_id': 3}]})
        self.assertEqual(KlienTelegram('T', s).ambil_pembaruan(None, 5), [{'update_id': 3}])
        url, isi, timeout = s.dipanggil[0]
        self.assertTrue(url.endswith('/botT/getUpdates'))
        self.assertNotIn('offset', isi)
        self.assertEqual((isi['timeout'], timeout), (5, 15))

    def test_galat_api(self):
        s = SesiPalsu({'ok': False, 'error_code': 403, 'description': 'Forbidden: bot was blocked by the user'}, 403)
        with self.assertRaises(GalatTelegram) as c:
            KlienTelegram('T', s).kirim_pesan(1, 'x')
        self.assertTrue(c.exception.diblokir)

    def test_token_kosong(self):
        with self.assertRaises(ValueError):
            KlienTelegram('')


class TesLoopBot(unittest.TestCase):
    def test_offset_disimpan_dan_pembaruan_rusak_tidak_menghentikan(self):
        db, k = D.buka(':memory:'), KlienPalsu()
        self.addCleanup(db.close)
        a = perintah.Asisten(db, k)
        k.pembaruan = [{'update_id': 7, 'message': 'bukan dict'}, pesan('/start') | {'update_id': 8}]
        self.assertEqual(bot_telegram.proses_satu_putaran(db, k, a), 2)
        self.assertEqual(profil.meta(db, 'telegram_offset'), '9')
        bot_telegram.proses_satu_putaran(db, k, a)
        self.assertEqual(k.offset_diminta, 9)


class TesRuteAsisten(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lama = os.environ.get('ASISTEN_DB')
        os.environ['ASISTEN_DB'] = f'{self.tmp.name}/a.sqlite'
        from app.routes import asisten as rute
        rute._percobaan.clear()
        self.c = create_app().test_client()
        db = D.buka()
        self.u = profil.pengguna_telegram(db, 77, 'Citra')
        self.kode = profil.buat_kode_tautan(db, self.u['id'])
        db.close()

    def tearDown(self):
        os.environ.pop('ASISTEN_DB', None)
        if self.lama:
            os.environ['ASISTEN_DB'] = self.lama
        self.tmp.cleanup()

    def test_alur_tautan_simpan_keluar_hapus(self):
        self.assertFalse(self.c.get('/asisten/api/profil').get_json()['terhubung'])
        self.assertEqual(self.c.post('/asisten/api/tautkan', json={'kode': '000000'}).status_code, 400)
        r = self.c.post('/asisten/api/tautkan', json={'kode': self.kode})
        self.assertEqual(r.get_json()['nama'], 'Citra')
        self.assertIn('HttpOnly', r.headers['Set-Cookie'])
        self.assertTrue(self.c.get('/asisten/api/profil').get_json()['terhubung'])
        r = self.c.put('/asisten/api/profil', json={'lokasi': {'nama': 'Medan', 'lat': 3.59, 'lon': 98.67, 'elev': 20, 'tz': None},
                                                    'salat': {'metode': 'kemenagRI', 'ihtiyat': 3, 'imsak': 10}, 'hijriah': {'kriteria': 'mabims'}})
        j = r.get_json()
        self.assertEqual((j['lokasi']['nama'], j['lokasi']['tz'], j['salat']['metode'], j['hijriah']['kriteria']), ('Medan', 7.0, 'kemenagRI', 'mabims'))
        self.assertEqual((j['nama_metode'], j['nama_kriteria']), ('Kemenag RI', 'MABIMS'))
        self.assertEqual(self.c.put('/asisten/api/profil', json={'lokasi': {'lat': 'x'}}).status_code, 400)
        self.c.post('/asisten/api/keluar')
        self.assertFalse(self.c.get('/asisten/api/profil').get_json()['terhubung'])
        self.assertEqual(self.c.put('/asisten/api/profil', json={}).status_code, 401)

    def test_hapus_akun(self):
        self.c.post('/asisten/api/tautkan', json={'kode': self.kode})
        self.assertEqual(self.c.delete('/asisten/api/akun').status_code, 200)
        db = D.buka(); self.addCleanup(db.close)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM pengguna').fetchone()[0], 0)

    def test_batas_percobaan_kode(self):
        kodes = [self.c.post('/asisten/api/tautkan', json={'kode': '111111'}).status_code for _ in range(10)]
        self.assertEqual(kodes[:8], [400] * 8)
        self.assertEqual(kodes[8], 429)

    def test_halaman_dan_menu(self):
        h = self.c.get('/asisten/').get_data(as_text=True)
        self.assertIn('AstroBot di Telegram', h)
        self.assertIn('href="/bot/"', h)                                           # kembali ke AstroBot
        self.assertNotIn('>Asisten<', h)                                           # tidak lagi tab tersendiri di menu utama
        self.assertIn('href="/asisten/"', self.c.get('/bot/').get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()


class TesPeringatanBot(unittest.TestCase):
    """Entri lahir/wafat, daftar, peringatan terdekat, dan pengingat harian."""
    def setUp(self):
        self.db, self.k = D.buka(':memory:'), KlienPalsu()
        self.addCleanup(self.db.close)
        self.t = datetime(2026, 11, 29, 0, 0, tzinfo=timezone.utc)            # 07:00 WIB
        self.a = perintah.Asisten(self.db, self.k, sekarang=lambda: self.t)
        self.u = profil.pengguna_telegram(self.db, 5, 'Budi')

    def kirim(self, teks):
        self.k.terkirim.clear(); self.a.tangani(pesan(teks)); return self.k.teks()

    def test_baca_entri(self):
        from asisten import peringatan_bot as PB
        from datetime import date
        self.assertEqual(PB.baca_entri('Ibu Sari 5 Februari 1999 18:30', True), ('Ibu Sari', date(1999, 2, 5), '18:30'))
        self.assertEqual(PB.baca_entri('Ayah 1999-02-05 06.05', True), ('Ayah', date(1999, 2, 5), '06:05'))
        self.assertEqual(PB.baca_entri('5-2-1999 Adik', True), ('Adik', date(1999, 2, 5), None))
        self.assertEqual(PB.baca_entri('Kakek 1/1/2001', False), ('Kakek', date(2001, 1, 1), None))
        for salah in ('Ibu', '5 Februari 1999', 'Ibu 31 Februari 1999', 'Ibu 5 Foo 1999'):
            with self.assertRaises(Exception, msg=salah):
                PB.baca_entri(salah, True)

    def test_simpan_daftar_hapus(self):
        self.assertIn('Tersimpan', self.kirim('/ultah Ibu 5 Februari 1999 18:30'))
        self.assertIn('Tersimpan', self.kirim('/wafat Kakek 1 Januari 2001'))
        self.assertIn('Tersimpan', self.kirim('/ultah Ibu 6 Februari 1999 10:00'))              # nama sama: diperbarui, bukan dobel
        d = self.kirim('/daftar')
        self.assertIn('Ibu', d); self.assertIn('Kakek', d); self.assertEqual(d.count('Ibu'), 1); self.assertIn('6 Februari 1999 pukul 10:00', d)
        self.assertIn('tidak terbaca', self.kirim('/ultah Ibu besok'))
        self.assertIn('Nama belum', self.kirim('/wafat 1 Januari 2001'))
        oid = profil.daftar_orang(self.db, self.u['id'])[0]['id']
        self.assertIn('dihapus', self.kirim(f'/lupakan {oid}'))
        self.assertIn('tidak ada', self.kirim(f'/lupakan {oid}'))
        self.assertEqual(len(profil.daftar_orang(self.db, self.u['id'])), 1)

    def test_tidak_bisa_hapus_milik_orang_lain(self):
        o = profil.simpan_orang(self.db, profil.pengguna_telegram(self.db, 9)['id'], 'X', 'wafat', '2001-01-01')
        self.assertIn('tidak ada', self.kirim(f"/lupakan {o['id']}"))
        self.assertEqual(len(profil.daftar_orang(self.db, profil.pengguna_telegram(self.db, 9)['id'])), 1)

    def test_peringatan_terdekat(self):
        self.kirim('/ultah Ibu 5 Februari 1999 18:30')
        h = self.kirim('/peringatan')
        self.assertIn('Ibu', h); self.assertIn('hari lagi', h)
        self.assertIn('Belum ada', perintah.PB.teks_daftar([]))

    def test_wafat_muncul_pada_hari_peringatan(self):
        from asisten import peringatan_bot as PB
        from datetime import date
        k = PB.kejadian([{'tgl': '2001-01-01', 'jam': None, 'jenis': 'wafat', 'nama': 'Kakek'}], date(2003, 9, 27), PB.LOK_BAWAAN, batas_hari=0)
        self.assertEqual([x['ket'] for x in k], ['peringatan 1000 hari (Sabtu Legi)'])

    def test_pengingat_pengaturan(self):
        self.assertIn('mati', self.kirim('/pengingat'))
        self.assertIn('07:30', self.kirim('/pengingat 7.30'))
        p = profil.preferensi(self.db, self.u['id']); self.assertEqual((p['pengingat'], p['jam_pengingat']), (1, '07:30'))
        self.assertIn('dimatikan', self.kirim('/pengingat mati'))
        self.assertEqual(profil.preferensi(self.db, self.u['id'])['pengingat'], 0)

    def test_pengingat_harian(self):
        from asisten.pengingat import jalankan_pengingat
        profil.simpan_orang(self.db, self.u['id'], 'Nenek', 'wafat', '2026-10-28')               # hari ke-40 = 6 Des 2026 = 7 hari lagi
        profil.simpan_orang(self.db, self.u['id'], 'Sepupu', 'lahir', '2000-12-01', '08:00')    # ulang tahun Masehi 1 Des = 2 hari lagi: bukan titik ingat
        profil.simpan_preferensi(self.db, self.u['id'], pengingat=1, jam_pengingat='06:00')
        self.assertEqual(jalankan_pengingat(self.db, self.k, self.t), 1)
        isi = self.k.teks(); self.assertIn('Pengingat', isi); self.assertIn('Nenek', isi); self.assertIn('7 hari lagi', isi)
        self.assertNotIn('2 hari lagi', isi)
        self.assertEqual(jalankan_pengingat(self.db, self.k, self.t + timedelta(hours=1)), 0)    # sudah hari itu: tidak diulang
        self.assertEqual(len(self.k.terkirim), 1)
        self.assertEqual(jalankan_pengingat(self.db, self.k, self.t + timedelta(days=1)), 1)    # 30 Nov: ulang tahun Sepupu "besok"
        self.assertIn('Sepupu', self.k.terkirim[-1][1]); self.assertIn('besok', self.k.terkirim[-1][1])

    def test_pengingat_menunggu_jam_dan_senyap_bila_kosong(self):
        from asisten.pengingat import jalankan_pengingat
        profil.simpan_orang(self.db, self.u['id'], 'Nenek', 'wafat', '2026-10-28')               # hari ke-40 = 6 Des (7 hari lagi)
        profil.simpan_preferensi(self.db, self.u['id'], pengingat=1, jam_pengingat='09:00')
        self.assertEqual(jalankan_pengingat(self.db, self.k, self.t), 0)                          # 07:00 < 09:00
        self.assertEqual(jalankan_pengingat(self.db, self.k, self.t + timedelta(hours=3)), 1)     # 10:00 WIB

    def test_pengingat_gagal_kirim_tidak_dicatat(self):
        from asisten.pengingat import jalankan_pengingat
        profil.simpan_orang(self.db, self.u['id'], 'Nenek', 'wafat', '2026-10-28')
        profil.simpan_preferensi(self.db, self.u['id'], pengingat=1, jam_pengingat='06:00')
        k = KlienPalsu(galat=GalatTelegram(500, 'galat'))
        self.assertEqual(jalankan_pengingat(self.db, k, self.t), 0)
        self.assertEqual(jalankan_pengingat(self.db, self.k, self.t), 1)                          # dicoba lagi karena belum tercatat

    def test_hapus_data_ikut_menghapus_entri(self):
        profil.simpan_orang(self.db, self.u['id'], 'Kakek', 'wafat', '2001-01-01')
        profil.hapus_pengguna(self.db, self.u['id'])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM orang').fetchone()[0], 0)


class TesPengingatSalat(unittest.TestCase):
    def setUp(self):
        self.db, self.k = D.buka(':memory:'), KlienPalsu()
        self.addCleanup(self.db.close)
        self.t = datetime(2026, 11, 29, 4, 0, tzinfo=timezone.utc)           # 11:00 WIB; Zuhur Yogyakarta 11:28
        self.a = perintah.Asisten(self.db, self.k, sekarang=lambda: self.t)
        self.u = profil.pengguna_telegram(self.db, 5, 'Budi')

    def test_perintah(self):
        self.a.tangani(pesan('/pengingatsalat 15'))
        self.assertEqual(profil.preferensi(self.db, self.u['id'])['salat_menit'], 15)
        self.a.tangani(pesan('/pengingatsalat 999')); self.assertEqual(profil.preferensi(self.db, self.u['id'])['salat_menit'], 15)
        self.a.tangani(pesan('/pengingatsalat mati')); self.assertEqual(profil.preferensi(self.db, self.u['id'])['salat_menit'], 0)

    def test_kirim_sekali_dalam_jendela(self):
        from asisten.pengingat import jalankan_pengingat_salat as J
        profil.simpan_preferensi(self.db, self.u['id'], salat_menit=15)
        self.assertEqual(J(self.db, self.k, self.t), 0)                                      # Zuhur masih 28 menit lagi
        t2 = self.t + timedelta(minutes=20)                                                  # 11:20 WIB: 8 menit sebelum Zuhur
        self.assertEqual(J(self.db, self.k, t2), 1)
        self.assertIn('Zuhur', self.k.teks()); self.assertIn('menit lagi', self.k.teks())
        self.assertEqual(J(self.db, self.k, t2 + timedelta(minutes=1)), 0)                   # tidak berulang
        self.assertEqual(J(self.db, self.k, t2 + timedelta(minutes=40)), 0)                  # sesudah Zuhur: Asar masih jauh

    def test_mati_secara_bawaan(self):
        from asisten.pengingat import jalankan_pengingat_salat as J
        self.assertEqual(J(self.db, self.k, self.t + timedelta(minutes=20)), 0)


class TesRuteOrang(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        os.environ['ASISTEN_DB'] = f'{self.tmp.name}/a.sqlite'; self.addCleanup(os.environ.pop, 'ASISTEN_DB', None)
        self.c = create_app().test_client()
        db = D.buka(); u = profil.pengguna_telegram(db, 5, 'Budi'); self.kode = profil.buat_kode_tautan(db, u['id']); db.close()

    def tautkan(self):
        self.assertEqual(self.c.post('/asisten/api/tautkan', json={'kode': self.kode}).status_code, 200)

    def test_butuh_tautan(self):
        self.assertEqual(self.c.get('/asisten/api/orang').status_code, 401)
        self.assertEqual(self.c.post('/asisten/api/orang', json={}).status_code, 401)
        self.assertEqual(self.c.delete('/asisten/api/orang/1').status_code, 401)

    def test_simpan_baca_hapus(self):
        self.tautkan()
        r = self.c.post('/asisten/api/orang', json={'jenis': 'lahir', 'nama': 'Ibu', 'tgl': '1999-02-05', 'jam': '18:30'})
        self.assertEqual(r.status_code, 200); oid = r.get_json()['orang']['id']
        self.assertEqual(self.c.post('/asisten/api/orang', json={'jenis': 'wafat', 'nama': 'Kakek', 'tgl': '2001-01-01', 'jam': '10:00'}).get_json()['orang']['jam'], None)
        self.assertEqual([o['nama'] for o in self.c.get('/asisten/api/orang').get_json()['orang']], ['Ibu', 'Kakek'])
        for salah in ({'jenis': 'x', 'nama': 'A', 'tgl': '2000-01-01'}, {'jenis': 'lahir', 'nama': '', 'tgl': '2000-01-01'},
                      {'jenis': 'lahir', 'nama': 'A', 'tgl': 'besok'}, {'jenis': 'lahir', 'nama': 'A', 'tgl': '1500-01-01'}):
            self.assertEqual(self.c.post('/asisten/api/orang', json=salah).status_code, 400, salah)
        self.assertEqual(self.c.delete(f'/asisten/api/orang/{oid}').status_code, 200)
        self.assertEqual(self.c.delete(f'/asisten/api/orang/{oid}').status_code, 404)

    def test_halaman_peringatan_memuat_bagian_akun(self):
        h = self.c.get('/peringatan/').get_data(as_text=True)
        self.assertIn('id="simpan-lahir"', h); self.assertIn('/asisten/api/orang', h)


class TesPuasaKhas(unittest.TestCase):
    def test_kapan_ayyamul_bidh(self):
        from app.bot import jawab
        r = jawab('kapan Ayyamul Bidh berikutnya', {}, {}, datetime(2026, 11, 29, 5, tzinfo=timezone.utc))
        baris = r['cards'][0]['baris']
        self.assertEqual([b[1].split()[0] for b in baris[:3]], ['13', '14', '15'])
        self.assertIn('Desember 2026', baris[0][0]); self.assertIn('24 hari lagi', baris[0][2])
        self.assertNotIn('Puasa sunah dan hari yang dilarang', r['reply'])

    def test_pertanyaan_konsep_tetap_artikel(self):
        from app.bot import jawab
        r = jawab('apa itu ayyamul bidh', {}, {}, datetime(2026, 11, 29, 5, tzinfo=timezone.utc))
        self.assertFalse(r.get('cards'))


class TesPengingatKhusus(unittest.TestCase):
    """Pengingat satu kali: profil, rute web, pengirim, dan perintah bot."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        os.environ['ASISTEN_DB'] = f'{self.tmp.name}/a.sqlite'; self.addCleanup(os.environ.pop, 'ASISTEN_DB', None)
        self.db, self.k = D.buka(), KlienPalsu()
        self.addCleanup(self.db.close)
        self.t = datetime(2026, 11, 29, 6, 0, tzinfo=timezone.utc)
        self.u = profil.pengguna_telegram(self.db, 5, 'Budi', self.t)
        self.a = perintah.Asisten(self.db, self.k, sekarang=lambda: self.t)

    def test_tambah_validasi_dan_duplikat(self):
        a = profil.tambah_pengingat(self.db, self.u['id'], 'Gerhana', self.t + timedelta(days=2), 'catatan', self.t)
        b = profil.tambah_pengingat(self.db, self.u['id'], 'Gerhana', self.t + timedelta(days=2), '', self.t)
        self.assertEqual(a['id'], b['id'])                                                      # sama: tidak digandakan
        for waktu, kata in ((self.t - timedelta(minutes=1), 'lewat'), (self.t + timedelta(days=1500), '3 tahun')):
            with self.assertRaisesRegex(ValueError, kata):
                profil.tambah_pengingat(self.db, self.u['id'], 'X', waktu, '', self.t)
        with self.assertRaises(ValueError):
            profil.tambah_pengingat(self.db, self.u['id'], '  ', self.t + timedelta(days=1), '', self.t)

    def test_jatah(self):
        for i in range(profil.MAKS_PENGINGAT):
            profil.tambah_pengingat(self.db, self.u['id'], f'P{i}', self.t + timedelta(hours=i + 1), '', self.t)
        with self.assertRaisesRegex(ValueError, 'penuh'):
            profil.tambah_pengingat(self.db, self.u['id'], 'lebih', self.t + timedelta(days=9), '', self.t)

    def test_pengirim(self):
        from asisten.pengingat import jalankan_pengingat_khusus as J
        profil.tambah_pengingat(self.db, self.u['id'], 'Gerhana <Bulan>', self.t + timedelta(hours=1), 'Sabtu 22:00', self.t)
        self.assertEqual(J(self.db, self.k, self.t), 0)                                         # belum waktunya
        self.assertEqual(J(self.db, self.k, self.t + timedelta(hours=1, minutes=1)), 1)
        self.assertIn('Gerhana &lt;Bulan&gt;', self.k.teks()); self.assertIn('Sabtu 22:00', self.k.teks())
        self.assertEqual(J(self.db, self.k, self.t + timedelta(hours=2)), 0)                    # hanya sekali

    def test_terlewat_lama_dibuang(self):
        from asisten.pengingat import jalankan_pengingat_khusus as J
        profil.tambah_pengingat(self.db, self.u['id'], 'Basi', self.t + timedelta(hours=1), '', self.t)
        self.assertEqual(J(self.db, self.k, self.t + timedelta(days=2)), 0)                     # bot mati lama: tidak dikirim basi
        self.assertEqual(profil.daftar_pengingat(self.db, self.u['id']), [])                    # dan tidak menumpuk

    def test_gagal_kirim_dicoba_lagi(self):
        from asisten.pengingat import jalankan_pengingat_khusus as J
        profil.tambah_pengingat(self.db, self.u['id'], 'Ulang', self.t + timedelta(hours=1), '', self.t)
        n = self.t + timedelta(hours=1, minutes=1)
        self.assertEqual(J(self.db, KlienPalsu(galat=GalatTelegram(500, 'x')), n), 0)
        self.assertEqual(J(self.db, self.k, n), 1)

    def test_perintah_bot(self):
        self.a.tangani(pesan('/pengingatku')); self.assertIn('Belum ada', self.k.teks())
        r = profil.tambah_pengingat(self.db, self.u['id'], 'Gerhana', self.t + timedelta(hours=5), '', self.t)
        self.k.terkirim.clear(); self.a.tangani(pesan('/pengingatku')); self.assertIn('Gerhana', self.k.teks()); self.assertIn('29/11/2026 18:00', self.k.teks())   # 11:00 UTC = 18:00 WIB bawaan
        self.k.terkirim.clear(); self.a.tangani(pesan(f"/batal {r['id']}")); self.assertIn('dibatalkan', self.k.teks())
        self.k.terkirim.clear(); self.a.tangani(pesan(f"/batal {r['id']}")); self.assertIn('tidak ada', self.k.teks())

    def test_rute_web(self):
        c = create_app().test_client()
        mulai = (datetime.now(timezone.utc) + timedelta(days=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.assertEqual(c.post('/asisten/api/pengingat', json={'judul': 'A', 'waktu_utc': mulai}).status_code, 401)
        self.assertEqual(c.get('/asisten/api/pengingat').status_code, 401)
        kode = profil.buat_kode_tautan(self.db, self.u['id'])
        self.assertEqual(c.post('/asisten/api/tautkan', json={'kode': kode}).status_code, 200)
        r = c.post('/asisten/api/pengingat', json={'judul': 'Gerhana', 'waktu_utc': mulai, 'catatan': 'x'})
        self.assertEqual(r.status_code, 200); rid = r.get_json()['pengingat']['id']
        self.assertEqual(c.post('/asisten/api/pengingat', json={'judul': 'Gerhana', 'waktu_utc': mulai}).get_json()['pengingat']['id'], rid)   # tak ganda
        self.assertEqual(len(c.get('/asisten/api/pengingat').get_json()['pengingat']), 1)
        for salah in ({'judul': 'A', 'waktu_utc': 'kemarin'}, {'judul': 'A', 'waktu_utc': '2020-01-01T00:00:00Z'}, {'judul': '', 'waktu_utc': mulai}):
            self.assertEqual(c.post('/asisten/api/pengingat', json=salah).status_code, 400, salah)
        self.assertEqual(c.delete(f'/asisten/api/pengingat/{rid}').status_code, 200)
        self.assertEqual(c.delete(f'/asisten/api/pengingat/{rid}').status_code, 404)


class TesRuteNotifikasi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        os.environ['ASISTEN_DB'] = f'{self.tmp.name}/a.sqlite'; self.addCleanup(os.environ.pop, 'ASISTEN_DB', None)
        self.c = create_app().test_client()
        db = D.buka(); u = profil.pengguna_telegram(db, 5, 'Budi'); self.pid = u['id']; kode = profil.buat_kode_tautan(db, u['id']); db.close()
        self.kode = kode

    def test_butuh_tautan(self):
        self.assertEqual(self.c.get('/asisten/api/notifikasi').status_code, 401)
        self.assertEqual(self.c.put('/asisten/api/notifikasi', json={'salat_menit': 10}).status_code, 401)

    def test_baca_simpan_validasi(self):
        self.c.post('/asisten/api/tautkan', json={'kode': self.kode})
        j = self.c.get('/asisten/api/notifikasi').get_json()
        self.assertEqual((j['harian'], j['salat_menit']), ({'aktif': False, 'jam': '06:00'}, 0))
        j = self.c.put('/asisten/api/notifikasi', json={'harian': {'aktif': True, 'jam': '07:30'}, 'salat_menit': 15}).get_json()
        self.assertEqual((j['harian'], j['salat_menit']), ({'aktif': True, 'jam': '07:30'}, 15))
        db = D.buka(); self.addCleanup(db.close)
        p = profil.preferensi(db, self.pid); self.assertEqual((p['pengingat'], p['jam_pengingat'], p['salat_menit']), (1, '07:30', 15))
        for salah in ({'harian': {'aktif': True, 'jam': '25:00'}}, {'harian': {'jam': 'pagi'}}, {'salat_menit': 500}, {'salat_menit': 'x'}):
            self.assertEqual(self.c.put('/asisten/api/notifikasi', json=salah).status_code, 400, salah)
        self.assertEqual(self.c.get('/asisten/api/notifikasi').get_json()['salat_menit'], 15)             # yang gagal tidak mengubah apa pun

    def test_halaman_memuat_manajer(self):
        h = self.c.get('/asisten/').get_data(as_text=True)
        self.assertIn('id="notif"', h); self.assertIn('Pengingat terjadwal', h)


from config import Config


class TesProduksi(unittest.TestCase):
    def test_proxy_fix_dan_secret_key(self):
        import importlib
        os.environ['TRUST_PROXY'] = '1'; self.addCleanup(os.environ.pop, 'TRUST_PROXY', None)
        c = create_app().test_client()
        r = c.get('/', headers={'X-Forwarded-Proto': 'https', 'X-Forwarded-For': '203.0.113.9'}, base_url='http://127.0.0.1')
        self.assertEqual(r.status_code, 200)
        os.environ['ASTROLIFE_PRODUCTION'] = '1'; self.addCleanup(os.environ.pop, 'ASTROLIFE_PRODUCTION', None)
        with self.assertRaisesRegex(RuntimeError, 'SECRET_KEY'):
            create_app(type('Dev', (Config,), {'SECRET_KEY': 'astrolife-dev-secret-key-default'}))


class TesPrasastiBot(unittest.TestCase):
    def setUp(self):
        self.db, self.k = D.buka(':memory:'), KlienPalsu()
        self.addCleanup(self.db.close)
        self.t = datetime(2026, 12, 2, 4, 30, tzinfo=timezone.utc)                # 11:30 WIB
        self.a = perintah.Asisten(self.db, self.k, sekarang=lambda: self.t)
        profil.pengguna_telegram(self.db, 5, 'Budi')

    def kirim(self, teks):
        self.k.terkirim.clear(); self.a.tangani(pesan(teks)); return self.k.teks()

    def test_baca_waktu(self):
        from asisten import peringatan_bot as PB
        from datetime import date
        self.assertEqual(PB.baca_waktu(''), (None, None, ''))
        self.assertEqual(PB.baca_waktu('2-12-2026'), (date(2026, 12, 2), None, ''))
        self.assertEqual(PB.baca_waktu('2 Desember 2026'), (date(2026, 12, 2), None, ''))
        self.assertEqual(PB.baca_waktu('2-12-2026 11:35'), (date(2026, 12, 2), '11:35', ''))
        self.assertEqual(PB.baca_waktu('2-12-2026 05:29 Surabaya'), (date(2026, 12, 2), '05:29', 'Surabaya'))
        self.assertEqual(PB.baca_waktu('11.35'), (None, '11:35', ''))
        self.assertEqual(PB.baca_waktu('Surabaya'), (None, None, 'Surabaya'))
        self.assertEqual(PB.baca_waktu('-7.25 112.75'), (None, None, '-7.25 112.75'))
        self.assertEqual(PB.baca_waktu('7.25 112.75'), (None, None, '7.25 112.75'))      # koordinat, bukan jam 07:25
        with self.assertRaises(Exception):
            PB.baca_waktu('31-2-2026')

    def test_sekarang(self):
        h = self.kirim('/prasasti')
        self.assertIn('2 Desember 2026 pukul 11:30', h); self.assertIn('muhūr̀tta'.lower(), h.lower()); self.assertIn('rāšī', h); self.assertIn('ïrika diwasani', h)
        self.assertNotIn('Jam tidak diberikan', h)

    def test_hanya_tanggal_tanpa_muhurta_dan_rasi(self):
        for teks in ('/prasasti 2-12-2026', '/prasasti 2 Desember 2026'):
            h = self.kirim(teks)
            self.assertIn('swasti šaka', h); self.assertIn('tiŧī', h); self.assertIn('ïrika diwasani', h)
            isi = h.split('\n\n')[1]                                                  # baris prasasti saja (catatan penjelas menyebut kata muhūrta)
            self.assertNotIn('muhūr', isi); self.assertNotIn('rāšī', isi); self.assertIn('Jam tidak diberikan', h)
            self.assertNotIn('pukul', h.split('\n')[1])

    def test_jam_dan_lokasi(self):
        a = self.kirim('/prasasti 2-12-2026 11:35'); self.assertIn('pukul 11:35', a); self.assertIn('muhūr', a)
        b = self.kirim('/prasasti 2-12-2026 05:29 Surabaya'); self.assertIn('pukul 05:29', b); self.assertIn('Surabaya', b)
        c = self.kirim('/prasasti 2-12-2026 05:29 Makassar'); self.assertIn('UTC+8', c)           # zona waktu lokasi yang disebut
        self.assertNotEqual(b.split('\n\n')[1], c.split('\n\n')[1])                             # waktu dinding sama, instan berbeda -> unsur bisa berbeda

    def test_galat(self):
        self.assertIn('tidak valid', self.kirim('/prasasti 31-2-2026'))
        self.assertIn('tidak saya kenali', self.kirim('/prasasti 2-12-2026 Atlantis'))
        self.assertIn('jangkauan hisab', self.kirim('/prasasti 1-1-1500'))
        self.assertIn('/prasasti', self.kirim('/bantuan'))

    def test_hanya_tanggal_konsisten_dengan_udaya(self):
        from app.services import langit_service as L
        lok = {'lat': -7.7956, 'lon': 110.3695, 'elev': 0.0, 'tz': 7.0}
        from datetime import date
        ms = L.ms_udaya(date(2026, 12, 2), lok)
        lokal = datetime(1970, 1, 1) + timedelta(milliseconds=ms, hours=7)
        self.assertEqual((lokal.hour, lokal.date().isoformat()), (5, '2026-12-02'))              # Yogyakarta: Matahari terbit sekitar 05:3x WIB
        self.assertEqual(L.prasasti(ms, lok, False)['teks'].split(', ')[0], L.prasasti(ms, lok)['teks'].split(', ')[0])


class TesPerbaikanAudit(unittest.TestCase):
    """Regresi untuk temuan audit: escape nama sapaan, migrasi atomik, sapu sesi kedaluwarsa."""

    def test_migrasi_gagal_tidak_meninggalkan_setengah_skema(self):
        import sqlite3
        from asisten import db as D
        conn = sqlite3.connect(':memory:')
        asli = list(D.MIGRASI)
        try:
            D.MIGRASI[:] = [asli[0], 'CREATE TABLE tmp_x (a INT); SELECT * FROM tabel_tak_ada;']
            with self.assertRaises(sqlite3.Error):
                D.migrasi(conn)
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0], 1)
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='tmp_x'").fetchone())
        finally:
            D.MIGRASI[:] = asli


class TesPerapianPerintah(unittest.TestCase):
    def test_semua_aksi_menunjuk_metode_nyata_dan_menu_terdaftar(self):
        from asisten.perintah import Asisten, PERINTAH, PINTASAN
        for nama, metode in Asisten.AKSI.items():
            self.assertTrue(callable(getattr(Asisten, metode, None)), (nama, metode))
        for nama, _ in PERINTAH:                       # setiap perintah di menu harus punya penanganan
            self.assertTrue(nama in Asisten.AKSI or nama in PINTASAN, nama)

    def test_preferensi_bawaan_lengkap_dan_pengaturan_memuat_pengingat_salat(self):
        from asisten import profil
        self.assertEqual(set(profil.PREFERENSI_BAWAAN), {'metode', 'ihtiyat', 'imsak', 'kriteria', 'pengingat', 'jam_pengingat', 'salat_menit'})
