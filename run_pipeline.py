"""Runner pipeline MyPit: dijalankan Windows Task Scheduler setiap Senin pukul 02:00 (lewat run_pipeline.bat).

Penjadwalan berbasis DEPENDENSI, bukan jam:
    [1] BACKUP  ->  berhasil?  ->  [2] ETL (extract, staging, transform, validasi, load, data mart, ekspor)
Tahap 2 langsung dimulai begitu tahap 1 terbukti berhasil. Tidak ada jeda tunggu, dan ETL tidak
mungkin berjalan sebelum backup selesai. Bila backup gagal, ETL tidak dijalankan.

Coba ulang (retry) hanya untuk gangguan SEMENTARA, misalnya server PostgreSQL belum menyala, disk backup belum
tersambung, atau file sumber belum selesai disalin. Tiap tahap dicoba ulang maksimal 3 kali dengan jeda 5 menit.
Kesalahan DATA (uji validasi gagal, struktur kolom berubah) TIDAK dicoba ulang, karena hasilnya pasti sama.
Proses langsung berhenti dan harus diperiksa Data Engineer.

Setiap eksekusi (berhasil atau gagal) dicatat ke logs/riwayat_eksekusi.csv dan logs/etl_<run_id>.log.

Pemakaian:
    python run_pipeline.py
    python run_pipeline.py --backup "E:\\MyPit_backup"
"""
import csv
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # agar modul proyek ditemukan dari folder mana pun
from backup import backup
import pg  # noqa: E402
from etl_f1 import argumen, jalankan_etl, siapkan_log

log = logging.getLogger("mypit")
GANGGUAN_SEMENTARA = (OSError,)   # server PostgreSQL belum menyala (KoneksiGagal), disk backup belum tersambung, file terkunci


def coba(nama, fungsi, maks_ulang, jeda_menit):
    """Menjalankan fungsi; bila gangguan sementara, dicoba ulang. Mengembalikan (hasil, jumlah_percobaan)."""
    for percobaan in range(1, maks_ulang + 2):
        try:
            return fungsi(), percobaan
        except Exception as e:
            if not isinstance(e, GANGGUAN_SEMENTARA):
                e.percobaan = percobaan      # kesalahan data: tidak dicoba ulang
                raise
            if percobaan > maks_ulang:
                e.percobaan = percobaan
                raise
            log.warning("%s gagal karena gangguan sementara (%s: %s). Coba ulang %d/%d dalam %g menit.",
                        nama, type(e).__name__, e, percobaan, maks_ulang, jeda_menit)
            time.sleep(jeda_menit * 60)


def catat_riwayat(folder_log, baris):
    path = Path(folder_log) / "riwayat_eksekusi.csv"
    baru = not path.exists()
    with open(path, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(baris))
        if baru:
            w.writeheader()
        w.writerow(baris)


def main():
    p = argumen()
    p.description = "Pipeline MyPit: backup lalu ETL"
    p.add_argument("--backup", default=str(Path(__file__).resolve().parent / "backup"), help="folder backup (mis. disk eksternal)")
    p.add_argument("--simpan", type=int, default=4, help="jumlah salinan backup yang disimpan")
    p.add_argument("--coba-ulang", type=int, default=3, help="maksimal coba ulang per tahap untuk gangguan sementara")
    p.add_argument("--jeda-menit", type=float, default=5, help="jeda antar percobaan (menit)")
    a = p.parse_args()

    mulai = datetime.now()
    run_id = mulai.strftime("%Y%m%d_%H%M%S")
    file_log = siapkan_log(a.log, run_id)
    hasil = {"run_id": run_id, "mulai": mulai.isoformat(timespec="seconds"), "selesai": "", "durasi_detik": "",
             "status": "GAGAL", "tahap_gagal": "", "jenis_error": "", "pesan": "", "percobaan_backup": 0,
             "percobaan_etl": 0, "file_backup": "", "uji_lolos": "", "file_log": file_log.name}
    tahap = "1. BACKUP"
    try:
        log.info("==== PIPELINE MyPit run_id=%s ====", run_id)
        log.info(">>> Tahap 1: BACKUP database ke %s", a.backup)
        salinan, hasil["percobaan_backup"] = coba("Backup", lambda: backup(a.backup, a.simpan), a.coba_ulang, a.jeda_menit)
        hasil["file_backup"] = salinan.name if salinan else "(belum ada database)"

        tahap = "2. ETL"
        log.info(">>> Tahap 2: ETL (dimulai langsung karena backup berhasil)")
        ringkas, hasil["percobaan_etl"] = coba(
            "ETL", lambda: jalankan_etl(Path(a.sumber), Path(a.f1db), Path(a.hasil), run_id, a.log),
            a.coba_ulang, a.jeda_menit)
        hasil.update(status="SUKSES", tahap_gagal="", uji_lolos=f"{ringkas['uji']}/{ringkas['uji']}")
        log.info("==== PIPELINE SUKSES ====")
        kode = 0
    except Exception as e:
        hasil.update(tahap_gagal=tahap, jenis_error=type(e).__name__, pesan=str(e)[:300])
        hasil["percobaan_backup" if tahap.startswith("1") else "percobaan_etl"] = getattr(e, "percobaan", 1)
        log.exception("==== PIPELINE GAGAL di %s: %s. Data lama di database tidak diubah. ====", tahap, e)
        if isinstance(e, pg.KoneksiGagal):
            log.error("Petunjuk: server PostgreSQL tidak menyala. Buka services.msc, jalankan service 'postgresql-x64-..', "
                      "lalu jalankan ulang pipeline.")
        elif isinstance(e, pg.AutentikasiGagal):
            log.error("Petunjuk: password etl_engineer tidak ditemukan atau salah. Jalankan ulang 'python setup_database.py'.")
        elif isinstance(e, pg.ProgramTidakAda):
            log.error("Petunjuk: psql/pg_dump tidak ditemukan. Isi environment variable MYPIT_PG_BIN dengan folder bin PostgreSQL.")
        kode = 1
    selesai = datetime.now()
    hasil.update(selesai=selesai.isoformat(timespec="seconds"), durasi_detik=round((selesai - mulai).total_seconds(), 2))
    try:
        catat_riwayat(a.log, hasil)
    except OSError as e:   # mis. riwayat_eksekusi.csv sedang dibuka di Excel (Windows mengunci file)
        log.warning("riwayat_eksekusi.csv tidak bisa ditulis (%s). Tutup file itu bila sedang dibuka di Excel. "
                    "Status eksekusi tetap tercatat di file log ini.", e)
    return kode


if __name__ == "__main__":
    sys.exit(main())
