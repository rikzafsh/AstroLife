"""Ejaan nama unsur jyotisa menurut persis-times-js (js/services/panchanga_service.js, objek PN; aksara Latin-Jawa Kuna dari daftar pemilik proyek).
Urutan = urutan baku. JS menyeragamkan nama menjadi huruf kecil saat dipakai; di aplikasi ini huruf pertama dikapitalkan lewat fungsi tampil_*."""

TITHI = ["Pꭉaŧama", "Dwitīyā", "Tꭉétỿa", "Catur̀ŧī", "Pañcamī", "Ṣaṣṭī", "Saptamī", "Äṣṭamī", "Nawamī", "Dašamī", "Ë́kādašī", "Dwādašī", "Tꭉayodašī", "Catur̀dašī", "Pañcadašī"]
NAKSATRA = ["äšwini", "ƀaraṇī", "kr̥t͟tikā", "rohiṇī", "mr̥gašīr̀ṣa", "ǟr̀dꭉā", "punar̀wasu", "puṣỿa", "ǟšléṣā", "maǥā", "pūr̀w͟wa⹝ꝑalguṇī", "üttara⹝ꝑalguṇī", "hasta", "citꭉā", "swāti", "wišāꝁā", "änurāđā", "jỿéṣŧ̣ā", "mūla", "pūr̀w͟wa⹝ǟṣāđ̣ā", "üttara⹝ǟṣāđ̣ā", "šꭉāwaṇa", "đaniṣŧ̣ā", "šataƀiṣā", "pūr̀w͟wa⹝ƀādꭉapada", "üttara⹝ƀādꭉapada", "réwatī"]
YOGA = ["Wiṣkamƀa", "Pꭉīti", "Ǟyuṣmāna", "Sꜷƀāgỿa", "Šoƀana", "Ätigaṇḍa", "Sukar̀m͟mā", "Đr̥ti", "Šūla", "Gaṇḍa", "Wr̥dđi", "Đꭉuwa", "Wỿāǥāta", "Har̀ṣaṇa", "Wajꭉa", "Sidđi", "Wỿatipāta", "Warīyas⸝", "Pariǥa", "Šiwa", "Sidđa", "Sāđỿa", "Šuƀa", "Šukla", "Bꭉahma", "Mahe̋ndꭉa", "Wꜽđr̥ti"]
KARANA_BERGERAK = ["Wawa", "Walawa", "Kolawa", "Tꜽŧila", "Garadi", "Waṇija", "Wiṣṭi"]
MASA = ["Cꜽtꭉa", "Wꜽšāꝁa", "Jỿéṣṭa", "Äsađa", "šꭉawaṇa", "ƀadꭉawāda", "Äsuji", "Kar̀t͟tika", "Mār̀g͟gašira", "Puṣā", "Māǥa", "ꝑalguṇa"]
RASI = ["meša", "wr̥ṣaƀa", "miŧuna", "kar̀k͟ka", "siṅha", "kanỿā", "tūla", "mr̥c⃬ꞓika", "đanuḥ", "makara", "kumƀa", "mīna"]
PAKSA = ["Šukla", "Kr̥ṣṇa"]
KARANA_TETAP = {1: "Kimtuǥna", 58: "Sakuni", 59: "Catuspada", 60: "Naga"}


def nama_karana(k: int) -> str:
    """Karana ke-k (1-60): 1 dan 58-60 tetap, 2-57 siklus tujuh karana bergerak."""
    return KARANA_TETAP.get(k) or KARANA_BERGERAK[(k - 2) % 7]


# Label unsur (ejaan label pada tab "Tiŧi & Pañcāṅga" di JS; "Saṅkꭉānti" untuk rasi Matahari menurut pemilik proyek)
LABEL = {'tithi': 'Tiŧi', 'paksa': 'Pakṣa', 'masa': 'Māsa', 'nakshatra': 'Nakṣatꭉa', 'yoga': 'Yoga', 'karana': 'Karaṇa', 'sankranti': 'Saṅkꭉānti',
         'wara': 'Wāra'}


def kapital(nama: str) -> str:
    """Huruf pertama kapital (sebagian nama di daftar sumber ditulis huruf kecil)."""
    return nama[:1].upper() + nama[1:]


