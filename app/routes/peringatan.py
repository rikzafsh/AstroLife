"""Menu Peringatan: ulang tahun (berbagai kalender) dan hari-hari peringatan kematian."""
from flask import Blueprint, current_app, jsonify, render_template, request

from app.services import falak_service as F
from app.services import peringatan_service as PS

peringatan_bp = Blueprint('peringatan', __name__)


@peringatan_bp.route('/')
def index():
    return render_template('peringatan/index.html', kriteria=[('aritmetis', 'Aritmetis (urfi)')] + [
        (k, n) for k, n in zip(PS.KRITERIA[1:], PS.hisab.NAMA_KRITERIA)])


@peringatan_bp.route('/api/ulang-tahun')
def api_ulang_tahun():
    """tanggal=YYYY-MM-DD, jam=HH:MM (opsional), lat/lon/elev/tz (lokasi lahir), kriteria, tahun (1-10), kalender (pisah koma), dari (opsional)."""
    try:
        lok = F.parse_lokasi(request.args, current_app.config['DEFAULT_LOCATION'])
        tahun = int(F._float(request.args.get('tahun'), 'Jumlah tahun', 1, 10, 3))
        kal = [k for k in (request.args.get('kalender') or '').split(',') if k] or PS.SEMUA_KALENDER
        dari = F.parse_tanggal(request.args.get('dari'), None) if request.args.get('dari') else None
        hasil = PS.ulang_tahun(F.parse_tanggal(request.args.get('tanggal')), (request.args.get('jam') or '').strip() or None, lok,
                               request.args.get('kriteria') or 'aritmetis', dari, tahun, kal)
    except F.InputError as e:
        return jsonify({'status': 'error', 'message': str(e)}), 400
    return jsonify({'status': 'success', **hasil, 'lokasi': lok})


@peringatan_bp.route('/api/kematian')
def api_kematian():
    """tanggal=YYYY-MM-DD (tanggal wafat, Gregorian)."""
    try:
        hasil = PS.kematian(F.parse_tanggal(request.args.get('tanggal')))
    except F.InputError as e:
        return jsonify({'status': 'error', 'message': str(e)}), 400
    return jsonify({'status': 'success', **hasil})
