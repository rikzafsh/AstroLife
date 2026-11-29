"""Klien tipis Telegram Bot API (requests). Transport disuntikkan (`sesi`) agar tes tidak memerlukan jaringan."""
import requests

API = 'https://api.telegram.org'


class GalatTelegram(Exception):
    def __init__(self, kode: int, deskripsi: str):
        super().__init__(f'Telegram {kode}: {deskripsi}')
        self.kode, self.deskripsi = kode, deskripsi

    @property
    def diblokir(self) -> bool:
        """Pengguna memblokir bot / menghapus obrolan: berhenti mengirim ke chat ini."""
        return self.kode in (400, 403) and any(k in self.deskripsi.lower() for k in ('blocked', 'deactivated', 'chat not found', 'kicked'))


class KlienTelegram:
    def __init__(self, token: str, sesi=None):
        if not token:
            raise ValueError('Token bot Telegram kosong (isi TELEGRAM_BOT_TOKEN di .env).')
        self.url, self.sesi = f'{API}/bot{token}/', sesi or requests.Session()

    def _panggil(self, metode: str, batas_waktu: float = 15, **param):
        param = {k: v for k, v in param.items() if v is not None}       # parameter opsional kosong tidak dikirim
        try:
            r = self.sesi.post(self.url + metode, json=param, timeout=batas_waktu)
            data = r.json()
        except (requests.RequestException, ValueError) as e:
            raise GalatTelegram(0, f'koneksi gagal: {e}') from None
        if not data.get('ok'):
            raise GalatTelegram(int(data.get('error_code', r.status_code)), str(data.get('description', '')))
        return data['result']

    def ambil_pembaruan(self, offset: int | None = None, tunggu: int = 30) -> list:
        """Long polling: berhenti paling lama `tunggu` detik bila belum ada pesan."""
        return self._panggil('getUpdates', tunggu + 10, offset=offset, timeout=tunggu, allowed_updates=['message', 'callback_query'])

    def kirim_pesan(self, chat_id: int, html: str, tombol: list | None = None):
        param = {'chat_id': chat_id, 'text': html, 'parse_mode': 'HTML', 'disable_web_page_preview': True}
        if tombol:
            param['reply_markup'] = {'inline_keyboard': [[{'text': b['teks'], 'callback_data': b['data']} for b in baris] for baris in tombol]}
        return self._panggil('sendMessage', **param)

    def jawab_callback(self, callback_id: str, teks: str = ''):
        return self._panggil('answerCallbackQuery', callback_query_id=callback_id, text=teks)

    def aksi_mengetik(self, chat_id: int):
        try:
            self._panggil('sendChatAction', chat_id=chat_id, action='typing')
        except GalatTelegram:
            pass                                    # indikator mengetik hanya pemanis

    def atur_perintah(self, daftar: list[tuple[str, str]]):
        return self._panggil('setMyCommands', commands=[{'command': c, 'description': d} for c, d in daftar])
