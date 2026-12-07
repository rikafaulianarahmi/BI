"""Uji validasi dengan data yang sengaja dirusak (Tabel 30 nomor 3).

Dijalankan pada database salinan (bawaan mypit_uji), bukan mypit_dw. Untuk setiap skenario, CSV sumber
disalin ke folder sementara lalu dirusak, kemudian etl_f1.py dijalankan. ETL harus berhenti di uji yang
sesuai dan isi data warehouse serta data mart tidak boleh berubah.
Pemakaian: python uji_data_rusak.py [--db mypit_uji]
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
TABEL = ["dw.dim_race", "dw.dim_driver", "dw.dim_constructor", "dw.dim_status", "dw.dim_car", "dw.dim_engine",
         "dw.fact_results", "dw.fact_sprint_results", "dw.fact_qualifying", "mart.mart_hasil_balapan",
         "mart.mart_kecepatan_mobil", "mart.mart_poin_pembalap", "mart.mart_poin_tim"]


def baca(path):
    teks = path.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in teks else "\n"
    return teks.splitlines(), nl


def tulis(path, baris, nl):
    path.write_bytes((nl.join(baris) + nl).encode("utf-8"))


def baris_race_2021(folder):
    """Indeks baris results.csv milik balapan pertama musim 2021, beserta kolomnya."""
    races, _ = baca(folder / "races.csv")
    race = next(b.split(",")[0] for b in races[1:] if b.split(",")[1:3] == ["2021", "1"])
    baris, nl = baca(folder / "results.csv")
    kolom = baris[0].split(",")
    idx = [i for i, b in enumerate(baris) if i > 0 and b.split(",")[1] == race]
    return baris, nl, kolom, idx


def cari(baris, kolom, idx, posisi):
    po = kolom.index("positionOrder")
    return next(i for i in idx if baris[i].split(",")[po] == posisi)


def pembalap_ganda(folder):
    baris, nl, kolom, idx = baris_race_2021(folder)
    salin = baris[cari(baris, kolom, idx, "10")].split(",")
    salin[0] = str(max(int(b.split(",")[0]) for b in baris[1:]) + 1)
    tulis(folder / "results.csv", baris + [",".join(salin)], nl)
    return "Satu baris hasil Bahrain 2021 (posisi 10) diduplikasi dengan resultId baru"


def status_baru(folder):
    st, nl_st = baca(folder / "status.csv")
    tulis(folder / "status.csv", st + ['999,"Kebakaran mesin"'], nl_st)
    baris, nl, kolom, idx = baris_race_2021(folder)
    i = cari(baris, kolom, idx, "15")
    f = baris[i].split(",")
    f[kolom.index("statusId")] = "999"
    baris[i] = ",".join(f)
    tulis(folder / "results.csv", baris, nl)
    return "Status baru 'Kebakaran mesin' ditambahkan dan dipakai satu baris hasil Bahrain 2021"


def poin_diubah(folder):
    baris, nl, kolom, idx = baris_race_2021(folder)
    i = cari(baris, kolom, idx, "1")
    f = baris[i].split(",")
    k = kolom.index("points")
    lama = f[k]
    f[k] = str(int(float(lama)) + 1)
    baris[i] = ",".join(f)
    tulis(folder / "results.csv", baris, nl)
    return f"Poin pemenang Bahrain 2021 diubah dari {lama} menjadi {f[k]}"


SKENARIO = [("Pembalap ganda", pembalap_ganda, "V04"),
            ("Status baru", status_baru, "V10"),
            ("Poin diubah", poin_diubah, "V12")]


def isi_database(pg):
    sql = "SELECT " + ", ".join(f'(SELECT count(*) FROM {t}) AS "{t}"' for t in TABEL)
    sql += ', (SELECT sum(points) FROM dw.fact_results) AS "total_poin"'
    hasil = {}
    for k, v in pg.query_df(sql).iloc[0].items():
        x = float(v)
        hasil[k] = str(int(x)) if x.is_integer() else str(x)
    return hasil


def main():
    ap = argparse.ArgumentParser(description="Uji validasi dengan data sengaja dirusak")
    ap.add_argument("--db", default="mypit_uji", help="database salinan untuk pengujian (bukan mypit_dw)")
    a = ap.parse_args()
    if a.db == "mypit_dw":
        sys.exit("Uji ini tidak boleh dijalankan pada mypit_dw. Pakai database salinan, mis. mypit_uji.")
    os.environ["MYPIT_PG_DB"] = a.db
    sys.path.insert(0, str(BASE))
    import pg

    try:
        sebelum = isi_database(pg)
    except Exception as e:
        sys.exit(f"Tidak bisa membaca database {a.db}: {e}\nPastikan database salinan sudah dibuat. Bila errornya "
                 f"soal password, jalankan: set MYPIT_PG_PASSWORD=<password etl_engineer>")

    waktu = datetime.now()
    folder_log = BASE / "logs" / "uji_validasi"
    hasil = []
    for nama, rusak, harapan in SKENARIO:
        with tempfile.TemporaryDirectory() as tmp:
            sumber = Path(tmp) / "F1_DATASET"
            shutil.copytree(BASE / "F1_DATASET", sumber)
            ket = rusak(sumber)
            print(f"\n=== Skenario: {nama} ({ket}) ===", flush=True)
            env = dict(os.environ, MYPIT_PG_DB=a.db, PYTHONIOENCODING="utf-8")
            p = subprocess.run([sys.executable, str(BASE / "etl_f1.py"), "--sumber", str(sumber),
                                "--log", str(folder_log), "--hasil", str(Path(tmp) / "hasil")],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
            keluaran = p.stdout + p.stderr
            gagal = re.findall(r"\[(V\d+)\][^\n]*-> GAGAL", keluaran)
            for b in keluaran.splitlines():
                if "GAGAL" in b and "Traceback" not in b:
                    print("   " + b.strip())
            kode = gagal[0] if gagal else "-"
            hasil.append((nama, ket, harapan, kode, p.returncode, kode == harapan and p.returncode != 0))

    sesudah = isi_database(pg)
    utuh = sebelum == sesudah
    garis = "-" * 104
    teks = [f"Uji validasi dengan data sengaja dirusak - database {a.db} - {waktu:%Y-%m-%d %H:%M:%S}",
            f"Isi database sebelum uji: {sum(int(sebelum[t]) for t in TABEL[:9])} baris dw, "
            f"{sum(int(sebelum[t]) for t in TABEL[9:])} baris mart, total poin fact_results {sebelum['total_poin']}",
            garis, f"{'Skenario':<16}| {'Uji diharapkan':<15}| {'Uji yang gagal':<15}| {'Kode keluar ETL':<16}| Status",
            garis]
    for nama, ket, harapan, kode, rc, ok in hasil:
        teks.append(f"{nama:<16}| {harapan:<15}| {kode:<15}| {rc:<16}| {'SESUAI' if ok else 'TIDAK SESUAI'}")
    teks.append(garis)
    for nama, ket, *_ in hasil:
        teks.append(f"{nama}: {ket}")
    teks.append(garis)
    teks.append("Isi database sesudah uji: " + ("SAMA dengan sebelum uji (13 tabel dw dan mart, jumlah baris dan total "
                                               "poin identik) -> DATA LAMA UTUH" if utuh else "BERUBAH -> periksa!"))
    lolos = sum(1 for h in hasil if h[-1])
    teks.append(f"KESIMPULAN: {lolos}/{len(hasil)} skenario ditangkap validasi" + (" dan data lama utuh" if utuh else ""))
    laporan = "\n".join(teks)
    print("\n" + laporan)
    (BASE / "logs").mkdir(exist_ok=True)
    (BASE / "logs" / f"uji_data_rusak_{waktu:%Y%m%d_%H%M%S}.txt").write_text(laporan + "\n", encoding="utf-8")
    sys.exit(0 if lolos == len(hasil) and utuh else 1)


if __name__ == "__main__":
    main()
