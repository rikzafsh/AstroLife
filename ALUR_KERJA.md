# Alur Kerja Kode AstroLife

Dokumen ini menjelaskan bagaimana AstroLife bekerja dari dalam: siapa memanggil siapa, data apa yang mengalir, dan di mana
sebuah perilaku sebaiknya dicari. Dibaca berurutan, ia berfungsi sebagai peta; dibaca acak, setiap bagian cukup mandiri.

Catatan kejujuran: bagian bot Telegram diuji dengan klien tiruan, belum dengan server Telegram sungguhan; konfigurasi
deploy belum dijalankan di server nyata. Batas akurasi hisab ada di bagian 13.

---

## 1. Gambaran besar

AstroLife terdiri dari **dua proses** yang berbagi **satu basis data SQLite** dan **satu pustaka hitungan**.

```
┌──────────────────────────┐        ┌──────────────────────────────┐
│ Proses web (Flask)       │        │ Proses bot (long polling)     │
│ app/  → halaman + API    │        │ asisten/bot_telegram.py       │
│ catalog/ → katalog event │        │ pengingat tiap ≥ 60 detik     │
└───────────┬──────────────┘        └───────────────┬──────────────┘
            │ memakai                                │ memakai
            ▼                                        ▼
   ┌───────────────────────────────────────────────────────────┐
   │ Pustaka hitungan: app/persis (salat, kiblat, hilal),      │
   │ app/services (kalender, falak, langit, peringatan),       │
   │ app/bot (mesin tanya-jawab AstroBot)                      │
   └───────────────────────────────────────────────────────────┘
            │                                        │
            └──────────────► data/asisten.sqlite ◄───┘
```

Prinsip yang dipegang di seluruh kode:

1. **Satu sumber kebenaran untuk hitungan.** Web dan Telegram memanggil fungsi yang sama; tidak ada rumus ganda.
2. **Waktu internal = datetime *naif* dalam UTC.** Konversi ke waktu lokal hanya dilakukan di tepi (tampilan, masukan
   pengguna). Pembantunya ada di `app/services/waktu.py` (`utc_sekarang`, `epoch_ms`, `lokal_dari_ms`, `ms_dari_lokal`).
3. **Web tidak mengurus akun sendiri.** Identitas pengguna = akun Telegram; peramban hanya "ditautkan" ke sana (bagian 6).
4. **Galat satu pesan/satu pengingat tidak boleh menjatuhkan proses.**

## 2. Peta folder

| Folder / berkas | Peran |
|---|---|
| `run.py`, `config.py` | Titik masuk web dan konfigurasi (`.env`, `SECRET_KEY`). |
| `app/__init__.py` | Pabrik aplikasi `create_app()`: konfigurasi, ProxyFix, daftar blueprint. |
| `app/routes/` | Satu blueprint per halaman: `main`, `observation`, `catalog`, `calendar`, `islamic`, `bot`, `asisten`, `peringatan`. Tipis: validasi masukan lalu panggil layanan. |
| `app/services/` | Logika domain: `falak_service` (salat/kiblat), `calendar_service` + `astro_core` (kalender), `islamic_service`, `langit_service` (fase, gerhana, prasasti), `peringatan_service` (ulang tahun/kematian), `weather_service`, `planner_service`, `waktu`, `timezones`. |
| `app/persis/` | Port pustaka hisab *persis-times* (VSOP87D, nutasi, ΔT, bulan, salat, kiblat). Perilaku dipertahankan agar sama dengan versi JavaScript. |
| `app/bot/` | Mesin AstroBot (NLP berbasis aturan + pencarian artikel). Tidak tahu apa itu Flask atau Telegram. |
| `asisten/` | Bot Telegram: klien HTTP, dispatch perintah, basis data, pengingat. Tidak tahu apa itu Flask. |
| `catalog/` | Katalog event astronomi (`events.json`), keterlihatan, kelangkaan, dan pekerjaan latar pembuatnya. |
| `app/templates`, `app/static/js` | Tampilan Jinja + Tailwind; `prefs.js` (preferensi lokal), `ingatkan.js` (tombol "Ingatkan di Telegram"). |
| `deploy/`, `DEPLOY.md` | gunicorn + Caddy + systemd, cadangan SQLite. |
| `tests/` | `python -m unittest discover -s tests`. |

