"""Ubah balasan AstroBot (dict dari app.bot.jawab) menjadi pesan Telegram: HTML terbatas, tabel monospasi, tombol saran.

Murni (tanpa jaringan) sehingga mudah diuji. Telegram menolak pesan > 4096 karakter, jadi teks dipecah per paragraf."""
import html
import re

BATAS_PESAN = 4000                      # sisakan ruang dari 4096
BATAS_CALLBACK = 64                     # batas byte callback_data Telegram


def _tebal_miring(s: str) -> str:
    s = re.sub(r'\*\*([^*]+)\*\*', r'<b>\1</b>', s)
    return re.sub(r'(?<![\w*])\*([^*\s][^*]*)\*(?![\w*])', r'<i>\1</i>', s)


def markdown_ke_html(teks: str, base_url: str | None = None) -> str:
    """**tebal**, *miring*, dan [teks](/jalur-internal). Tautan internal dijadikan URL penuh bila base_url ada, selain itu cukup teksnya."""
    s = html.escape(teks, quote=False)
    def tautan(m):
        if base_url:
            return f'<a href="{html.escape(base_url.rstrip("/") + m.group(2), quote=True)}">{m.group(1)}</a>'
        return m.group(1)
    s = re.sub(r'\[([^\]]+)\]\((/[^)\s]*)\)', tautan, s)
    return _tebal_miring(s)


def tabel_ke_html(kartu: dict) -> str:
    """Kartu tabel -> judul tebal + <pre> berkolom rata kiri."""
    kolom, baris = [str(k) for k in kartu.get('kolom', [])], [[str(c) for c in b] for b in kartu.get('baris', [])]
    lebar = [max([len(kolom[i])] + [len(b[i]) for b in baris if i < len(b)]) for i in range(len(kolom))] if kolom else []
    def garis(b): return '  '.join(c.ljust(lebar[i]) for i, c in enumerate(b)).rstrip()
    isi = '\n'.join([garis(kolom), '-' * min(sum(lebar) + 2 * (len(lebar) - 1), 40)] + [garis(b) for b in baris]) if kolom else ''
    judul = f"<b>{html.escape(str(kartu.get('judul', '')))}</b>\n" if kartu.get('judul') else ''
    return judul + f'<pre>{html.escape(isi)}</pre>'


def _pecah(blok: list[str]) -> list[str]:
    """Gabungkan blok menjadi pesan <= BATAS_PESAN tanpa memotong di tengah blok (blok terlalu panjang dipotong per baris)."""
    hasil, kini = [], ''
    for b in blok:
        if len(b) > BATAS_PESAN:
            if kini:
                hasil.append(kini); kini = ''
            hasil.extend(b[i:i + BATAS_PESAN] for i in range(0, len(b), BATAS_PESAN))
        elif len(kini) + len(b) + 2 > BATAS_PESAN:
            hasil.append(kini); kini = b
        else:
            kini = f'{kini}\n\n{b}' if kini else b
    return hasil + ([kini] if kini else [])


def _data_callback(teks: str) -> str:
    data = 'tanya:' + teks
    while len(data.encode()) > BATAS_CALLBACK:
        data = data[:-1]
    return data


def ke_pesan(balasan: dict, base_url: str | None = None, maks_saran: int = 4) -> dict:
    """{'bagian': [html, ...], 'tombol': [[{'teks', 'data'}], ...]} dari balasan AstroBot."""
    blok = [markdown_ke_html(balasan.get('reply', ''), base_url)]
    blok += [tabel_ke_html(k) for k in balasan.get('cards', []) if k.get('tipe') == 'tabel']
    if base_url:
        tautan = [f'<a href="{html.escape(base_url.rstrip("/") + t["url"], quote=True)}">{html.escape(t["teks"])}</a>'
                  for t in balasan.get('links', []) if str(t.get('url', '')).startswith('/')]
        if tautan:
            blok.append(' · '.join(tautan))
    tombol = [[{'teks': s[:40], 'data': _data_callback(s)}] for s in balasan.get('suggestions', [])[:maks_saran]]
    return {'bagian': _pecah(blok), 'tombol': tombol}