def tithi(n: int) -> str:
    """Nama tithi ke-n (1-30); 15 nama berulang tiap paksa (15 dan 30 sama-sama Pañcadašī, seperti di JS)."""
    return kapital(TITHI[(n - 1) % 15])


def nakshatra(n: int) -> str:
    return kapital(NAKSATRA[(n - 1) % 27])


def yoga(n: int) -> str:
    return kapital(YOGA[(n - 1) % 27])


def karana(k: int) -> str:
    """Karana ke-k (1-60)."""
    return kapital(nama_karana(k))


def masa(n: int) -> str:
    """Bulan Saka ke-n (Caitra = 1)."""
    return kapital(MASA[(n - 1) % 12])


def rasi(n: int) -> str:
    """Rasi sidereal ke-n (Meša = 1)."""
    return kapital(RASI[(n - 1) % 12])


def paksa(tithi_no: int) -> str:
    """Šukla untuk tithi 1-15, Kr̥ṣṇa untuk 16-30."""
    return PAKSA[0 if tithi_no <= 15 else 1]


# Unsur wāra/pawukon, dewata, maṇḍala, muhūrta untuk 'prasasti' (disalin dari PN; JS menurunkannya jadi huruf kecil saat dipakai)
VARA = ["Raditỿa", "Soma", "äṅgara", "Buđa", "Wr̥haspati", "Šukꭉa", "Šanꜽšcara"]
SADWARA = ["Tuŋlꜽ", "Hariyaŋ", "Wurukuŋ", "Panir̀w͟wan⸝", "Wās⸝", "Mawulu"]
PANCAWARA = ["Ümanis⸝", "Pahiŋ", "Pon", "Wagꜽ", "Kaliww̭ͧan⸝"]
WUKU = ["Sinta", "Landĕp⸝", "Wukir⸝", "Kurantil⸝", "Tolu", "Gumbr̥ᵉ̆g", "Wariga", "Warigadỿan⸝", "Juluŋwaṅi", "Suṅsaŋ", "Duṅulan⸝", "Kuniṅan⸝", "Laṅkir⸝", "Maḍasiha", "Juluŋpujut⸝", "Pahaŋ", "Kuruwĕlut⸝", "Marakiḥ", "Tambir⸝", "Maḍaŋkuṅan⸝", "Mahatal⸝", "Wuyꜽ", "Manahil⸝", "Praŋbakat⸝", "Bala", "Wugu", "Wayaŋ", "Kulawu", "Ḍukut⸝", "Watugunuŋ"]
DEWATA = ["Äšwini", "Yama", "Ägnī", "Bꭉahmā", "Candꭉa", "Šiwa", "Ǟditỿa", "Br̥haspati", "Nāga", "Pitara", "Ƀagā", "Ǟr̀y⃭ỿamana", "Ǟditỿa", "Wiswakaṙmma", "Wayu", "Ïndrâgni", "Mitꭉa", "Ïndꭉa", "Nꜽr̥̈̄ti", "Jala", "Wišwadéwā", "Wiṣṇu", "Äṣṭawasu", "Warūṇa", "Äjꜽkapāda", "Ähir̀buđnỿa", "Pūṣā"]
MANDALA = ["Bāyabỿa", "Ǟgnéya", "Ǟgnéya", "Mahe̋ndꭉa", "Bāyabỿa", "Bāruṇỿa", "Bāyabỿa", "Ǟgnéya", "Bāruṇỿa", "Ǟgnéya", "Ǟgnéya", "Bāyabỿa", "Bāyabỿa", "Bāyabỿa", "Bāyabỿa", "Ǟgnéya", "Mahe̋ndꭉa", "Mahe̋ndꭉa", "Bāruṇỿa", "Bāruṇỿa", "Mahe̋ndꭉa", "Mahe̋ndꭉa", "Mahe̋ndꭉa", "Bāruṇỿa", "Mahe̋ndꭉa", "Bāruṇỿa", "Bāruṇỿa"]
MUHURTA = ["rꜷdꭉa", "šwéta", "mꜽtꭉa", "sāraƀaṭa", "sāwitꭉa", "wꜽrājỿa", "wišwāwasu", "äƀijit⸝", "rꜷhiṇa", "bala", "wijaya", "nꜽriti", "baruṇa", "somỿa", "bago"]
