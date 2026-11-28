"""Halaman utama: Beranda, Tentang Proyek, dan saran kota untuk menu Pengaturan."""
from datetime import datetime

from flask import Blueprint, current_app, jsonify, render_template, request

from app.services import falak_service as F
from app.services import langit_service
from app.services.home_service import today_summary
from app.services.timezones import tz_from_lon, tz_label

main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def index():
    loc = current_app.config['DEFAULT_LOCATION']
    tz = tz_from_lon(loc['lon'])
    return render_template('index.html', today=today_summary(datetime.utcnow(), tz), tz=tz, tz_label=tz_label(tz))


@main_bp.route('/about')
def about():
    return render_template('about.html')


@main_bp.route('/api/kota')
def api_kota():
    """Saran kota untuk menu Pengaturan (gazetir ±500 kota/kabupaten + beberapa kota luar negeri)."""
    from app.bot.kota import saran_kota
    return jsonify({'status': 'success', 'hasil': saran_kota(request.args.get('q', ''), 8)})


@main_bp.route('/api/langit-sekarang')
def api_langit_sekarang():
    """Waktu salat sekarang + salat berikutnya (untuk hitung mundur) dan prasasti Jawa Kuno untuk lokasi/metode pilihan pengguna."""
    try:
        lok = F.parse_lokasi(request.args, current_app.config['DEFAULT_LOCATION'])
        metode = F.parse_metode(request.args.get('method'))
        ihtiyat = int(F._float(request.args.get('ihtiyat'), 'Ihtiyat', 0, 10, 2))
        imsak = int(F._float(request.args.get('imsak'), 'Imsak', 0, 60, 10))
    except F.InputError as e:
        return jsonify({'status': 'error', 'message': str(e)}), 400
    now_ms = int((datetime.utcnow() - datetime(1970, 1, 1)).total_seconds() * 1000)
    return jsonify({'status': 'success', 'now_ms': now_ms, 'tz_label': lok['tz_label'],
                    'salat': langit_service.salat_sekarang(now_ms, lok, metode, ihtiyat, imsak),
                    'prasasti': langit_service.prasasti(now_ms, lok)})
