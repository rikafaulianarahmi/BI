"""Lapisan akses PostgreSQL untuk proyek MyPit.

Semua komunikasi dengan database memakai klien resmi PostgreSQL yang ikut terpasang bersama server:
    psql        menjalankan perintah SQL dan memuat data (perintah COPY)
    pg_dump     membuat backup
    pg_restore  memulihkan backup
Pipeline ETL, backup, dan restore hanya memakai program-program itu.

Pengecualian: dashboard yang di-deploy ke Streamlit Community Cloud tidak memiliki psql. Bila psql tidak
ditemukan, query_df() membaca data lewat library psycopg (dengan perintah COPY ... TO STDOUT CSV, yaitu format
yang sama dengan keluaran psql --csv), sehingga DataFrame yang dihasilkan identik.

Pengaturan koneksi (boleh diubah lewat environment variable):
    MYPIT_PG_HOST      bawaan: localhost
    MYPIT_PG_PORT      bawaan: 5432
    MYPIT_PG_DB        bawaan: mypit_dw
    MYPIT_PG_USER      bawaan: etl_engineer
    MYPIT_PG_PASSWORD  bila kosong, password dibaca dari file pgpass (dibuat oleh setup_database.py)
    MYPIT_PG_SSLMODE   mis. "require" untuk server online (Neon); kosong untuk server lokal
    MYPIT_PG_BIN       folder bin PostgreSQL, bila psql tidak ditemukan otomatis
    MYPIT_PG_DRIVER    "psycopg" untuk memaksa query_df() memakai psycopg (dipakai saat pengujian)
"""
import glob
import io
import os
import re
import shutil
import subprocess

import pandas as pd

KONFIG = {
    "host": os.environ.get("MYPIT_PG_HOST", "localhost"),
    "port": os.environ.get("MYPIT_PG_PORT", "5432"),
    "dbname": os.environ.get("MYPIT_PG_DB", "mypit_dw"),
    "user": os.environ.get("MYPIT_PG_USER", "etl_engineer"),
    "sslmode": os.environ.get("MYPIT_PG_SSLMODE", ""),
}


class KoneksiGagal(ConnectionError):
    """Server PostgreSQL tidak dapat dihubungi (mis. service mati). Gangguan sementara: boleh dicoba ulang."""


class AutentikasiGagal(RuntimeError):
    """Password salah atau tidak ditemukan. Bukan gangguan sementara: perbaiki pengaturan password."""


class SQLGagal(RuntimeError):
    """Perintah SQL gagal (mis. uji validasi sesudah load gagal). Transaksi otomatis dibatalkan."""


class ProgramTidakAda(RuntimeError):
    """psql / pg_dump / pg_restore tidak ditemukan."""


def _versi_folder(path):
    m = re.search(r"PostgreSQL[\\/](\d+)", path)
    return int(m.group(1)) if m else 0


def cari_program(nama):
    """Mencari psql, pg_dump, atau pg_restore: MYPIT_PG_BIN, lalu PATH, lalu folder instalasi Windows."""
    exe = nama + (".exe" if os.name == "nt" else "")
    kandidat = []
    if os.environ.get("MYPIT_PG_BIN"):
        kandidat.append(os.path.join(os.environ["MYPIT_PG_BIN"], exe))
    if shutil.which(nama):
        kandidat.append(shutil.which(nama))
    if os.name == "nt":
        kandidat += sorted(glob.glob(os.path.join(r"C:\Program Files\PostgreSQL", "*", "bin", exe)),
                           key=_versi_folder, reverse=True)
    for k in kandidat:
        if os.path.isfile(k):
            return k
    raise ProgramTidakAda(f"Program '{nama}' tidak ditemukan. Pastikan PostgreSQL terpasang lengkap dengan "
                          f"Command Line Tools, atau isi MYPIT_PG_BIN dengan folder bin PostgreSQL.")


def lingkungan(user=None, dbname=None, password=None):
    """Environment variable standar PostgreSQL untuk program klien."""
    env = dict(os.environ)
    env.update(PGHOST=KONFIG["host"], PGPORT=str(KONFIG["port"]), PGDATABASE=dbname or KONFIG["dbname"],
               PGUSER=user or KONFIG["user"], PGCLIENTENCODING="UTF8", PGCONNECT_TIMEOUT="10")
    if KONFIG.get("sslmode"):
        env["PGSSLMODE"] = KONFIG["sslmode"]
    pw = password or os.environ.get("MYPIT_PG_PASSWORD")
    if pw:
        env["PGPASSWORD"] = pw
    return env


def periksa_hasil(proses, nama_program):
    """Menerjemahkan kode keluar program klien menjadi exception yang jelas."""
    err = proses.stderr.decode("utf-8", "replace")
    if proses.returncode == 0:
        return err
    pesan = " ".join(baris.strip() for baris in err.splitlines() if "ERROR" in baris or "FATAL" in baris or "error" in baris)
    pesan = pesan or err.strip()
    if "password" in err.lower() or "authentication" in err.lower():
        raise AutentikasiGagal(f"{nama_program}: login ditolak ({pesan}). Jalankan ulang setup_database.py "
                               f"atau periksa MYPIT_PG_PASSWORD.")
    if proses.returncode == 2 or "could not connect" in err or "Connection refused" in err or "connection to server" in err:
        raise KoneksiGagal(f"{nama_program}: server PostgreSQL tidak dapat dihubungi ({pesan}). "
                           f"Pastikan service PostgreSQL berjalan.")
    raise SQLGagal(f"{nama_program}: {pesan}")


