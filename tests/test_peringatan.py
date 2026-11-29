"""Menu Peringatan: ulang tahun (Masehi, Hijriah, Jawa, weton, wuku, Jawa Kuno) dan hari peringatan kematian."""
import unittest
from datetime import date

from app import create_app
from app.persis import kalender as pk
from app.services import astro_core as ac
from app.services import falak_service as F
from app.services import jyotisa_cari as JC
from app.services import peringatan_service as PS

SBY = {'lat': -7.25, 'lon': 112.75, 'elev': 5.0, 'tz': 7.0}
DARI = date(2026, 11, 29)

# keluaran untuk wafat 1 Januari 2001 (tanggal & hari identik dengan contoh awal pengguna; hanya ejaan/label yang disederhanakan)
CONTOH_KEMATIAN = """🗓 Peringatan Kematian

🥀 Wafat - Senin Pahing
`Masehi : 1 Januari 2001`
`Jawa : 5 Sawal 1933`

3 hari - Rabu Wage
`Masehi : 3 Januari 2001`
`Jawa : 7 Sawal 1933`

7 hari - Minggu Pon
`Masehi : 7 Januari 2001`
`Jawa : 11 Sawal 1933`

40 hari - Jumat Legi
`Masehi : 9 Februari 2001`
`Jawa : 15 Sela 1933`

100 hari - Selasa Legi
`Masehi : 10 April 2001`
`Jawa : 16 Sura 1934`

Mendak Pisan - Jumat Legi
`Masehi : 21 Desember 2001`
`Jawa : 5 Sawal 1934`

Mendak Pindo - Selasa Kliwon
`Masehi : 10 Desember 2002`
`Jawa : 5 Sawal 1935`

1000 hari - Sabtu Legi
`Masehi : 27 September 2003`
`Jawa : 30 Rejeb 1936`"""


class TesKematian(unittest.TestCase):
    def test_teks_salin(self):
        self.assertEqual(PS.kematian(date(2001, 1, 1))['teks'], CONTOH_KEMATIAN)

    def test_hitungan_inklusif_dan_mendak_tanggal_jawa_sama(self):
        b = {x['label']: x for x in PS.kematian(date(2001, 1, 1))['butir']}
        self.assertEqual((b['3 hari']['iso'], b['40 hari']['iso'], b['1000 hari']['iso']), ('2001-01-03', '2001-02-09', '2003-09-27'))
        self.assertEqual(b['Mendak Pisan']['jawa'].split()[:2], b['Wafat']['jawa'].split()[:2])

    def test_tahun_di_luar_jangkauan(self):
        with self.assertRaises(F.InputError):
            PS.kematian(date(1500, 1, 1))


class TesKonversiJawa(unittest.TestCase):
    def test_kebalikan_konsisten_dengan_jd_ke_jawa(self):
        """jawa_ke_jd (port JS) selisih 1 hari sejak 1 Sura 1962; jawa_ke_cjdn harus selalu kembali ke hari semula."""
        for cj in range(ac.to_jdn(1950, 1, 1), ac.to_jdn(2060, 1, 1)):
            j = pk.jd_ke_jawa(cj - 0.5)
            self.assertEqual(pk.jawa_ke_cjdn(j['tanggal'], j['bulan'], j['tahun']), cj)

    def test_lab_kalender_jawa_ke_masehi_1962(self):
        out = F.konversi('jawa', 1962, 1, 1)
        self.assertEqual((out['jawa']['tanggal'], out['jawa']['tahun']), (1, 1962))


