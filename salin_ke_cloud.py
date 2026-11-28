"""Menyalin data mart MyPit dari PostgreSQL lokal ke PostgreSQL online (Neon) untuk dashboard yang di-deploy.

Yang disalin hanya data yang dibaca dashboard: 4 tabel schema mart + meta.etl_run_log.
Schema staging dan dw TIDAK disalin; data warehouse lengkap tetap di laptop.
Di server online dibuat role dashboard_reader yang hanya boleh membaca mart (sama dengan RBAC lokal).

Pemakaian:  python salin_ke_cloud.py
Anda akan diminta:
  1. connection string Neon milik akun pemilik (tombol "Connect" di console Neon)
  2. password baru untuk dashboard_reader di server online. Tekan Enter tanpa mengetik apa pun agar skrip
     membuat password acak yang kuat (Neon mewajibkan entropi minimal 60 bit, kira-kira 12+ karakter campuran).
Password tidak disimpan ke file mana pun. Ringkasan hasil (tanpa password) disimpan ke logs/salin_cloud_<waktu>.txt.

Skrip aman dijalankan ulang: tabel lama di server online dihapus lalu dibuat ulang dalam satu transaksi.
"""
import getpass
import os
import secrets
import string
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import pandas as pd

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import pg  # noqa: E402

TABEL = ["mart.mart_poin_tim", "mart.mart_poin_pembalap", "mart.mart_hasil_balapan", "mart.mart_kecepatan_mobil",
         "meta.etl_run_log"]
QUERY_DASHBOARD = {   # query yang sama persis dengan muat_data() di dashboard_streamlit.py
    "tim": "SELECT * FROM mart.mart_poin_tim",
    "pembalap": "SELECT * FROM mart.mart_poin_pembalap",
    "hasil": "SELECT * FROM mart.mart_hasil_balapan",
    "mobil": "SELECT * FROM mart.mart_kecepatan_mobil",
    "riwayat": "SELECT selesai, status FROM meta.etl_run_log",
}
LAPORAN = []


def cetak(teks=""):
    print(teks)
    LAPORAN.append(teks)


def env_cloud(server, user, password):
    env = dict(os.environ)
    env.update(PGHOST=server["host"], PGPORT=server["port"], PGDATABASE=server["dbname"], PGUSER=user,
               PGPASSWORD=password, PGSSLMODE="require", PGCLIENTENCODING="UTF8", PGCONNECT_TIMEOUT="20")
    return env


def baca_connection_string():
    teks = getpass.getpass("1) Tempel connection string Neon (tidak terlihat saat diketik), lalu Enter: ").strip()
    teks = teks.strip("'\"")
    if teks.lower().startswith("psql "):
        teks = teks[5:].strip().strip("'\"")
    u = urlparse(teks)
    if u.scheme not in ("postgres", "postgresql") or not u.hostname or not u.username or not u.password:
        sys.exit("Connection string tidak dikenali. Contoh bentuknya: "
                 "postgresql://neondb_owner:xxxx@ep-xxxx.ap-southeast-1.aws.neon.tech/neondb?sslmode=require")
    host = u.hostname
    if "-pooler." in host:   # koneksi langsung lebih aman untuk restore (perintah SET berlaku per sesi)
        host = host.replace("-pooler.", ".", 1)
        print("   Catatan: alamat pooler diganti ke alamat koneksi langsung: " + host)
    mode = parse_qs(u.query).get("sslmode", ["require"])[0]
    if mode not in ("require", "verify-ca", "verify-full"):
        sys.exit("Koneksi ke server online harus memakai SSL (sslmode=require).")
    server = {"host": host, "port": str(u.port or 5432), "dbname": (u.path or "/neondb").lstrip("/") or "neondb"}
    return server, unquote(u.username), unquote(u.password)