def jalankan_skrip(sql, satu_transaksi=True, env=None):
    """Menjalankan skrip SQL (boleh berisi COPY ... FROM STDIN). Dengan satu_transaksi=True, semua perintah
    berhasil bersama atau dibatalkan bersama (rollback). Mengembalikan pesan NOTICE dari server."""
    args = [cari_program("psql"), "-X", "-q", "-w", "-v", "ON_ERROR_STOP=1"]
    if satu_transaksi:
        args.append("--single-transaction")
    args += ["-f", "-"]
    p = subprocess.run(args, input=sql.encode("utf-8"), capture_output=True, env=env or lingkungan())
    err = periksa_hasil(p, "psql")
    return [b.split("NOTICE:", 1)[1].strip() for b in err.splitlines() if "NOTICE:" in b]


def query_df(sql, env=None):
    """Menjalankan satu query SELECT dan mengembalikan hasilnya sebagai DataFrame.
    Memakai psql bila tersedia; bila tidak (mis. di Streamlit Community Cloud), memakai psycopg."""
    env = env or lingkungan()
    if os.environ.get("MYPIT_PG_DRIVER", "").lower() == "psycopg":
        return _query_df_psycopg(sql, env)
    try:
        psql = cari_program("psql")
    except ProgramTidakAda:
        return _query_df_psycopg(sql, env)
    p = subprocess.run([psql, "-X", "-q", "-w", "--csv", "-c", sql], capture_output=True, env=env)
    periksa_hasil(p, "psql")
    teks = p.stdout.decode("utf-8")
    return pd.read_csv(io.StringIO(teks)) if teks.strip() else pd.DataFrame()


def _query_df_psycopg(sql, env):
    """Sama dengan query_df(), tetapi lewat library psycopg. Data diambil dengan COPY ... TO STDOUT (CSV + header)
    agar teks yang dibaca pandas sama persis dengan keluaran psql --csv. Hak baca saja dijamin oleh role (RBAC)."""
    try:
        import psycopg
    except ImportError as e:
        raise ProgramTidakAda("psql tidak ditemukan dan library psycopg belum terpasang "
                              "(pip install -r requirements.txt).") from e
    peta = {"host": "PGHOST", "port": "PGPORT", "dbname": "PGDATABASE", "user": "PGUSER", "password": "PGPASSWORD",
            "sslmode": "PGSSLMODE", "connect_timeout": "PGCONNECT_TIMEOUT"}
    info = {k: env[v] for k, v in peta.items() if env.get(v)}
    buf = io.BytesIO()
    try:
        with psycopg.connect(**info) as conn:
            with conn.cursor() as cur:
                with cur.copy(f"COPY ({sql}) TO STDOUT WITH (FORMAT csv, HEADER)") as salin:
                    for blok in salin:
                        buf.write(bytes(blok))
    except psycopg.OperationalError as e:
        teks = str(e)
        if "password" in teks.lower() or "authentication" in teks.lower():
            raise AutentikasiGagal(f"psycopg: login ditolak ({teks.strip()}).") from e
        raise KoneksiGagal(f"psycopg: server PostgreSQL tidak dapat dihubungi ({teks.strip()}).") from e
    except psycopg.Error as e:
        raise SQLGagal(f"psycopg: {str(e).strip()}") from e
    teks = buf.getvalue().decode("utf-8")
    return pd.read_csv(io.StringIO(teks)) if teks.strip() else pd.DataFrame()


def nilai(sql, env=None):
    """Menjalankan query yang menghasilkan satu nilai."""
    df = query_df(sql, env)
    return None if df.empty else df.iat[0, 0]


def lit(x):
    """Literal SQL yang aman (tanda kutip tunggal di-escape)."""
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "NULL"
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return repr(x)
    return "'" + str(x).replace("'", "''") + "'"


def ident(nama):
    """Nama kolom/tabel dengan tanda kutip ganda (huruf besar-kecil dipertahankan)."""
    return '"' + str(nama).replace('"', '""') + '"'


def copy_dari_df(df, tabel, kolom_dikutip=False):
    """Membuat blok COPY ... FROM STDIN berisi data DataFrame (format CSV), untuk disisipkan ke skrip."""
    kolom = ", ".join(ident(c) if kolom_dikutip else c for c in df.columns)
    data = df.to_csv(index=False, header=False, lineterminator="\n")
    return f"COPY {tabel} ({kolom}) FROM STDIN WITH (FORMAT csv);\n{data}\\.\n"


def tipe_pg(dtype):
    """Tipe kolom PostgreSQL berdasarkan tipe data pandas (dipakai untuk tabel staging)."""
    s = str(dtype).lower()
    if s.startswith(("int", "uint")):
        return "BIGINT"
    if s.startswith("float"):
        return "DOUBLE PRECISION"
    if s.startswith("bool"):
        return "BOOLEAN"
    return "TEXT"
