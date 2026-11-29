"""Ejaan Latin-Jawa berdiakritik untuk teks peringatan (kematian): hari, pasaran, bulan Jawa, dan label.

Bentuk yang tidak tercantum dalam contoh pengguna (Kĕmis, Sapar, Mulud, Bakdå Mulud, Jumadilawal, Jumadilakir, Ruwaḥ, Påså, Bĕsar)
adalah usulan mengikuti pola yang sama dan dapat diganti di sini tanpa menyentuh logika."""

HARI = {'Minggu': 'Ṅahad', 'Senin': 'Sĕnèn', 'Selasa': 'Slåså', 'Rabu': 'Ṛĕbo', 'Kamis': 'Kĕmis', 'Jumat': 'Jumuwaḥ', 'Sabtu': 'Sĕtu'}
PASARAN = {'Legi': 'Ḷĕgi', 'Pahing': 'Pahiᶇ', 'Pon': 'Pon', 'Wage': 'Wagé', 'Kliwon': 'Kliwon'}
BULAN = ['surå', 'sapar', 'mulud', 'bakdå mulud', 'jumadilawal', 'jumadilakir', 'ṛĕjĕb', 'ruwaḥ', 'påså', 'sawal', 'dulkaṅidaḥ', 'bĕsar']

JUDUL = '🗓 Mumulé Kaᶇ Sumaré'
PENANDA = '🥀'
PEMISAH = '꧇'
LABEL_MASEHI, LABEL_JAWA = 'Masèhi', 'Jåwå'


def weton(hari: str, pasaran: str) -> str:
    """('Senin', 'Pahing') -> 'Sĕnèn Pahiᶇ'."""
    return f'{HARI[hari]} {PASARAN[pasaran]}'


def tanggal_jawa(tgl: int, bulan_no: int, tahun: int) -> str:
    """(5, 10, 1933) -> '5 sawal 1933'."""
    return f'{tgl} {BULAN[bulan_no - 1]} {tahun}'