## 3. Alur permintaan web

1. Peramban meminta `GET /peringatan/` (misalnya). `create_app()` sudah mendaftarkan blueprint dengan prefiks URL
   (`/observation`, `/catalog`, `/calendar`, `/islamic`, `/bot`, `/asisten`, `/peringatan`; `main` di akar).
2. Fungsi rute merender templat Jinja yang mewarisi `base.html` (navbar, tema, pemuatan `prefs.js` dan `ingatkan.js`).
3. Halaman hanya berisi kerangka. Data diambil oleh JavaScript lewat endpoint `.../api/...` yang mengembalikan JSON.
4. Rute API memeriksa masukan (lat/lon, tanggal, dsb.), memanggil layanan, dan mengembalikan JSON. Masukan buruk
   menghasilkan galat 400 dengan pesan berbahasa Indonesia; layanan melempar `InputError` untuk itu.
5. Lokasi, metode salat, dan tema pengguna disimpan di `localStorage` lewat `AstroPrefs`, sehingga halaman-halaman
   berbagi pilihan tanpa akun.

Di belakang proksi (Caddy), `TRUST_PROXY=1` mengaktifkan `ProxyFix` agar alamat IP klien dan skema https terbaca benar.
Dengan `ASTROLIFE_PRODUCTION=1`, aplikasi menolak jalan bila `SECRET_KEY` masih nilai bawaan.

## 4. Mesin AstroBot (`app/bot/`)

Titik masuk: `mesin.jawab(pesan, context, slots, sekarang_utc)`. Dipakai oleh halaman `/bot` **dan** bot Telegram.

```
pesan ──► bersih/token (teks.py)
        ├─ sapaan / terima kasih / bantuan
        ├─ pertanyaan konsep?  ──► pengetahuan.basis() (pencarian artikel di data/knowledge_base)
        ├─ pesan lanjutan? ("kalau di Surabaya?", "besok?") ──► pakai `slots` percakapan sebelumnya
        └─ daftar intent operasional, dicoba berurutan; yang pertama cocok menang:
             banding salat → gerhana → fase berikut → tahun → jumlah hari → cuaca → observasi → weton →
             awal bulan → kiblat → salat → puasa → bulan → event → konversi tanggal → hari ini
        └─ tak ada yang cocok ──► retrieval cadangan
```

* **Intent** adalah fungsi yang mengembalikan `None` (bukan urusan saya) atau balasan `{status, reply, intent, slots,
  cards, links, sources, suggestions}` lewat `dasar.balas(...)`. Urutan intent penting: yang lebih spesifik harus
  mendahului yang umum (mis. "kapan Ayyamul Bidh berikutnya" ditangani `intent_puasa` sebelum `intent_hari_ini`).
* **`dasar.py`** mengumpulkan kosakata (nama bulan Masehi/Hijriah, hari, kriteria), pembaca tanggal relatif ("lusa"),
  dan pembaca konteks klien (lokasi, metode, kriteria).
* **`kota.cari_lokasi(teks)`** memetakan nama kota atau koordinat ke `(status, lokasi)`. Status `ok`/`koordinat` berarti
  berhasil; status lain berarti tidak dikenal atau ambigu (mis. "Sukadana").
* **Slots** adalah memori percakapan jangka pendek: lokasi, tanggal, jenis pertanyaan terakhir. Di web, slots dikirim
  bolak-balik oleh klien; di Telegram disimpan di tabel `percakapan` (bagian 7).

## 5. Bot Telegram (`asisten/`)

### 5.1 Loop utama (`bot_telegram.jalankan`)

