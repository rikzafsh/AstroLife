/* Tombol "Ingatkan di Telegram": menjadwalkan pesan satu kali lewat bot (butuh peramban yang sudah ditautkan, lihat /asisten/).
 *
 *   AstroIngatkan.tombol({judul, catatan, pilihan: [{label, utcMs}], kelas})  -> elemen siap dipasang
 *   AstroIngatkan.pilihanWaktu(utcMs)            -> pilihan relatif terhadap satu saat (event astronomi)
 *   AstroIngatkan.pilihanTanggal(iso, tz, jam)   -> pilihan pagi hari-H, H-1, H-7 untuk satu tanggal (ulang tahun, peringatan)
 */
(function () {
    const API = '/asisten/api/pengingat';
    const MNT = 60000, JAM = 3600000, HARI = 86400000;
    const fmt = (ms, tz) => { const d = new Date(ms + tz * JAM); const p = (n) => String(n).padStart(2, '0'); return `${p(d.getUTCDate())}/${p(d.getUTCMonth() + 1)} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`; };

    function pilihanWaktu(utcMs) {
        return [['Saat kejadian', 0], ['30 menit sebelumnya', 30 * MNT], ['1 jam sebelumnya', JAM], ['1 hari sebelumnya', HARI]].map(([label, d]) => ({label, utcMs: utcMs - d}));
    }
    function pilihanTanggal(iso, tz, jam = 6) {
        const [y, m, d] = iso.split('-').map(Number), pagi = Date.UTC(y, m - 1, d, jam) - tz * JAM;
        return [['Pagi hari itu', 0], ['Pagi sehari sebelumnya', HARI], ['Pagi seminggu sebelumnya', 7 * HARI]].map(([label, k]) => ({label: `${label} (${String(jam).padStart(2, '0')}:00)`, utcMs: pagi - k}));
    }

    // pilihan khusus: waktu salat (menit sebelum), puasa (malam sebelumnya, sahur, pagi sebelumnya)
    function pilihanSalat(utcMs) {
        return [['Saat waktu masuk', 0], ['5 menit sebelumnya', 5 * MNT], ['10 menit sebelumnya', 10 * MNT], ['15 menit sebelumnya', 15 * MNT], ['30 menit sebelumnya', 30 * MNT]].map(([label, d]) => ({label, utcMs: utcMs - d}));
    }
    function pilihanPuasa(iso, tz) {
        const [y, m, d] = iso.split('-').map(Number), awal = Date.UTC(y, m - 1, d) - tz * JAM;
        return [['Malam sebelumnya (20:00)', -4 * JAM], ['Waktu sahur (03:00)', 3 * JAM], ['Pagi sehari sebelumnya (06:00)', -18 * JAM]].map(([label, k]) => ({label, utcMs: awal + k}));
    }
    // "YYYY-MM-DD HH:MM[:SS]" atau "YYYY-MM-DDTHH:MM" (waktu lokal) -> epoch ms UTC; "DD-MM-YYYY" diterima juga
    function lokalKeUtc(str, tz) {
        let m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(str);
        if (!m) { const k = /^(\d{2})-(\d{2})-(\d{4})[ T](\d{2}):(\d{2})/.exec(str); if (!k) return NaN; m = [k[0], k[3], k[2], k[1], k[4], k[5]]; }
        return Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]) - tz * JAM;
    }

    function tombol({judul, catatan = '', pilihan, tz = 7, kelas = '', ringkas = false}) {
        const akar = document.createElement('span'); akar.style.cssText = 'position:relative;display:inline-block';
        const b = document.createElement('button'); b.type = 'button'; b.className = kelas; b.textContent = ringkas ? '🔔' : '🔔 Ingatkan di Telegram'; b.title = 'Ingatkan di Telegram'; b.setAttribute('aria-label', 'Ingatkan di Telegram: ' + judul);
        b.setAttribute('aria-haspopup', 'menu'); b.setAttribute('aria-expanded', 'false');
        const info = document.createElement('span'); info.setAttribute('role', 'status'); info.style.cssText = 'margin-left:8px;font-size:12px;opacity:.8';
        const menu = document.createElement('div'); menu.setAttribute('role', 'menu'); menu.hidden = true;
        menu.style.cssText = 'position:absolute;z-index:30;left:0;top:calc(100% + 4px);min-width:15rem;padding:4px;border-radius:12px;box-shadow:0 8px 24px rgba(0,0,0,.25);'
            + 'background:var(--surface-solid,#fff);color:var(--text,#111);border:1px solid var(--line-strong,rgba(100,116,139,.4))';
        const tutup = () => { menu.hidden = true; b.setAttribute('aria-expanded', 'false'); };
        const sekarang = Date.now();
        for (const p of pilihan) {
            const o = document.createElement('button'); o.type = 'button'; o.setAttribute('role', 'menuitem');
            o.style.cssText = 'display:block;width:100%;text-align:left;padding:7px 10px;border-radius:8px;font-size:13px;background:transparent;color:inherit;border:0;cursor:pointer';
            const lewat = p.utcMs <= sekarang + MNT;
            o.textContent = `${p.label} - ${fmt(p.utcMs, tz)}${lewat ? ' (sudah lewat)' : ''}`; o.disabled = lewat; if (lewat) o.style.opacity = '.45';
            o.addEventListener('mouseenter', () => { if (!lewat) o.style.background = 'rgba(100,116,139,.18)'; }); o.addEventListener('mouseleave', () => { o.style.background = 'transparent'; });
            o.addEventListener('click', async (ev) => {
                ev.stopPropagation(); ev.preventDefault(); tutup(); info.textContent = 'Menjadwalkan...';
                try {
                    const r = await fetch(API, {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'},
                                                body: JSON.stringify({judul, catatan, waktu_utc: new Date(p.utcMs).toISOString()})});
                    const j = await r.json();
                    if (r.status === 401) { info.replaceChildren('Tautkan dulu: ', Object.assign(document.createElement('a'), {href: '/asisten/', textContent: 'AstroBot di Telegram', style: 'text-decoration:underline'})); return; }
                    info.textContent = r.ok ? `Terjadwal ✓ ${fmt(p.utcMs, tz)}` : (j.message || 'Gagal menjadwalkan.');
                } catch (e) { info.textContent = 'Tidak dapat menghubungi server.'; }
            });
            menu.append(o);
        }
        b.addEventListener('click', (ev) => { ev.stopPropagation(); ev.preventDefault(); const buka = menu.hidden; menu.hidden = !buka; b.setAttribute('aria-expanded', buka); });
        document.addEventListener('click', tutup);
        document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') tutup(); });
        akar.append(b, menu, info);
        return akar;
    }
    // Untuk halaman yang merender HTML sebagai teks: tulis <span data-ing-judul data-ing-lokal data-ing-tz data-ing-jenis data-ing-cat>, lalu panggil pasangSemua(akar).
    // jenis: waktu (bawaan) | salat | puasa (data-ing-lokal = YYYY-MM-DD)
    function pasangSemua(akar) {
        (akar || document).querySelectorAll('[data-ing-judul]:not([data-ing-siap])').forEach((e) => {
            e.dataset.ingSiap = '1';
            const tz = Number(e.dataset.ingTz || 7), jenis = e.dataset.ingJenis || 'waktu', lokal = e.dataset.ingLokal;
            let pilihan;
            if (jenis === 'puasa') pilihan = pilihanPuasa(lokal, tz);
            else { const ms = lokalKeUtc(lokal, tz); if (!Number.isFinite(ms)) return; pilihan = jenis === 'salat' ? pilihanSalat(ms) : pilihanWaktu(ms); }
            e.append(tombol({judul: e.dataset.ingJudul, catatan: e.dataset.ingCat || '', pilihan, tz, kelas: e.dataset.ingKelas || 'ui-btn ui-btn-sm', ringkas: e.dataset.ingRingkas === '1'}));
        });
    }
    window.AstroIngatkan = {tombol, pilihanWaktu, pilihanTanggal, pilihanSalat, pilihanPuasa, lokalKeUtc, pasangSemua};
})();
