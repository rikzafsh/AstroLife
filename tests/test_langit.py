"""Langit hari ini: waktu salat sekarang + hitung mundur, dan prasasti Jawa Kuno (acuan: persis-times-js)."""
import unittest
from datetime import datetime

from app import create_app
from app.services import falak_service as F
from app.services import langit_service as L

SBY = {'lat': -7.25, 'lon': 112.75, 'elev': 0, 'tz': 7.0}


def ms_lokal(y, m, d, h):
    """Epoch ms untuk jam lokal WIB h (desimal)."""
    return int((datetime(y, m, d) - datetime(1970, 1, 1)).total_seconds() * 1000 + (h - 7) * 3600e3)


class TesPrasasti(unittest.TestCase):
    # nilai dari persis-times-js (Panchanga.masa/sakaYear/pawukon/lagna) pada waktu yang sama, Surabaya
    JS = [((2026, 11, 28, 10.5), '1947', 'kar̀t͟tika māsa', 'kurantil⸝', 'makara rāšī'),
          ((2026, 11, 28, 22), '1947', 'kar̀t͟tika māsa', 'kurantil⸝', 'kar̀k͟ka rāšī'),
          ((2027, 3, 15, 5), '1947', 'ꝑalguṇa māsa', 'maḍaŋkuṅan⸝', 'kumƀa rāšī'),
          ((2026, 6, 10, 18.25), '1947', 'adhika jỿéṣṭa māsa', 'suṅsaŋ', 'đanuḥ rāšī'),
          ((2026, 1, 20, 13), '1946', 'māǥa māsa', 'maḍaŋkuṅan⸝', 'meša rāšī')]

    def test_sama_dengan_js(self):
        for waktu, saka, masa, wuku, lagna in self.JS:
            b = L.prasasti(ms_lokal(*waktu), SBY)['teks'].split(', ')
            self.assertEqual((b[0], b[1], b[8], b[-2]), ('swasti šaka war̀ṣâtīta ' + saka, masa, wuku, lagna), waktu)

    def test_urutan_frasa_seperti_prasasti(self):
        b = L.prasasti(ms_lokal(2026, 11, 28, 10.5), SBY)['teks'].split(', ')
        self.assertEqual(len(b), 17)
        self.assertEqual((b[2], b[3], b[4:7], b[7]), ('tiŧī pañcamī', 'kr̥ṣṇa pakṣa', ['panir̀w͟wan⸝', 'wagꜽ', 'šanꜽšcara'], 'wāra'))
        self.assertEqual(b[-1], 'ïrika diwasani')
        self.assertTrue(all(x.endswith(s) for x, s in zip(b[9:15], (' nakṣatꭉa', ' déwatā', ' maṇḍala', ' yoga', ' karaṇa', ' muhūr̀tta'))))

    def test_wara_berganti_saat_terbit(self):
        sebelum = L.prasasti(ms_lokal(2026, 11, 28, 3), SBY)['teks'].split(', ')
        sesudah = L.prasasti(ms_lokal(2026, 11, 28, 7), SBY)['teks'].split(', ')
        self.assertEqual(sebelum[6], 'šukꭉa')          # Jumat sampai terbit
        self.assertEqual(sesudah[6], 'šanꜽšcara')       # Sabtu


class TesSalatSekarang(unittest.TestCase):
    def cek(self, h):
        return L.salat_sekarang(ms_lokal(2026, 11, 28, h), SBY, F.parse_metode(None))

    def test_zuhur_dan_hitung_mundur(self):
        r = self.cek(12.5)
        self.assertEqual((r['sekarang']['nama'], r['berikut']['nama']), ('Zuhur', 'Asar'))
        self.assertGreater(r['berikut']['ms'], ms_lokal(2026, 11, 28, 12.5))

    def test_malam_hingga_subuh_besok(self):
        r = self.cek(23)
        self.assertEqual((r['sekarang']['nama'], r['berikut']['nama']), ('Isya', 'Subuh'))
        self.assertGreater(r['berikut']['ms'], ms_lokal(2026, 11, 29, 3))

    def test_dini_hari_masih_isya(self):
        self.assertEqual(self.cek(2)['sekarang']['nama'], 'Isya')

    def test_antara_syuruk_dan_zuhur(self):
        self.assertEqual(self.cek(10)['sekarang']['nama'], 'Duha')


class TesRuteLangit(unittest.TestCase):
    def test_api(self):
        c = create_app().test_client()
        j = c.get('/api/langit-sekarang?lat=-7.25&lon=112.75').get_json()
        self.assertEqual(j['status'], 'success')
        self.assertGreater(j['salat']['berikut']['ms'], j['now_ms'])
        self.assertTrue(j['prasasti']['teks'].startswith('swasti šaka'))
        self.assertEqual(c.get('/api/langit-sekarang?method=tidakada').status_code, 400)

    def test_beranda_memuat_kartu(self):
        h = create_app().test_client().get('/').get_data(as_text=True)
        self.assertIn('id="salat-hitung"', h)
        self.assertIn('id="prasasti"', h)


if __name__ == '__main__':
    unittest.main()