1. Baca `TELEGRAM_BOT_TOKEN`, buka SQLite (`db.buka()` menjalankan migrasi), buat `KlienTelegram`, daftarkan menu perintah.
2. Ulangi selamanya:
   * `proses_satu_putaran`: ambil pembaruan dengan *long polling* (30 dtk) mulai dari `telegram_offset` (tersimpan di
     tabel `meta`), panggil `Asisten.tangani` untuk tiap pembaruan, lalu majukan offset. Pengecualian pada satu
     pesan dicatat dan **dilewati** agar tidak diulang tanpa akhir.
   * Bila ≥ 60 detik sejak pemeriksaan terakhir: jalankan tiga jenis pengingat (bagian 8).
   * `GalatTelegram` (jaringan/pembatasan): tidur dengan jeda eksponensial 1→60 detik, lalu lanjut.

### 5.2 Dispatch (`perintah.Asisten`)

`tangani(pembaruan)` bercabang:

* `callback_query` (tombol inline) → `_tombol`: jenis `tanya:` meneruskan ke mesin; `metode:`/`kriteria:` menyimpan preferensi.
* Pesan bukan di obrolan pribadi → diabaikan.
* Pesan berisi lokasi (pin) → `_terima_lokasi`.
* Teks diawali `/` → `_perintah(nama, arg)`: tabel `Asisten.AKSI` memetakan nama perintah ke metode; perintah pintasan (`/salat`, `/kalender`, `/puasa`, `/langit`) diubah
  menjadi kalimat lalu dikirim ke mesin; perintah lain punya metode sendiri (`/lokasi`, `/ultah`, `/wafat`,
  `/prasasti`, `/pengingat…`, `/tautkan`, `/hapusdata`, dst.). Daftar lengkap ada di konstanta `PERINTAH`.
* Teks biasa → `_tanya`: muat konteks (`profil.konteks_bot`) dan slots, panggil `mesin.jawab`, ubah hasil menjadi HTML
  Telegram lewat `render.py`, simpan slots baru, kirim.

Semua teks buatan pengguna (nama, lokasi) di-escape dengan `html.escape` sebelum masuk ke pesan HTML.

### 5.3 Contoh: `/prasasti 2-12-2026 05:29 Surabaya`

1. `_prasasti` memecah argumen lewat `PB.baca_waktu`: tanggal, jam opsional, sisa teks = lokasi.
2. Koordinat seperti "7.25 112.75" dikenali lebih dulu agar tidak terbaca sebagai jam.
3. Lokasi dicari lewat `cari_lokasi`; tanpa lokasi dipakai lokasi utama pengguna, lalu Jakarta.
4. `langit_service.prasasti(now_ms, lok, jam_diketahui)` menghitung penanggalan Jawa Kuno; bila hanya tanggal yang
   diberikan, `jam_diketahui=False` sehingga **muhūrta dan rāśi tidak dimunculkan**.

## 6. Menautkan peramban ke akun Telegram

```
Telegram: /tautkan ─► profil.buat_kode_tautan  → kode 6 digit, berlaku 10 menit, tabel kode_tautan
Web: /asisten/ ─ POST /api/tautkan {kode} ─► profil.tautkan_web
        ├─ kode dihapus (sekali pakai) → kedaluwarsa? → tolak
        ├─ sapu sesi kedaluwarsa (> 90 hari)
        └─ token acak 32 byte; hanya HASH-nya masuk tabel sesi_web
   respons memasang cookie `astrolife_sesi` (HttpOnly, SameSite=Lax, Secure bila https)
Permintaan berikutnya: rute membaca cookie → profil.pengguna_dari_token → pengguna atau None
```

Pembatasan tebakan: 8 percobaan per menit per IP, disimpan di memori proses (`_percobaan`; IP yang tenang dibuang
otomatis). Karena per-proses, dengan banyak worker gunicorn batas efektifnya dikali jumlah worker; kode 6 digit dengan
umur 10 menit tetap sulit ditebak, tetapi untuk deploy publik besar pertimbangkan penyimpanan bersama.

## 7. Basis data (`asisten/db.py`, `asisten/profil.py`)

