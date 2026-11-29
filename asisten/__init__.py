"""AstroLife Personal Assistant: profil pengguna, penyimpanan (SQLite), dan kanal Telegram.

Lapisan: db (skema) -> profil (akses data) -> perintah (logika bot, netral kanal) -> telegram/bot_telegram (transport).
Mesin jawaban tetap AstroBot di app/bot; paket ini hanya menambah identitas, penyimpanan, dan pengiriman.
"""
