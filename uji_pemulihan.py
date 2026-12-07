"""Uji pemulihan backup (Tabel 30 nomor 5) pada database salinan (bawaan mypit_uji), bukan mypit_dw.

Langkah: hitung isi 13 tabel dw dan mart, hapus tabel dw.fact_results, pulihkan dengan fungsi pulihkan()
dari pulihkan_backup.py, lalu bandingkan isinya dengan kondisi sebelum dihapus.
Pemakaian: python uji_pemulihan.py [--db mypit_uji] [--file backup\\mypit_dw_....dump]
"""
import argparse
import logging
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
TABEL = ["dw.dim_race", "dw.dim_driver", "dw.dim_constructor", "dw.dim_status", "dw.dim_car", "dw.dim_engine",
         "dw.fact_results", "dw.fact_sprint_results", "dw.fact_qualifying", "mart.mart_hasil_balapan",
         "mart.mart_kecepatan_mobil", "mart.mart_poin_pembalap", "mart.mart_poin_tim"]


def isi_database(pg):
    sql = "SELECT " + ", ".join(f'(SELECT count(*) FROM {t}) AS "{t}"' for t in TABEL)
    sql += ', (SELECT sum(points) FROM dw.fact_results) AS "total_poin"'
    hasil = {}
    for k, v in pg.query_df(sql).iloc[0].items():
        x = float(v)
        hasil[k] = str(int(x)) if x.is_integer() else str(x)
    return hasil


def main():
    ap = argparse.ArgumentParser(description="Uji pemulihan backup pada database salinan")
    ap.add_argument("--db", default="mypit_uji", help="database salinan untuk pengujian (bukan mypit_dw)")
    ap.add_argument("--file", default=None, help="file backup (bawaan: backup terbaru di folder backup)")
    a = ap.parse_args()
    if a.db == "mypit_dw":
        sys.exit("Uji ini tidak boleh dijalankan pada mypit_dw. Pakai database salinan, mis. mypit_uji.")
    os.environ["MYPIT_PG_DB"] = a.db
    sys.path.insert(0, str(BASE))
    import pg
    from pulihkan_backup import pulihkan
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-7s | %(message)s", stream=sys.stdout)

    file = Path(a.file) if a.file else sorted((BASE / "backup").glob("mypit_dw_2*.dump"))[-1]
    try:
        sebelum = isi_database(pg)
    except Exception as e:
        sys.exit(f"Tidak bisa membaca database {a.db}: {e}\nPastikan database salinan sudah dibuat. Bila errornya "
                 f"soal password, jalankan: set MYPIT_PG_PASSWORD=<password etl_engineer>")
    waktu = datetime.now()

    pg.jalankan_skrip("DROP TABLE dw.fact_results CASCADE;")
    hilang = str(pg.nilai("SELECT to_regclass('dw.fact_results') IS NULL")).lower() in ("true", "t", "1")
    print(f"Tabel dw.fact_results dihapus: {'ya' if hilang else 'tidak'}", flush=True)

    mulai = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:   # salinan "sebelum_pulih" tidak ditulis ke folder backup/
        pulihkan(tmp, file)
    durasi = time.perf_counter() - mulai
    sesudah = isi_database(pg)

    garis = "-" * 78
    teks = [f"Uji pemulihan backup - database {a.db} - {waktu:%Y-%m-%d %H:%M:%S}",
            f"File backup : {file.name}", garis,
            f"{'Tabel':<28}| {'Sebelum dihapus':>16} | {'Sesudah pulih':>14} | Status", garis]
    for t in TABEL + ["total_poin"]:
        nama = "total poin fact_results" if t == "total_poin" else t
        teks.append(f"{nama:<28}| {sebelum[t]:>16} | {sesudah[t]:>14} | {'SAMA' if sebelum[t] == sesudah[t] else 'BEDA'}")
    teks.append(garis)
    teks.append(f"Langkah uji  : DROP TABLE dw.fact_results -> tabel hilang ({'ya' if hilang else 'tidak'}) -> pulihkan()")
    teks.append(f"Waktu pemulihan: {durasi:.1f} detik (target RTO maksimal 1 jam)")
    sama = sebelum == sesudah
    teks.append("HASIL: " + ("DATA KEMBALI IDENTIK (13 tabel dan total poin sama)" if sama else "DATA BERBEDA -> periksa!"))
    laporan = "\n".join(teks)
    print("\n" + laporan)
    (BASE / "logs").mkdir(exist_ok=True)
    (BASE / "logs" / f"uji_pemulihan_{waktu:%Y%m%d_%H%M%S}.txt").write_text(laporan + "\n", encoding="utf-8")
    sys.exit(0 if sama and hilang else 1)


if __name__ == "__main__":
    main()