def minta_password_baru():
    while True:
        a = getpass.getpass("2) Password BARU dashboard_reader di server online "
                            "(Enter kosong = dibuatkan otomatis): ")
        if a == "":
            huruf = string.ascii_letters + string.digits
            a = "".join(secrets.choice(huruf) for _ in range(24))   # sekitar 143 bit entropi
            print("\n   Password dashboard_reader yang dibuat (CATAT sekarang, tidak ditampilkan lagi):")
            print("   " + a + "\n")
            return a
        if len(a) < 12:
            print("   Terlalu pendek, ulangi.")
            continue
        if a != getpass.getpass("   Ketik ulang password: "):
            print("   Tidak sama, ulangi.")
            continue
        return a


def psql_cloud(sql, env, satu_transaksi=True):
    return pg.jalankan_skrip(sql, satu_transaksi=satu_transaksi, env=env)


def dump_lokal():
    """pg_dump format teks, hanya 5 tabel yang dibaca dashboard, tanpa pemilik dan hak akses lokal."""
    args = [pg.cari_program("pg_dump"), "--format=plain", "--no-owner", "--no-privileges", "--encoding=UTF8"]
    for t in TABEL:
        args += ["-t", t]
    p = subprocess.run(args, capture_output=True, env=pg.lingkungan())
    pg.periksa_hasil(p, "pg_dump")
    return p.stdout.decode("utf-8")


def urutkan(df):
    """Urutan baris SELECT tanpa ORDER BY tidak dijamin sama di dua server, jadi data diurutkan dulu."""
    return df.sort_values(list(df.columns), kind="mergesort").reset_index(drop=True) if len(df) else df