class TesUlangTahun(unittest.TestCase):
    def hitung(self, d=date(1999, 2, 5), jam='18:30', **kw):
        return PS.ulang_tahun(d, jam, SBY, dari=DARI, **kw)

    def grup(self, hasil, kunci):
        return next(g for g in hasil['grup'] if g['kalender'] == kunci)['daftar']

    def test_magrib_menggeser_hari_hijriah_jawa_dan_weton(self):
        malam, siang = self.hitung(jam='18:30')['lahir'], self.hitung(jam='10:00')['lahir']
        self.assertTrue(malam['setelah_magrib']); self.assertFalse(siang['setelah_magrib'])
        self.assertEqual(siang['hijriah']['teks'], '18 Syawal 1419 H')
        self.assertEqual(malam['hijriah']['teks'], '19 Syawal 1419 H')
        self.assertEqual((siang['jawa']['weton'], malam['jawa']['weton']), ('Jumat Legi', 'Sabtu Pahing'))
        self.assertEqual(malam['masehi']['teks'], siang['masehi']['teks'])                 # tanggal Masehi tidak berubah

    def test_semua_butir_pada_atau_setelah_tanggal_dari(self):
        for g in self.hitung()['grup']:
            self.assertTrue(g['daftar'], g['kalender'])
            self.assertTrue(all(b['iso'] >= DARI.isoformat() for b in g['daftar']), g['kalender'])

    def test_masehi_29_februari_pada_tahun_biasa(self):
        d = self.grup(self.hitung(date(2000, 2, 29), '10:00', kalender=['masehi']), 'masehi')
        self.assertEqual([b['iso'] for b in d], ['2027-02-28', '2028-02-29', '2029-02-28'])

    def test_weton_35_hari_dan_wuku_210_hari_dengan_hari_pasaran_sama(self):
        h = self.hitung()
        lahir_weton = h['lahir']['jawa']['weton']
        for kunci, selang in (('weton', 35), ('wuku', 210)):
            d = self.grup(h, kunci)
            self.assertTrue(all(f"{b['hari']} {b['pasaran']}" == lahir_weton for b in d))
            self.assertTrue(all((date.fromisoformat(b2['iso']) - date.fromisoformat(b1['iso'])).days == selang for b1, b2 in zip(d, d[1:])))
        self.assertTrue(all(b['kalender'].endswith('AJ') for b in self.grup(h, 'wuku')))

    def test_malam_dicantumkan_hanya_bila_lahir_setelah_magrib(self):
        self.assertTrue(all(b['malam'] for b in self.grup(self.hitung(jam='18:30'), 'hijriah')))
        self.assertFalse(any(b['malam'] for b in self.grup(self.hitung(jam='10:00'), 'hijriah')))

    def test_hijriah_mengikuti_kriteria(self):
        a = self.hitung(kalender=['hijriah'], kriteria='aritmetis')['grup'][0]
        m = self.hitung(kalender=['hijriah'], kriteria='mabims')['grup'][0]
        self.assertIn('aritmetis', a['judul']); self.assertIn('MABIMS', m['judul'])
        self.assertEqual(len(m['daftar']), 3)

    def test_filter_kalender(self):
        self.assertEqual([g['kalender'] for g in self.hitung(kalender=['weton', 'jawa'])['grup']], ['jawa', 'weton'])

    def test_jawa_kuno_tithi_dan_masa_sama(self):
        """Tiap kemunculan: tithi yang sama berlaku saat Matahari terbit pada tanggal itu (kecuali tithi ksaya)."""
        masa, tithi = 10, 20                                                                  # Māǥa, kṛṣṇa pañcamī (tithi ke-20)
        hasil = JC.kemunculan_tithi(masa, tithi, 2461000.5, SBY, 4)
        self.assertEqual(len(hasil), 4)
        for k in hasil:
            if k['hari_udaya']:
                sr = JC.terbit_terbenam(k['tanggal'], SBY)[0]
                self.assertEqual(JC.nomor_tithi(sr), tithi)
                self.assertEqual(JC.masa_lunar(sr)[0], masa)
        self.assertEqual([k['tanggal'].year for k in hasil], sorted({k['tanggal'].year for k in hasil}))   # satu per tahun, berurutan

    def test_jawa_kuno_butir_memuat_tahun_saka_bertambah(self):
        d = self.grup(self.hitung(kalender=['jawakuno']), 'jawakuno')
        self.assertEqual([b['ke'] for b in d], [28, 29, 30])
        self.assertTrue(all(b['kalender'].startswith('5k Māǥa') for b in d))
        self.assertTrue(all(b['berlaku'] for b in d))

    def test_input_tidak_valid(self):
        for kw in ({'jam': '25:00'}, {'kriteria': 'ngawur'}, {'jumlah_tahun': 0}, {'kalender': []}):
            with self.assertRaises(F.InputError, msg=kw):
                self.hitung(**{'jam': '10:00', **kw})
        with self.assertRaises(F.InputError):
            self.hitung(date(1500, 1, 1))

    def test_jam_kosong_dianggap_siang(self):
        m = self.hitung(jam=None)['lahir']['masehi']
        self.assertTrue(m['jam_diasumsikan']); self.assertIsNone(m['jam'])


class TesRutePeringatan(unittest.TestCase):
    def setUp(self):
        self.c = create_app().test_client()

    def test_halaman_dan_menu(self):
        h = self.c.get('/peringatan/').get_data(as_text=True)
        self.assertIn('Ulang Tahun &amp; Kematian', h)
        self.assertIn('href="/peringatan/"', h)

    def test_api_ulang_tahun(self):
        j = self.c.get('/peringatan/api/ulang-tahun?tanggal=1999-02-05&jam=18:30&lat=-7.25&lon=112.75&tz=7&dari=2026-11-29').get_json()
        self.assertEqual((j['status'], [g['kalender'] for g in j['grup']]), ('success', list(PS.SEMUA_KALENDER)))
        self.assertTrue(j['lahir']['setelah_magrib'])

    def test_api_kematian(self):
        self.assertEqual(self.c.get('/peringatan/api/kematian?tanggal=2001-01-01').get_json()['teks'], CONTOH_KEMATIAN)

    def test_api_galat(self):
        for url in ('/peringatan/api/ulang-tahun', '/peringatan/api/ulang-tahun?tanggal=1999-02-05&jam=99:99', '/peringatan/api/kematian?tanggal=abc'):
            self.assertEqual(self.c.get(url).status_code, 400, url)


if __name__ == '__main__':
    unittest.main()
