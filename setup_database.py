"""Setup awal database MyPit di PostgreSQL. Cukup dijalankan SEKALI (oleh DBA).

Yang dilakukan:
  1. Membuat 3 role (RBAC): etl_engineer, data_analyst, dashboard_reader
  2. Membuat database mypit_dw dan 4 schema: staging, dw, mart, meta
  3. Mengatur hak akses setiap role
  4. Menyimpan password etl_engineer ke file pgpass milik pengguna Windows ini,
     supaya pipeline terjadwal bisa login tanpa password tertulis di kode atau GitHub

Pemakaian (dari folder proyek):
    python setup_database.py
Anda akan diminta: password akun postgres (dibuat saat memasang PostgreSQL),
lalu password baru untuk ketiga role. Pakai huruf dan angka saja.
"""
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pg  # noqa: E402

BASE = Path(__file__).resolve().parent


def lokasi_pgpass():
    if os.name == "nt":
        return Path(os.environ["APPDATA"]) / "postgresql" / "pgpass.conf"
    return Path.home() / ".pgpass"


def simpan_pgpass(user, password):
    """Menambah/memperbarui baris host:port:database:user:password pada file pgpass."""
    esc = lambda s: s.replace("\\", "\\\\").replace(":", "\\:")
    awalan = f"{esc(pg.KONFIG['host'])}:{pg.KONFIG['port']}:{esc(pg.KONFIG['dbname'])}:{esc(user)}:"
    path = lokasi_pgpass()
    path.parent.mkdir(parents=True, exist_ok=True)
    baris = [b for b in (path.read_text(encoding="utf-8").splitlines() if path.exists() else []) if not b.startswith(awalan)]
    baris.append(awalan + esc(password))
    path.write_text("\n".join(baris) + "\n", encoding="utf-8")
    if os.name != "nt":
        path.chmod(0o600)
    return path


def minta_password(label):
    while True:
        a = getpass.getpass(f"  Password baru untuk {label}: ")
        if not a:
            print("  Password tidak boleh kosong.")
            continue
        if getpass.getpass("  Ulangi password: ") == a:
            return a
        print("  Password tidak sama, coba lagi.")


def main():
    print("=== Setup database MyPit (PostgreSQL) ===")
    print(f"Server: {pg.KONFIG['host']}:{pg.KONFIG['port']}  |  psql: {pg.cari_program('psql')}\n")
    pw_admin = getpass.getpass("Password akun postgres (dibuat saat instalasi PostgreSQL): ")
    print("\nBuat password untuk ketiga role (CATAT, dipakai lagi nanti):")
    pw = {"etl_engineer": minta_password("etl_engineer (pipeline ETL)"),
          "data_analyst": minta_password("data_analyst (analis, hanya baca)"),
          "dashboard_reader": minta_password("dashboard_reader (dashboard Streamlit, hanya baca data mart)")}

    env = pg.lingkungan(user="postgres", dbname="postgres", password=pw_admin)
    env.update(MYPIT_PW_ETL=pw["etl_engineer"], MYPIT_PW_ANALYST=pw["data_analyst"],
               MYPIT_PW_DASHBOARD=pw["dashboard_reader"])
    sql = (BASE / "sql" / "setup_database.sql").read_text(encoding="utf-8")
    pg.jalankan_skrip(sql, satu_transaksi=False, env=env)   # CREATE DATABASE tidak boleh di dalam transaksi
    print("\n[OK] Role, database mypit_dw, schema, dan hak akses dibuat.")

    path = simpan_pgpass("etl_engineer", pw["etl_engineer"])
    print(f"[OK] Password etl_engineer disimpan di {path}")

    user = pg.nilai("SELECT current_user", env=pg.lingkungan())
    print(f"[OK] Uji login sebagai {user} ke database {pg.KONFIG['dbname']} berhasil.")
    print("\nSelesai. Langkah berikutnya: python run_pipeline.py")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\nSETUP GAGAL: {e}")
        sys.exit(1)