SQLite, mode WAL, kunci asing aktif. Skema berevolusi lewat `MIGRASI = [SKEMA_V1 … SKEMA_V4]` dan `PRAGMA user_version`:

* Tiap migrasi dijalankan **dalam satu transaksi**: `BEGIN; skema; PRAGMA user_version=N; COMMIT;`. Bila gagal di
  tengah, dilakukan `rollback` sehingga skema tetap utuh di versi lama (ada tes regresi).
* Migrasi yang sudah dirilis **tidak boleh diubah**; perubahan = tambah `SKEMA_V5`.

| Tabel | Isi |
|---|---|
| `pengguna` | satu baris per obrolan Telegram (`telegram_chat_id`, nama, `aktif`). |
| `lokasi` | lokasi utama (indeks unik parsial: satu per pengguna) dan cadangan lain. |
| `preferensi` | metode salat, ihtiyat, imsak, kriteria; jam/aktif pengingat harian; menit pengingat salat. |
| `kode_tautan`, `sesi_web` | tautan peramban (bagian 6). |
| `percakapan` | slots terakhir per pengguna (kedaluwarsa singkat). |
| `meta` | pasangan kunci/nilai global, mis. `telegram_offset`. |
| `orang` | tanggal lahir/wafat tersimpan (nama, jenis, tanggal, jam opsional). |
| `pengingat_log`, `salat_log` | penanda "sudah dikirim" agar pengingat tidak ganda. |
| `pengingat_khusus` | pengingat satu kali yang dijadwalkan manual atau dari tombol web. |

`profil.py` adalah satu-satunya tempat SQL untuk data akun; modul lain memanggil fungsinya.

## 8. Tiga jenis pengingat (`asisten/pengingat.py`)

Semuanya dipanggil dari loop bot; semuanya menerima `sekarang` agar mudah diuji.

1. **Ringkasan harian** (`jalankan_pengingat`): untuk pengguna yang mengaktifkannya, pada jam pilihannya (waktu lokal
   lokasi utama) kirim peringatan yang jatuh di hari H, H-1, H-3, H-7. Kunci `(pengguna, tanggal lokal)` di
   `pengingat_log` menjamin **sekali per hari**.
2. **Pengingat salat** (`jalankan_pengingat_salat`): N menit sebelum salat wajib. Jadwal dihitung ulang per pengguna;
   kunci waktu salat (+ milidetik) di `salat_log` mencegah ganda.
3. **Pengingat khusus** (`jalankan_pengingat_khusus`): satu kali pada waktu tertentu. Gagal kirim → dicoba lagi pada
   putaran berikutnya; terlewat > 12 jam → dibuang; maksimum 100 aktif per pengguna; rentang waktu ≤ 3 tahun.

Bila Telegram melaporkan bot diblokir, pengguna ditandai `aktif = 0` dan tidak dikirimi lagi.
**Pengingat hanya berjalan selama proses bot hidup**; bila mati, pengingat khusus yang terlewat sampai 12 jam tetap
dikirim saat bot kembali, sisanya hilang.

## 9. Peringatan: ulang tahun dan kematian (`peringatan_service`, `asisten/peringatan_bot.py`)

* **Ulang tahun**: dihitung di kalender Masehi, Hijriah, Jawa (weton), dan Saka sesuai yang dipilih. Pergantian hari
  Hijriah dan Jawa terjadi saat magrib; bila jam lahir tidak diketahui, dipakai hari sipil.
* **Kematian**: peringatan Indonesia (3, 7, 40, 100 hari, Mendak Pisan, Mendak Pindo, 1000 hari) dengan hitungan
  inklusif (hari wafat = hari ke-1). Kriteria Jawa Kuno memakai udaya. Hanya per hari sipil.
* Web (`/peringatan`) memuat daftar dari akun tertaut (bagian 6) atau dari entri lokal; bot memakai tabel `orang`.
  `peringatan_bot.kejadian(...)` menyusun kejadian terdekat, `teks_daftar`/`teks_kejadian` memformat pesannya.

## 10. Tombol "Ingatkan di Telegram" (`static/js/ingatkan.js`)

