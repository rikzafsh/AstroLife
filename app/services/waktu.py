"""Pembantu waktu bersama. `utc_sekarang()` menggantikan datetime.utcnow() (usang sejak Python 3.12) dan tetap
mengembalikan datetime *naif* dalam UTC, sesuai konvensi seluruh mesin hisab dan katalog di proyek ini."""
from datetime import datetime, timedelta, timezone

EPOCH = datetime(1970, 1, 1)


def utc_sekarang() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def epoch_ms(utc_naif: datetime) -> int:
    """datetime naif UTC -> milidetik sejak 1970-01-01 UTC."""
    return int((utc_naif - EPOCH).total_seconds() * 1000)


def lokal_dari_ms(ms: int, tz: float) -> datetime:
    """Milidetik epoch -> waktu dinding lokal (naif) pada zona UTC+tz."""
    return EPOCH + timedelta(milliseconds=ms, hours=tz)


def ms_dari_lokal(lokal: datetime, tz: float) -> int:
    """Waktu dinding lokal (naif, UTC+tz) -> milidetik epoch."""
    return epoch_ms(lokal - timedelta(hours=tz))
