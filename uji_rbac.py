"""Uji RBAC (Role-Based Access Control) database MyPit, sekaligus bahan demo ke dosen.

Setiap role mencoba beberapa aksi. Hasilnya dibandingkan dengan hak akses yang dirancang:
    etl_engineer     : boleh membaca dan menulis semua schema (menjalankan pipeline)
    data_analyst     : hanya membaca dw, mart, meta; tidak boleh membaca staging; tidak boleh mengubah data
    dashboard_reader : hanya membaca mart (+ riwayat eksekusi di meta); tidak boleh membaca dw/staging
Aksi tulis dijalankan di dalam transaksi yang selalu dibatalkan (ROLLBACK), jadi data tidak berubah.

Pemakaian:  python uji_rbac.py
Anda akan diminta password data_analyst dan dashboard_reader (password etl_engineer dibaca dari pgpass).
Hasil juga disimpan ke logs/uji_rbac_<tanggal_jam>.txt sebagai bukti.
"""
import getpass
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import pg  # noqa: E402

UJI = [
    # role, aksi, SQL, boleh?
    ("etl_engineer", "Membaca staging", "SELECT count(*) FROM staging.results", True),
    ("etl_engineer", "Mengubah data dw (dibatalkan)", "BEGIN; DELETE FROM dw.fact_qualifying WHERE false; ROLLBACK;", True),
    ("data_analyst", "Membaca data warehouse (dw)", "SELECT count(*) FROM dw.fact_results", True),
    ("data_analyst", "Membaca data mart", "SELECT count(*) FROM mart.mart_poin_tim", True),
    ("data_analyst", "Membaca metadata (hasil uji)", "SELECT count(*) FROM meta.etl_validasi_log", True),
    ("data_analyst", "Membaca staging", "SELECT count(*) FROM staging.results", False),
    ("data_analyst", "Mengubah data dw", "BEGIN; UPDATE dw.dim_race SET Negara = Negara WHERE false; ROLLBACK;", False),
    ("data_analyst", "Membuat tabel baru di dw", "BEGIN; CREATE TABLE dw.coba (x INT); ROLLBACK;", False),
    ("dashboard_reader", "Membaca data mart", "SELECT count(*) FROM mart.mart_hasil_balapan", True),
    ("dashboard_reader", "Membaca riwayat eksekusi (data terakhir diperbarui)", "SELECT max(selesai) FROM meta.etl_run_log", True),
    ("dashboard_reader", "Membaca data warehouse (dw)", "SELECT count(*) FROM dw.fact_results", False),
    ("dashboard_reader", "Membaca staging", "SELECT count(*) FROM staging.results", False),
    ("dashboard_reader", "Membaca hasil uji (meta.etl_validasi_log)", "SELECT count(*) FROM meta.etl_validasi_log", False),
    ("dashboard_reader", "Menghapus data mart", "BEGIN; DELETE FROM mart.mart_poin_tim WHERE false; ROLLBACK;", False),
]


def coba(sql, env):
    try:
        pg.jalankan_skrip(sql, satu_transaksi=False, env=env)
        return True, ""
    except pg.SQLGagal as e:
        if "permission denied" in str(e).lower():
            return False, "permission denied"
        raise


def main():
    pw = {"etl_engineer": None,
          "data_analyst": getpass.getpass("Password data_analyst: "),
          "dashboard_reader": getpass.getpass("Password dashboard_reader: ")}
    baris, semua_sesuai = [], True
    for role, aksi, sql, boleh in UJI:
        hasil, _ = coba(sql, pg.lingkungan(user=role, password=pw[role]))
        sesuai = hasil == boleh
        semua_sesuai &= sesuai
        baris.append(f"{role:<17} | {aksi:<52} | {'BOLEH' if boleh else 'DITOLAK':<9} | "
                     f"{'BERHASIL' if hasil else 'DITOLAK':<9} | {'SESUAI' if sesuai else 'TIDAK SESUAI'}")
    judul = f"{'Role':<17} | {'Aksi':<52} | {'Rancangan':<9} | {'Hasil':<9} | Status"
    teks = "\n".join([f"Uji RBAC database {pg.KONFIG['dbname']} - {datetime.now():%Y-%m-%d %H:%M:%S}", judul,
                      "-" * len(judul), *baris, "-" * len(judul),
                      f"KESIMPULAN: {'SEMUA hak akses sesuai rancangan' if semua_sesuai else 'ADA hak akses yang TIDAK sesuai'} "
                      f"({sum('| SESUAI' in b for b in baris)}/{len(baris)})"])
    print(teks)
    (BASE / "logs").mkdir(exist_ok=True)
    path = BASE / "logs" / f"uji_rbac_{datetime.now():%Y%m%d_%H%M%S}.txt"
    path.write_text(teks + "\n", encoding="utf-8")
    print(f"\nBukti disimpan: {path}")
    return 0 if semua_sesuai else 1


if __name__ == "__main__":
    sys.exit(main())