Elemen HTML cukup membawa atribut `data-ing-*` (judul, waktu UTC, jenis `waktu | salat | puasa`). `AstroIngatkan.pasangSemua()`
mengubahnya menjadi tombol. Klik tombol:

1. bila peramban belum tertaut → arahkan ke `/asisten/` untuk memasukkan kode;
2. bila tertaut → tampilkan pemilih waktu (`pilihanWaktu`, `pilihanTanggal`, `pilihanSalat`, `pilihanPuasa`);
3. `POST /asisten/api/pengingat` → `profil.tambah_pengingat` (validasi masa depan, rentang, batas jumlah).

Tombol memakai `preventDefault` agar aman diletakkan di dalam `<a>`. Halaman `/asisten/` adalah manajer: pengaturan
harian/salat (`/api/notifikasi`), daftar pengingat terjadwal (`/api/pengingat`), dan tanggal tersimpan (`/api/orang`).

## 11. Katalog event (`catalog/`)

* `generate` + `job_runner` membuat `data/catalog/events.json` (gerhana, konjungsi, hujan meteor, dst.) sebagai pekerjaan
  latar; `jobs.py` mengelola `status.json` (progres, deteksi macet 600 dtk) dan log.
* `service.py` memuat katalog, menghitung **keterlihatan** (`visibility.py`: ketinggian, cahaya Bulan, awan dari
  `weather_service`) dan **kelangkaan** (`rarity.py`) per lokasi dengan cache.
* Halaman `/observation` memakai layanan yang sama untuk kelayakan dan rencana pengamatan (`planner_service`).

## 12. Pengujian dan deploy

* **Tes:** `python -m unittest discover -s tests` (278 tes, 4 dilewati saat ini). Jaringan dipalsukan lewat
  `tests/helpers.py` (`net`, `payload`); waktu dibekukan dengan `mock.patch.object(modul, 'utc_sekarang', fake_now(t))`.
  Bot diuji dengan klien Telegram tiruan.
* **Deploy:** lihat `DEPLOY.md`. Web = gunicorn di belakang Caddy; bot = unit systemd terpisah; cadangan harian
  `sqlite3 .backup` lewat `deploy/cadangkan.sh`. Alternatif tanpa VPS: jalankan di komputer sendiri + Cloudflare Quick Tunnel.

## 13. Batas akurasi dan hal yang belum teruji

* Bot belum diuji terhadap server Telegram sungguhan.
* Tithi di sisi Python memakai mesin lebih sederhana daripada versi JS: selisih beberapa menit di dekat batas tithi.
* Muhurta belum dibandingkan dengan implementasi JS.
* Tata letak navbar/HP hanya diuji di peramban sandbox; halaman selain Peringatan, Katalog, dan `/asisten/` belum diuji
  dalam kondisi tertaut di peramban.
* Konfigurasi deploy belum dijalankan di server nyata.
* Pembatas percobaan kode tautan bersifat per-proses.

## 14. Panduan singkat "di mana saya mengubah…?"

| Ingin mengubah | Buka |
|---|---|
| Kata/pola yang dipahami AstroBot | `app/bot/intent_*.py`, kosakata di `app/bot/dasar.py` |
| Urutan prioritas intent | `app/bot/mesin.py` (`_urutan_intent`) |
| Perintah Telegram baru | `asisten/perintah.py` (tambah ke `PERINTAH` + metode `_nama`) |
| Tabel/kolom baru | `asisten/db.py` (tambah `SKEMA_V5`, jangan ubah yang lama) + fungsi di `asisten/profil.py` |
| Jenis pengingat baru | `asisten/pengingat.py` + panggilan di `bot_telegram.jalankan` |
| Teks peringatan | `app/services/peringatan_service.py`, `asisten/peringatan_bot.py` |
| Rumus salat/kiblat/hilal | `app/persis/` (jaga paritas dengan versi JS; jalankan `tests/test_persis*.py`) |
| Tampilan/tema | `app/templates/`, `app/static/js/tailwind-config.js` |
