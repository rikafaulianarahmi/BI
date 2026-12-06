"""Memulihkan database mypit_dw dari file backup (pg_restore --clean --single-transaction).

Kondisi database saat ini dicadangkan dulu ke backup/mypit_dw_sebelum_pulih.dump.
Pemakaian: python pulihkan_backup.py [--file FILE]  (bawaan: backup terbaru)
"""
import argparse
import logging
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import pg  # noqa: E402
from backup import periksa_backup  # noqa: E402

log = logging.getLogger("mypit")


def pulihkan(folder_backup, file_backup=None):
    folder_backup = Path(folder_backup)
    if file_backup:
        sumber = Path(file_backup)
    else:
        daftar = sorted(folder_backup.glob("mypit_dw_2*.dump"))
        if not daftar:
            raise FileNotFoundError(f"Tidak ada file backup di {folder_backup}")
        sumber = daftar[-1]
    n_dw, n_mart = periksa_backup(sumber)
    if n_dw != 9 or n_mart != 4:
        raise RuntimeError(f"File {sumber.name} tidak lengkap (dw {n_dw}/9, mart {n_mart}/4); pilih file lain dengan --file")
    log.info("File backup valid: %s (data %d tabel dw + %d tabel mart)", sumber, n_dw, n_mart)

    # kondisi saat ini ditulis ke file sementara, baru diberi nama "sebelum_pulih" setelah pemulihan berhasil
    cadangan = folder_backup / "mypit_dw_sebelum_pulih.dump"
    sementara = folder_backup / "mypit_dw_sebelum_pulih.tmp"
    p = subprocess.run([pg.cari_program("pg_dump"), "-Fc", "-f", str(sementara)], capture_output=True, env=pg.lingkungan())
    ada_cadangan = p.returncode == 0
    if ada_cadangan:
        log.info("Kondisi database saat ini dicadangkan dulu (disimpan sebagai %s bila pemulihan berhasil)", cadangan.name)
    else:
        log.warning("Kondisi saat ini tidak bisa dicadangkan (database mungkin rusak); pemulihan dilanjutkan")

    p = subprocess.run([pg.cari_program("pg_restore"), "--clean", "--if-exists", "--single-transaction",
                        "--exit-on-error", "-d", pg.KONFIG["dbname"], str(sumber)], capture_output=True, env=pg.lingkungan())
    try:
        pg.periksa_hasil(p, "pg_restore")
    except Exception:
        # Pemulihan gagal: database tidak berubah (satu transaksi), file sebelum_pulih lama tidak disentuh
        if sementara.exists():
            sementara.unlink()
        raise
    if ada_cadangan:
        sementara.replace(cadangan)
    n = pg.nilai("SELECT count(*) FROM dw.fact_results")
    log.info("PEMULIHAN SELESAI dari %s (dw.fact_results: %s baris)", sumber.name, n)
    return sumber


if __name__ == "__main__":
    a = argparse.ArgumentParser(description="Pulihkan database mypit_dw dari backup")
    a.add_argument("--backup", default=str(BASE / "backup"))
    a.add_argument("--file", default=None, help="file backup tertentu (bawaan: yang terbaru)")
    arg = a.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-7s | %(message)s", stream=sys.stdout)
    try:
        pulihkan(arg.backup, arg.file)
    except Exception as e:
        log.exception("PEMULIHAN GAGAL: %s", e)
        sys.exit(1)
