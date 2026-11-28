"""Backup database data warehouse MyPit (PostgreSQL, database mypit_dw) dengan pengecekan hasil.

- Memakai pg_dump format custom (-Fc): satu file terkompresi berisi struktur, data, dan hak akses.
- Setiap file backup diperiksa dengan pg_restore --list: harus terbaca dan memuat data 9 tabel dw + 4 tabel mart.
- Retensi: hanya N backup terakhir yang disimpan (bawaan 4 = sekitar 1 bulan untuk jadwal mingguan).

Pemakaian:
    python backup.py                              (folder backup bawaan: backup/)
    python backup.py --backup "E:\\MyPit_backup"   (disk eksternal, sesuai rancangan UTS)
"""
import argparse
import logging
import subprocess
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import pg  # noqa: E402

log = logging.getLogger("mypit")


def isi_backup(file):
    """Daftar isi file backup (pg_restore --list). Error bila file rusak atau tidak terbaca."""
    p = subprocess.run([pg.cari_program("pg_restore"), "--list", str(file)], capture_output=True, env=pg.lingkungan())
    pg.periksa_hasil(p, "pg_restore")
    return p.stdout.decode("utf-8", "replace")


def periksa_backup(file):
    """Mengembalikan (jumlah tabel dw berisi data, jumlah tabel mart berisi data)."""
    daftar = [b for b in isi_backup(file).splitlines() if " TABLE DATA " in b]
    return sum(" dw " in b for b in daftar), sum(" mart " in b for b in daftar)


def backup(folder_backup, simpan=4):
    """Membuat backup database. Mengembalikan path file, atau None bila data warehouse belum pernah dimuat."""
    if pg.nilai("SELECT CASE WHEN to_regclass('dw.fact_results') IS NULL THEN 0 ELSE 1 END") != 1:
        log.warning("Data warehouse belum berisi tabel (eksekusi pertama). Backup dilewati.")
        return None
    folder_backup = Path(folder_backup)
    folder_backup.mkdir(parents=True, exist_ok=True)
    tujuan = folder_backup / f"mypit_dw_{datetime.now():%Y%m%d_%H%M%S}.dump"
    p = subprocess.run([pg.cari_program("pg_dump"), "-Fc", "-f", str(tujuan)], capture_output=True, env=pg.lingkungan())
    pg.periksa_hasil(p, "pg_dump")

    n_dw, n_mart = periksa_backup(tujuan)
    if n_dw != 9 or n_mart != 4:
        tujuan.unlink(missing_ok=True)
        raise RuntimeError(f"Backup tidak lengkap (dw {n_dw}/9 tabel, mart {n_mart}/4 tabel); file backup dihapus")
    log.info("Backup OK: %s (data %d tabel dw + %d tabel mart, %.0f KB)", tujuan, n_dw, n_mart, tujuan.stat().st_size / 1024)

    semua = sorted(folder_backup.glob("mypit_dw_2*.dump"))
    for lama in semua[:-simpan]:
        lama.unlink()
        log.info("Retensi: backup lama dihapus %s", lama.name)
    log.info("Backup tersimpan: %d (maksimal %d)", min(len(semua), simpan), simpan)
    return tujuan


if __name__ == "__main__":
    a = argparse.ArgumentParser(description="Backup database mypit_dw")
    a.add_argument("--backup", default=str(BASE / "backup"))
    a.add_argument("--simpan", type=int, default=4)
    arg = a.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-7s | %(message)s", stream=sys.stdout)
    try:
        backup(arg.backup, arg.simpan)
    except Exception as e:
        log.exception("BACKUP GAGAL: %s", e)
        sys.exit(1)