def main():
    print("=== Salin data mart MyPit ke server online (Neon) ===\n")
    server, pemilik, pw_pemilik = baca_connection_string()
    pw_reader = minta_password_baru()
    env_pemilik = env_cloud(server, pemilik, pw_pemilik)
    env_reader = env_cloud(server, "dashboard_reader", pw_reader)
    cetak(f"Waktu      : {datetime.now():%Y-%m-%d %H:%M:%S}")
    cetak(f"Server     : {server['host']} / database {server['dbname']} (SSL wajib)")

    versi = int(pg.nilai("SHOW server_version_num", env_pemilik))
    lokal = int(pg.nilai("SHOW server_version_num", pg.lingkungan()))
    cetak(f"PostgreSQL : online {versi // 10000}, lokal {lokal // 10000}")
    if versi // 10000 < lokal // 10000:
        sys.exit("Versi PostgreSQL online lebih lama dari versi lokal. Buat project Neon dengan versi "
                 f"PostgreSQL {lokal // 10000} agar hasil pg_dump dapat dimuat tanpa error.")

    cetak("\n[1/4] Mengambil data dari PostgreSQL lokal (pg_dump, 5 tabel)...")
    dump = dump_lokal()

    cetak("[2/4] Memuat data ke server online (satu transaksi: berhasil semua atau batal semua)...")
    awal = ("CREATE SCHEMA IF NOT EXISTS mart;\nCREATE SCHEMA IF NOT EXISTS meta;\n"
            + "".join(f"DROP TABLE IF EXISTS {t};\n" for t in TABEL))
    psql_cloud(awal + dump, env_pemilik)

    cetak("[3/4] Membuat role dashboard_reader (hanya baca) dan hak aksesnya...")
    ada = pg.nilai("SELECT count(*) FROM pg_roles WHERE rolname = 'dashboard_reader'", env_pemilik)
    perintah = "ALTER ROLE" if int(ada) else "CREATE ROLE"   # role baru otomatis tanpa hak superuser/createdb/createrole
    psql_cloud(f"""
{perintah} dashboard_reader WITH LOGIN PASSWORD {pg.lit(pw_reader)};
GRANT CONNECT ON DATABASE {pg.ident(server['dbname'])} TO dashboard_reader;
GRANT USAGE ON SCHEMA mart, meta TO dashboard_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA mart TO dashboard_reader;
GRANT SELECT ON meta.etl_run_log TO dashboard_reader;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
""", env_pemilik)

    cetak("[4/4] Pemeriksaan hasil\n")
    semua_ok = True

    cetak("a) Jumlah baris (lokal vs online, dibaca sebagai dashboard_reader):")
    for t in TABEL:
        n_lokal = int(pg.nilai(f"SELECT count(*) FROM {t}", pg.lingkungan()))
        n_online = int(pg.nilai(f"SELECT count(*) FROM {t}", env_reader))
        ok = n_lokal == n_online
        semua_ok &= ok
        cetak(f"   {t:<28} lokal {n_lokal:>6}   online {n_online:>6}   {'SAMA' if ok else 'BERBEDA'}")

    cetak("\nb) Uji hak akses dashboard_reader di server online (RBAC):")
    uji = [("Membaca data mart", "SELECT count(*) FROM mart.mart_hasil_balapan;", True),
           ("Menghapus data mart", "BEGIN; DELETE FROM mart.mart_poin_tim WHERE false; ROLLBACK;", False),
           ("Membuat tabel di mart", "BEGIN; CREATE TABLE mart.coba (x INT); ROLLBACK;", False),
           ("Membuat tabel di public", "BEGIN; CREATE TABLE public.coba (x INT); ROLLBACK;", False)]
    for nama, sql, boleh in uji:
        try:
            psql_cloud(sql, env_reader, satu_transaksi=False)
            hasil = True
        except pg.SQLGagal as e:
            if "permission denied" not in str(e).lower():
                raise
            hasil = False
        ok = hasil == boleh
        semua_ok &= ok
        cetak(f"   {nama:<26} harapan {'BOLEH' if boleh else 'DITOLAK':<8} hasil {'BOLEH' if hasil else 'DITOLAK':<8}"
              f" {'SESUAI' if ok else 'TIDAK SESUAI'}")

    cetak("\nc) Isi data yang dibaca dashboard (lokal lewat psql vs online lewat psycopg, sel per sel):")
    try:
        import psycopg  # noqa: F401
        ada_psycopg = True
    except ImportError:
        ada_psycopg = False
        semua_ok = False
        cetak("   DILEWATI: library psycopg belum terpasang. Jalankan: pip install -r requirements.txt")
    if ada_psycopg:
        for nama, sql in QUERY_DASHBOARD.items():
            a = urutkan(pg.query_df(sql, pg.lingkungan()))
            b = urutkan(pg._query_df_psycopg(sql, env_reader))
            try:
                pd.testing.assert_frame_equal(a, b, check_exact=True)
                cetak(f"   {nama:<9} {len(a):>5} baris x {a.shape[1]:>2} kolom   IDENTIK (nilai dan tipe data)")
            except AssertionError as e:
                semua_ok = False
                cetak(f"   {nama:<9} BERBEDA: {str(e).splitlines()[0]}")

    cetak("\nHASIL: " + ("SEMUA PEMERIKSAAN LULUS" if semua_ok else "ADA PEMERIKSAAN YANG GAGAL, jangan deploy dulu"))
    berkas = BASE / "logs" / f"salin_cloud_{datetime.now():%Y%m%d_%H%M%S}.txt"
    berkas.parent.mkdir(exist_ok=True)
    berkas.write_text("\n".join(LAPORAN) + "\n", encoding="utf-8")
    print(f"Ringkasan disimpan ke {berkas.relative_to(BASE)} (tanpa password).")
    if semua_ok:
        print("\nSalin teks berikut ke Streamlit Community Cloud > Settings > Secrets, lalu isi password-nya:\n")
        print('dashboard_reader_password = "PASSWORD_DASHBOARD_READER_ONLINE"\n')
        print("[database]")
        print(f'host = "{server["host"]}"')
        print(f'port = {server["port"]}')
        print(f'dbname = "{server["dbname"]}"')
        print('sslmode = "require"')
    sys.exit(0 if semua_ok else 1)


if __name__ == "__main__":
    try:
        main()
    except (pg.KoneksiGagal, pg.AutentikasiGagal, pg.SQLGagal, pg.ProgramTidakAda) as e:
        sys.exit(f"\nGAGAL: {e}")
