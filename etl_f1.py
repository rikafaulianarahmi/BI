"""ETL MyPit: data hasil balapan F1 2021-2025 -> data warehouse dimensional (galaxy schema) + data mart di PostgreSQL.

Database: mypit_dw (PostgreSQL), dengan 4 schema sesuai lapisan arsitektur:
    staging  data hasil extract apa adanya (belum ditransformasi)
    dw       inti data warehouse: 6 dimensi + 3 fakta (galaxy schema)
    mart     4 data mart untuk dashboard Streamlit
    meta     metadata: riwayat eksekusi, hasil uji, sumber data, lineage

Alur (setiap tahap baru jalan bila tahap sebelumnya berhasil):
    1. EXTRACT    baca CSV sumber (raw zone), filter musim, catat jumlah baris dan sidik file (SHA-256)
    2. STAGING    simpan hasil extract apa adanya ke schema staging
    3. TRANSFORM  baca dari staging, jalankan aturan T1-T12 (T11 dan T12 baru di UAS)
    4. VALIDASI   13 uji sebelum load (V01-V13); satu gagal = proses berhenti
    5. LOAD       dalam SATU TRANSAKSI: tabel dw dibuat ulang, data dimuat (COPY), data mart dibuat,
                  4 uji sesudah load (V14-V17), metadata dicatat. Bila ada yang gagal, seluruh transaksi
                  dibatalkan (rollback) sehingga data lama tetap utuh.
    6. EKSPOR     CSV dan Excel ke folder hasil/

Pemakaian (dari folder proyek; database harus sudah dibuat dengan setup_database.py):
    python etl_f1.py
Biasanya dijalankan lewat run_pipeline.py (backup dulu, lalu ETL).

PENTING:
  - F1_DATASET = CSV asli dari Kaggle (jtrotman/formula-1-race-data). JANGAN pakai file yang pernah disimpan ulang di Excel.
  - f1db_csv   = isi f1db-csv.zip (rilis F1DB, https://github.com/f1db/f1db, lisensi CC BY 4.0).
"""
import argparse
import hashlib
import logging
import platform
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent          # folder proyek (tempat file ini berada)
sys.path.insert(0, str(BASE))
import pg  # noqa: E402  (lapisan akses PostgreSQL)

log = logging.getLogger("mypit")


# ======================= KONFIGURASI =======================
TAHUN_AWAL, TAHUN_AKHIR = 2021, 2025            # cakupan analisis (lihat bagian Scope di laporan)

FILE_INTERNAL = ["races.csv", "results.csv", "sprint_results.csv", "qualifying.csv", "drivers.csv",
                 "constructors.csv", "circuits.csv", "status.csv",
                 "driver_standings.csv", "constructor_standings.csv"]   # 2 file terakhir hanya untuk rekonsiliasi
FILE_F1DB = ["f1db-seasons-entrants-constructors.csv", "f1db-seasons-entrants-chassis.csv", "f1db-chassis.csv",
             "f1db-seasons-entrants-engines.csv", "f1db-engines.csv", "f1db-engine-manufacturers.csv"]

# T9: GrupTim = lini tim yang sama walau berganti nama (rujukan: f1db-constructors-chronology.csv)
GRUP_TIM = {"Alfa Romeo": "Sauber", "Sauber": "Sauber",                    # alfa-romeo (2019-2023) -> kick-sauber (2024-2025)
            "AlphaTauri": "Racing Bulls", "RB F1 Team": "Racing Bulls"}    # alphatauri -> rb (2024) -> racing-bulls (2025)

# T10: nama tim di dataset Kaggle -> id tim di F1DB
MAP_F1DB = {"Alfa Romeo": "alfa-romeo", "AlphaTauri": "alphatauri", "Alpine F1 Team": "alpine",
            "Aston Martin": "aston-martin", "Ferrari": "ferrari", "Haas F1 Team": "haas", "McLaren": "mclaren",
            "Mercedes": "mercedes", "Red Bull": "red-bull", "Sauber": "kick-sauber", "Williams": "williams"}

# T11 (BARU): kategori penyebab hasil akhir. Aturan bisnis yang ditetapkan Data Steward:
#   kategori ditentukan dari teks status, bukan tebakan. Status yang penyebabnya tidak jelas -> "Lainnya".
#   Status baru yang belum terdaftar membuat uji V10 gagal, sehingga harus diklasifikasikan dulu.
KATEGORI_STATUS = {
    "Insiden": ["Accident", "Collision", "Collision damage", "Spun off", "Damage"],
    "Teknis": ["Brakes", "Cooling system", "Differential", "Driveshaft", "Electrical", "Engine", "Exhaust",
               "Front wing", "Fuel leak", "Fuel pressure", "Fuel pump", "Fuel system", "Gearbox", "Handling",
               "Hydraulics", "Mechanical", "Oil leak", "Overheating", "Power Unit", "Power loss", "Radiator",
               "Rear wing", "Steering", "Suspension", "Technical", "Throttle", "Turbo", "Undertray", "Vibrations",
               "Water leak", "Water pressure", "Water pump", "Wheel nut"],
    "Diskualifikasi": ["Disqualified", "Underweight"],
    "Lainnya": ["Retired", "Withdrew", "Illness", "Puncture"],   # Retired: sebab tidak disebut; Puncture: ban dari pemasok ban
}

# T12 (BARU): GrupPemasokMesin. Honda (2021), RBPT (2022), dan Honda RBPT (2023-2025) adalah satu lini power unit
# buatan Honda, jadi disatukan agar analisis keandalan per pemasok tidak terpecah.
GRUP_MESIN = {"Honda": "Honda RBPT", "RBPT": "Honda RBPT", "Honda RBPT": "Honda RBPT"}


class ValidasiGagal(Exception):
    """Dipakai bila data tidak lolos uji. Proses ETL berhenti dan database lama tidak disentuh."""


# ======================= ALAT BANTU =======================
@contextmanager
def tahap(nama):
    """Mencatat waktu mulai, selesai, dan durasi setiap tahap ke log."""
    log.info("---- MULAI  %s", nama)
    t0 = time.perf_counter()
    yield
    log.info("---- SELESAI %s (%.2f detik)", nama, time.perf_counter() - t0)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blok in iter(lambda: f.read(1 << 20), b""):
            h.update(blok)
    return h.hexdigest()


def sidik_tabel(df):
    """Sidik (hash) isi tabel staging, untuk mendeteksi perubahan data sumber antar eksekusi."""
    return hashlib.sha256(pd.util.hash_pandas_object(df, index=False).values.tobytes()).hexdigest()[:16]


class Uji:
    """Menjalankan uji integritas bernama. Satu uji gagal -> ValidasiGagal."""
    def __init__(self):
        self.hasil = []

    def __call__(self, kode, nama, tahap_uji, kondisi, detail=""):
        status = "LOLOS" if bool(kondisi) else "GAGAL"
        self.hasil.append({"kode": kode, "nama_uji": nama, "tahap": tahap_uji, "hasil": status, "detail": str(detail)})
        if status == "GAGAL":
            log.error("[%s] %s -> GAGAL. %s", kode, nama, detail)
            raise ValidasiGagal(f"{kode} {nama}: {detail}")
        log.info("[%s] %-62s LOLOS %s", kode, nama, f"({detail})" if detail else "")


# ======================= 1. EXTRACT =======================
def extract(src, f1db):
    """Membaca semua CSV sumber. Mengembalikan data mentah, data hasil filter musim, dan catatan per file."""
    rd = lambda f: pd.read_csv(src / f, na_values=["\\N"], encoding="utf-8")   # \N = nilai kosong (T2)
    rdb = lambda f: pd.read_csv(f1db / f, encoding="utf-8")
    mentah, catatan = {}, []
    for f in FILE_INTERNAL:
        mentah[f[:-4]] = rd(f)
        catatan.append({"sumber": "internal", "file": f, "sha256": sha256_file(src / f), "baris_mentah": len(mentah[f[:-4]])})
    for f in FILE_F1DB:
        mentah[f[:-4]] = rdb(f)
        catatan.append({"sumber": "eksternal (F1DB)", "file": f, "sha256": sha256_file(f1db / f), "baris_mentah": len(mentah[f[:-4]])})
    for c in catatan:
        log.info("Extract %-45s %7d baris  sha256=%s...", c["file"], c["baris_mentah"], c["sha256"][:12])

    # T1: filter musim lewat tabel races; standings disaring ke balapan terakhir tiap musim (untuk rekonsiliasi)
    stg = dict(mentah)
    races = mentah["races"]
    stg["races"] = races[races.year.between(TAHUN_AWAL, TAHUN_AKHIR)].copy()
    ids = stg["races"].raceId
    for t in ("results", "sprint_results", "qualifying"):
        stg[t] = mentah[t][mentah[t].raceId.isin(ids)].copy()
    akhir = stg["races"].sort_values(["year", "round"]).groupby("year").raceId.last()
    for t in ("driver_standings", "constructor_standings"):
        stg[t] = mentah[t][mentah[t].raceId.isin(akhir.values)].copy()
    for t in ("f1db-seasons-entrants-constructors", "f1db-seasons-entrants-chassis", "f1db-seasons-entrants-engines"):
        stg[t] = mentah[t][mentah[t].year.between(TAHUN_AWAL, TAHUN_AKHIR)].copy()
    for c in catatan:
        c["baris_staging"] = len(stg[c["file"][:-4]])
        c["dibuang_filter_musim"] = c["baris_mentah"] - c["baris_staging"]
        c["nilai_kosong"] = int(stg[c["file"][:-4]].isna().sum().sum())
    log.info("Filter musim %d-%d: races %d -> %d, results %d -> %d, sprint %d -> %d, qualifying %d -> %d",
             TAHUN_AWAL, TAHUN_AKHIR, len(races), len(stg["races"]), len(mentah["results"]), len(stg["results"]),
             len(mentah["sprint_results"]), len(stg["sprint_results"]), len(mentah["qualifying"]), len(stg["qualifying"]))
    return stg, catatan


# ======================= 2. STAGING =======================
def nama_staging(nama):
    return "staging." + nama.replace("-", "_")


def tulis_staging(stg):
    """Menyimpan hasil extract (belum ditransformasi) ke schema staging, dalam satu transaksi. Full refresh."""
    bagian = []
    for nama, df in stg.items():
        t = nama_staging(nama)
        kolom = ", ".join(f"{pg.ident(c)} {pg.tipe_pg(df[c].dtype)}" for c in df.columns)
        bagian.append(f"DROP TABLE IF EXISTS {t};\nCREATE TABLE {t} ({kolom});\n" + pg.copy_dari_df(df, t, kolom_dikutip=True))
    pg.jalankan_skrip("\n".join(bagian))
    log.info("Staging ditulis ke schema staging (%d tabel)", len(stg))


def baca_staging(nama_tabel):
    """Membaca kembali tabel staging. Tahap transform memakai data ini, bukan CSV."""
    return {nama: pg.query_df(f"SELECT * FROM {nama_staging(nama)}") for nama in nama_tabel}


# ======================= 3. TRANSFORM =======================
def transform(s):
    """Aturan transformasi T2-T12 (T1 filter musim sudah dijalankan saat extract)."""
    races, results, sprint, quali = s["races"], s["results"], s["sprint_results"], s["qualifying"].copy()

    # ---- dim_race: atribut sirkuit digabung ke dim_race (T3), negara distandardisasi (T4)
    dim_race = races.merge(s["circuits"][["circuitId", "name", "location", "country"]].rename(
        columns={"name": "NamaSirkuit", "location": "Lokasi", "country": "Negara"}), on="circuitId")
    dim_race = dim_race[["raceId", "year", "round", "name", "date", "NamaSirkuit", "Lokasi", "Negara"]].rename(
        columns={"year": "Tahun", "round": "Putaran", "name": "NamaBalapan", "date": "Tanggal"})
    dim_race["Negara"] = dim_race["Negara"].replace({"USA": "United States", "UK": "United Kingdom",
                                                     "UAE": "United Arab Emirates"})

    # ---- dim_driver, dim_constructor, dim_status: hanya baris yang dipakai (T3), NamaPembalap dan GrupTim (T9)
    pakai_driver = set(results.driverId) | set(sprint.driverId) | set(quali.driverId)
    dim_driver = s["drivers"][s["drivers"].driverId.isin(pakai_driver)].copy()
    dim_driver["NamaPembalap"] = dim_driver["forename"] + " " + dim_driver["surname"]
    dim_driver = dim_driver[["driverId", "code", "NamaPembalap", "dob", "nationality"]].rename(
        columns={"code": "Kode", "dob": "TanggalLahir", "nationality": "Kebangsaan"})
    pakai_tim = set(results.constructorId) | set(sprint.constructorId) | set(quali.constructorId)
    dim_constructor = s["constructors"][s["constructors"].constructorId.isin(pakai_tim)][
        ["constructorId", "name", "nationality"]].rename(columns={"name": "NamaTim", "nationality": "Kebangsaan"})
    dim_constructor["GrupTim"] = dim_constructor["NamaTim"].map(GRUP_TIM).fillna(dim_constructor["NamaTim"])
    dim_constructor = dim_constructor[["constructorId", "NamaTim", "GrupTim", "Kebangsaan"]]
    pakai_status = set(results.statusId) | set(sprint.statusId)
    dim_status = s["status"][s["status"].statusId.isin(pakai_status)].rename(columns={"status": "Status"}).copy()
    # T11: KategoriStatus
    peta = {st: k for k, daftar in KATEGORI_STATUS.items() for st in daftar}
    selesai = dim_status["Status"].str.strip().eq("Finished") | dim_status["Status"].str.fullmatch(r"\+\d+ Laps?")
    dim_status["KategoriStatus"] = dim_status["Status"].str.strip().map(peta)
    dim_status.loc[selesai, "KategoriStatus"] = "Finis"

    # ---- dim_car dan dim_engine dari F1DB (T6, T10)
    key = ["year", "entrantId", "constructorId", "engineManufacturerId"]
    ent = s["f1db-seasons-entrants-constructors"]
    chs = s["f1db-seasons-entrants-chassis"].merge(
        s["f1db-chassis"].rename(columns={"id": "chassisId", "name": "Chassis"})[["chassisId", "Chassis"]], on="chassisId")
    chs = chs.groupby(key).Chassis.agg(" / ".join).reset_index()
    eng = s["f1db-seasons-entrants-engines"].merge(
        s["f1db-engines"].rename(columns={"id": "engineId", "name": "ModelMesin", "capacity": "KapasitasMesin_L",
                                          "configuration": "KonfigurasiMesin", "aspiration": "JenisMesin"})
        [["engineId", "ModelMesin", "KapasitasMesin_L", "KonfigurasiMesin", "JenisMesin"]], on="engineId")
    eng = eng.groupby(key).agg(ModelMesin=("ModelMesin", " / ".join), KapasitasMesin_L=("KapasitasMesin_L", "first"),
                               KonfigurasiMesin=("KonfigurasiMesin", "first"), JenisMesin=("JenisMesin", "first")).reset_index()
    mfr = s["f1db-engine-manufacturers"].rename(columns={"id": "engineManufacturerId", "name": "PemasokMesin"})[
        ["engineManufacturerId", "PemasokMesin"]]
    car = ent.merge(chs, on=key, how="left").merge(eng, on=key, how="left").merge(mfr, on="engineManufacturerId", how="left")
    car["JenisMesin"] = car["JenisMesin"].replace({"TURBOCHARGED_HYBRID": "Turbo Hybrid"})

    def f1db_id(nama, tahun):
        if nama == "RB F1 Team":                    # F1DB memisahkan RB (2024) dan Racing Bulls (2025)
            return {2024: "rb", 2025: "racing-bulls"}[tahun]
        if nama not in MAP_F1DB:
            raise ValidasiGagal(f"Nama tim '{nama}' tahun {tahun} belum ada di pemetaan MAP_F1DB")
        return MAP_F1DB[nama]

    tahun_race = dim_race.set_index("raceId")["Tahun"]
    pairs = pd.concat([f[["constructorId", "raceId"]] for f in (results, sprint, quali)])
    pairs["Tahun"] = pairs.raceId.map(tahun_race)
    pairs = pairs[["constructorId", "Tahun"]].drop_duplicates().merge(dim_constructor[["constructorId", "NamaTim"]], on="constructorId")
    pairs["f1dbId"] = [f1db_id(n, t) for n, t in zip(pairs.NamaTim, pairs.Tahun)]
    car = car.merge(pairs, left_on=["year", "constructorId"], right_on=["Tahun", "f1dbId"], how="inner", suffixes=("_f1db", ""))
    car = car.sort_values(["Tahun", "NamaTim"]).reset_index(drop=True)
    car.insert(0, "carId", range(1, len(car) + 1))
    atr_mesin = ["PemasokMesin", "ModelMesin", "KapasitasMesin_L", "KonfigurasiMesin", "JenisMesin"]
    dim_engine = car[atr_mesin].drop_duplicates().sort_values(["PemasokMesin", "ModelMesin"]).reset_index(drop=True)
    dim_engine.insert(0, "engineId", range(1, len(dim_engine) + 1))
    car = car.merge(dim_engine, on=atr_mesin, how="left")
    dim_engine["GrupPemasokMesin"] = dim_engine["PemasokMesin"].map(GRUP_MESIN).fillna(dim_engine["PemasokMesin"])   # T12
    dim_car = car[["carId", "Tahun", "NamaTim", "Chassis"]].copy()
    kunci_car = car[["carId", "engineId", "Tahun", "constructorId"]]

    def beri_car(df):
        df = df.merge(dim_race[["raceId", "Tahun"]], on="raceId").merge(kunci_car, on=["Tahun", "constructorId"], how="left")
        return df.drop(columns="Tahun")

    def klasifikasi(df):                            # T7
        df["Diklasifikasikan"] = df["positionText"].astype(str).str.fullmatch(r"\d+").map({True: "Ya", False: "Tidak"})
        return df

    kol = ["resultId", "raceId", "driverId", "constructorId", "carId", "engineId", "statusId",
           "positionText", "positionOrder", "points", "laps"]
    fact_results = klasifikasi(beri_car(results)[kol].copy())
    fact_sprint_results = klasifikasi(beri_car(sprint)[kol].copy()).rename(columns={"resultId": "sprintResultId"})

    # ---- fact_qualifying: waktu ke milidetik (T5), waktu terbaik dan selisih ke pole (T8)
    def ms(t):                                      # '1:27.452' -> 87452
        if pd.isna(t):
            return pd.NA
        m, d = str(t).split(":")
        return int(round((int(m) * 60 + float(d)) * 1000))
    for c in ("q1", "q2", "q3"):
        quali[c.upper() + "Ms"] = quali[c].map(ms).astype("Float64")
    quali["WaktuTerbaikMs"] = quali[["Q1Ms", "Q2Ms", "Q3Ms"]].min(axis=1)
    pole = quali.groupby("raceId")["WaktuTerbaikMs"].transform("min")
    quali["SelisihKePolePersen"] = ((quali["WaktuTerbaikMs"] - pole) / pole * 100).round(3)
    quali = quali.rename(columns={"position": "PosisiKualifikasi"})
    fact_qualifying = beri_car(quali)[["qualifyId", "raceId", "driverId", "constructorId", "carId", "engineId",
                                       "PosisiKualifikasi", "Q1Ms", "Q2Ms", "Q3Ms", "WaktuTerbaikMs", "SelisihKePolePersen"]].copy()
    for c in ("PosisiKualifikasi", "Q1Ms", "Q2Ms", "Q3Ms", "WaktuTerbaikMs"):
        fact_qualifying[c] = fact_qualifying[c].astype("Int64")

    tables = {"dim_race": dim_race, "dim_driver": dim_driver, "dim_constructor": dim_constructor,
              "dim_status": dim_status, "dim_car": dim_car, "dim_engine": dim_engine, "fact_results": fact_results,
              "fact_sprint_results": fact_sprint_results, "fact_qualifying": fact_qualifying}
    # T2: potong spasi di awal dan akhir teks
    for d in tables.values():
        for c in d.select_dtypes(include=["object", "string"]).columns:
            d[c] = d[c].str.strip()
    log.info("Transform: %s", ", ".join(f"{k} {len(v)}" for k, v in tables.items()))
    log.info("Nilai kosong yang dibiarkan kosong (tidak diestimasi): Q1Ms %d, WaktuTerbaikMs %d",
             fact_qualifying.Q1Ms.isna().sum(), fact_qualifying.WaktuTerbaikMs.isna().sum())
    return tables


# ======================= 4. VALIDASI SEBELUM LOAD =======================
def validasi_sebelum_load(t, stg_awal, stg_baca, uji):
    T = "sebelum load"
    beda = [k for k in stg_awal if len(stg_awal[k]) != len(stg_baca.get(k, []))]
    uji("V01", "Staging lengkap (jumlah baris extract = staging)", T, not beda, f"{len(stg_awal)} tabel" if not beda else beda)

    fakta = ("fact_results", "fact_sprint_results", "fact_qualifying")
    dimensi = [("raceId", "dim_race"), ("driverId", "dim_driver"), ("constructorId", "dim_constructor"),
               ("carId", "dim_car"), ("engineId", "dim_engine")]
    salah = [f"{f}.{k}" for f in fakta for k, d in dimensi if not t[f][k].isin(t[d][k]).all()]
    salah += [f"{f}.statusId" for f in fakta[:2] if not t[f].statusId.isin(t["dim_status"].statusId).all()]
    uji("V02", "Kunci asing fakta cocok dengan dimensi", T, not salah, salah or "3 fakta x 5-6 kunci")
    kosong = [f for f in fakta if t[f].carId.isna().any() or t[f].engineId.isna().any()]
    uji("V03", "Setiap baris fakta punya mobil dan mesin", T, not kosong, kosong or "")
    ganda = [f for f in fakta if t[f].duplicated(["raceId", "driverId"]).any()]
    uji("V04", "Tidak ada pembalap ganda pada balapan yang sama", T, not ganda, ganda or "")
    satu = all((t[f].groupby("raceId").positionOrder.apply(lambda x: (x == 1).sum()) == 1).all() for f in fakta[:2])
    uji("V05", "Tepat satu pemenang per balapan (utama dan sprint)", T, satu)
    car = t["dim_car"]
    pasangan = t["fact_results"].merge(t["dim_race"][["raceId", "Tahun"]], on="raceId")[["Tahun", "constructorId"]].drop_duplicates()
    uji("V06", "dim_car: satu mobil per tim per musim, chassis dan mesin terisi", T,
        len(car) == len(pasangan) and car.carId.is_unique and not car.duplicated(["Tahun", "NamaTim"]).any()
        and car.Chassis.notna().all() and t["dim_engine"][["PemasokMesin", "ModelMesin"]].notna().all().all(),
        f"{len(car)} mobil")
    uji("V07", "Semua mobil dan mesin terpakai (tidak ada dimensi yatim)", T,
        set(t["fact_results"].carId) == set(car.carId) and set(t["fact_results"].engineId) == set(t["dim_engine"].engineId))
    q = t["fact_qualifying"]
    uji("V08", "Selisih ke pole >= 0 dan tiap balapan punya waktu pole (0%)", T,
        (q.SelisihKePolePersen.dropna() >= 0).all() and (q.groupby("raceId").SelisihKePolePersen.min() == 0).all())
    uji("V09", "Standardisasi: tidak ada singkatan negara, setiap tim punya GrupTim", T,
        not t["dim_race"].Negara.isin(["USA", "UK", "UAE"]).any() and t["dim_constructor"].GrupTim.notna().all(),
        f"{t['dim_race'].Negara.nunique()} negara, {len(t['dim_constructor'])} tim -> {t['dim_constructor'].GrupTim.nunique()} grup")
    belum = t["dim_status"][t["dim_status"].KategoriStatus.isna()].Status.tolist()
    uji("V10", "T11: setiap status punya KategoriStatus", T, not belum,
        "status baru belum diklasifikasikan: " + ", ".join(belum) if belum else t["dim_status"].KategoriStatus.value_counts().to_dict())
    uji("V11", "T12: setiap mesin punya GrupPemasokMesin", T, t["dim_engine"].GrupPemasokMesin.notna().all(),
        f"{t['dim_engine'].GrupPemasokMesin.nunique()} grup pemasok")

    # rekonsiliasi: poin DWH (balapan + sprint) harus sama dengan klasemen akhir di sumber
    def poin_dwh(kunci):
        semua = pd.concat([t["fact_results"][["raceId", kunci, "points"]], t["fact_sprint_results"][["raceId", kunci, "points"]]])
        return semua.merge(t["dim_race"][["raceId", "Tahun"]], on="raceId").groupby(["Tahun", kunci]).points.sum()

    def klasemen(nama, kunci):
        k = stg_baca[nama].merge(stg_baca["races"][["raceId", "year"]], on="raceId")
        return k.rename(columns={"year": "Tahun"}).set_index(["Tahun", kunci])["points"]

    for kode, nama, kunci, sumber in [("V12", "Rekonsiliasi poin pembalap = klasemen akhir pembalap", "driverId", "driver_standings"),
                                      ("V13", "Rekonsiliasi poin tim = klasemen akhir konstruktor", "constructorId", "constructor_standings")]:
        cek = pd.concat([poin_dwh(kunci).rename("dw"), klasemen(sumber, kunci).rename("sumber")], axis=1).fillna(0)
        cocok = int((cek.dw == cek.sumber).sum())
        uji(kode, nama, T, cocok == len(cek), f"{cocok} dari {len(cek)} kombinasi cocok")




# ======================= 5. LOAD =======================
DDL_DW = """
DROP TABLE IF EXISTS dw.fact_results, dw.fact_sprint_results, dw.fact_qualifying,
    dw.dim_race, dw.dim_driver, dw.dim_constructor, dw.dim_status, dw.dim_car, dw.dim_engine CASCADE;
CREATE TABLE dw.dim_race (raceId INTEGER PRIMARY KEY, Tahun INTEGER, Putaran INTEGER, NamaBalapan TEXT, Tanggal DATE,
                          NamaSirkuit TEXT, Lokasi TEXT, Negara TEXT);
CREATE TABLE dw.dim_driver (driverId INTEGER PRIMARY KEY, Kode TEXT, NamaPembalap TEXT, TanggalLahir DATE, Kebangsaan TEXT);
CREATE TABLE dw.dim_constructor (constructorId INTEGER PRIMARY KEY, NamaTim TEXT, GrupTim TEXT NOT NULL, Kebangsaan TEXT);
CREATE TABLE dw.dim_status (statusId INTEGER PRIMARY KEY, Status TEXT, KategoriStatus TEXT NOT NULL);
CREATE TABLE dw.dim_car (carId INTEGER PRIMARY KEY, Tahun INTEGER, NamaTim TEXT, Chassis TEXT);
CREATE TABLE dw.dim_engine (engineId INTEGER PRIMARY KEY, PemasokMesin TEXT, ModelMesin TEXT, KapasitasMesin_L DOUBLE PRECISION,
                            KonfigurasiMesin TEXT, JenisMesin TEXT, GrupPemasokMesin TEXT NOT NULL);
CREATE TABLE dw.fact_results (
    resultId INTEGER PRIMARY KEY,
    raceId INTEGER NOT NULL REFERENCES dw.dim_race(raceId),
    driverId INTEGER NOT NULL REFERENCES dw.dim_driver(driverId),
    constructorId INTEGER NOT NULL REFERENCES dw.dim_constructor(constructorId),
    carId INTEGER NOT NULL REFERENCES dw.dim_car(carId),
    engineId INTEGER NOT NULL REFERENCES dw.dim_engine(engineId),
    statusId INTEGER NOT NULL REFERENCES dw.dim_status(statusId),
    positionText TEXT, positionOrder INTEGER, points DOUBLE PRECISION, laps INTEGER, Diklasifikasikan TEXT);
CREATE TABLE dw.fact_sprint_results (
    sprintResultId INTEGER PRIMARY KEY,
    raceId INTEGER NOT NULL REFERENCES dw.dim_race(raceId),
    driverId INTEGER NOT NULL REFERENCES dw.dim_driver(driverId),
    constructorId INTEGER NOT NULL REFERENCES dw.dim_constructor(constructorId),
    carId INTEGER NOT NULL REFERENCES dw.dim_car(carId),
    engineId INTEGER NOT NULL REFERENCES dw.dim_engine(engineId),
    statusId INTEGER NOT NULL REFERENCES dw.dim_status(statusId),
    positionText TEXT, positionOrder INTEGER, points DOUBLE PRECISION, laps INTEGER, Diklasifikasikan TEXT);
CREATE TABLE dw.fact_qualifying (
    qualifyId INTEGER PRIMARY KEY,
    raceId INTEGER NOT NULL REFERENCES dw.dim_race(raceId),
    driverId INTEGER NOT NULL REFERENCES dw.dim_driver(driverId),
    constructorId INTEGER NOT NULL REFERENCES dw.dim_constructor(constructorId),
    carId INTEGER NOT NULL REFERENCES dw.dim_car(carId),
    engineId INTEGER NOT NULL REFERENCES dw.dim_engine(engineId),
    PosisiKualifikasi INTEGER, Q1Ms INTEGER, Q2Ms INTEGER, Q3Ms INTEGER, WaktuTerbaikMs INTEGER,
    SelisihKePolePersen DOUBLE PRECISION);
"""

# Tabel metadata (data governance) bersifat permanen: riwayatnya terus bertambah setiap eksekusi sukses.
DDL_META = """
CREATE TABLE IF NOT EXISTS meta.etl_run_log (
    run_id TEXT PRIMARY KEY, mulai TIMESTAMP, selesai TIMESTAMP, durasi_detik NUMERIC(10,2), status TEXT,
    uji_lolos INTEGER, uji_total INTEGER, total_baris_dwh INTEGER, data_sumber_berubah TEXT, sidik_staging TEXT, versi TEXT);
CREATE TABLE IF NOT EXISTS meta.etl_validasi_log (
    run_id TEXT, kode TEXT, nama_uji TEXT, tahap TEXT, hasil TEXT, detail TEXT, PRIMARY KEY (run_id, kode));
CREATE TABLE IF NOT EXISTS meta.etl_sumber_log (
    run_id TEXT, sumber TEXT, file TEXT, sha256 TEXT, baris_mentah INTEGER, baris_staging INTEGER,
    dibuang_filter_musim INTEGER, nilai_kosong INTEGER, PRIMARY KEY (run_id, file));
CREATE TABLE IF NOT EXISTS meta.meta_lineage (tabel TEXT PRIMARY KEY, sumber TEXT, aturan_transformasi TEXT);
-- Dashboard (dashboard_reader) boleh membaca riwayat eksekusi untuk info "data terakhir diperbarui"
GRANT SELECT ON meta.etl_run_log TO dashboard_reader;
"""

LINEAGE = [
    ("dw.dim_race", "races.csv + circuits.csv", "T1 filter musim, T3 atribut sirkuit digabung, T4 nama negara lengkap, T6 nama kolom"),
    ("dw.dim_driver", "drivers.csv", "T3 hanya pembalap yang tampil, T9 NamaPembalap"),
    ("dw.dim_constructor", "constructors.csv (+ f1db-constructors-chronology sebagai rujukan)", "T3, T9 GrupTim"),
    ("dw.dim_status", "status.csv", "T3 hanya status yang muncul, T11 KategoriStatus"),
    ("dw.dim_car", "F1DB: seasons-entrants-constructors, seasons-entrants-chassis, chassis", "T10 pemetaan tim ke F1DB, carId surrogate key"),
    ("dw.dim_engine", "F1DB: seasons-entrants-engines, engines, engine-manufacturers", "T6 jenis mesin, T10 engineId surrogate key, T12 GrupPemasokMesin"),
    ("dw.fact_results", "results.csv", "T1, T2, T7 Diklasifikasikan, T10 carId dan engineId"),
    ("dw.fact_sprint_results", "sprint_results.csv", "T1, T2, T7, T10"),
    ("dw.fact_qualifying", "qualifying.csv", "T1, T2, T5 waktu ke milidetik, T8 waktu terbaik dan selisih ke pole, T10"),
    ("mart.mart_poin_tim", "dw.fact_results + dw.fact_sprint_results + dw.dim_race + dw.dim_constructor", "agregasi per tim per musim (sql/data_mart.sql)"),
    ("mart.mart_poin_pembalap", "dw.fact_results + dw.fact_sprint_results + dw.dim_race + dw.dim_driver + dw.dim_constructor", "agregasi per pembalap per musim"),
    ("mart.mart_hasil_balapan", "dw.fact_results + semua dimensi", "denormalisasi + penanda Menang/GagalTeknis/Insiden"),
    ("mart.mart_kecepatan_mobil", "dw.fact_qualifying + dw.fact_results + dw.fact_sprint_results + dw.dim_car + dw.dim_engine", "gap rata-rata ke pole vs total poin per mobil"),
]


def sql_uji_sesudah_load(run_id, tables):
    """Uji V14-V17 dijalankan di dalam transaksi load. Bila gagal: RAISE EXCEPTION -> seluruh transaksi dibatalkan."""
    rid = pg.lit(run_id)
    harap = " UNION ALL ".join(f"SELECT {pg.lit(n)} AS t, (SELECT count(*) FROM dw.{n}) AS n, {len(df)} AS harap"
                               for n, df in tables.items())
    catat = ("INSERT INTO meta.etl_validasi_log VALUES ({rid}, '{kode}', '{nama}', 'sesudah load', 'LOLOS', {detail});\n"
             "  RAISE NOTICE '{kode}|{nama}|%', {detail};")
    return f"""
DO $$
DECLARE n INT;
BEGIN
  SELECT count(*) INTO n FROM information_schema.tables t
   WHERE t.table_schema IN ('dw', 'mart') AND t.table_type = 'BASE TABLE'
     AND EXISTS (SELECT 1 FROM information_schema.table_constraints c WHERE c.table_schema = t.table_schema
                 AND c.table_name = t.table_name AND c.constraint_type = 'PRIMARY KEY');
  IF n <> 13 THEN RAISE EXCEPTION 'V14 GAGAL: hanya % dari 13 tabel dw dan mart yang terbentuk dengan primary key', n; END IF;
  {catat.format(rid=rid, kode="V14", nama="Semua tabel dw dan mart terbentuk dengan primary key", detail="n || ' tabel'")}
END $$;

DO $$
DECLARE n INT;
BEGIN
  SELECT count(*) INTO n FROM pg_constraint c JOIN pg_namespace s ON s.oid = c.connamespace
   WHERE s.nspname = 'dw' AND c.contype = 'f' AND c.convalidated;
  IF n <> 17 THEN RAISE EXCEPTION 'V15 GAGAL: hanya % constraint kunci asing yang aktif (seharusnya 17)', n; END IF;
  {catat.format(rid=rid, kode="V15", nama="Kunci asing ditegakkan PostgreSQL (constraint FK aktif)", detail="n || ' constraint FK'")}
END $$;

DO $$
DECLARE beda TEXT; total BIGINT;
BEGIN
  SELECT string_agg(t || ' ' || n || '/' || harap, ', '), sum(n) INTO beda, total
    FROM ({harap}) x WHERE n <> harap;
  IF beda IS NOT NULL THEN RAISE EXCEPTION 'V16 GAGAL: jumlah baris berbeda: %', beda; END IF;
  SELECT sum(n) INTO total FROM ({harap}) x;
  {catat.format(rid=rid, kode="V16", nama="Jumlah baris di database = hasil transformasi", detail="total || ' baris di 9 tabel'")}
END $$;

DO $$
DECLARE pf DOUBLE PRECISION;
BEGIN
  SELECT (SELECT sum(points) FROM dw.fact_results) + (SELECT sum(points) FROM dw.fact_sprint_results) INTO pf;
  IF abs((SELECT sum("TotalPoin") FROM mart.mart_poin_tim) - pf) > 1e-9
     OR abs((SELECT sum("TotalPoin") FROM mart.mart_poin_pembalap) - pf) > 1e-9
     OR abs((SELECT sum("TotalPoin") FROM mart.mart_kecepatan_mobil) - pf) > 1e-9
     OR (SELECT count(*) FROM mart.mart_hasil_balapan) <> (SELECT count(*) FROM dw.fact_results)
     OR (SELECT count(*) FROM mart.mart_kecepatan_mobil) <> (SELECT count(*) FROM dw.dim_car)
  THEN RAISE EXCEPTION 'V17 GAGAL: data mart tidak cocok dengan tabel fakta'; END IF;
  {catat.format(rid=rid, kode="V17", nama="Data mart cocok dengan tabel fakta (total poin dan jumlah baris)", detail="'total poin ' || pf || ' sama di 3 mart'")}
END $$;
"""


def sidik_terakhir():
    """Sidik staging dari eksekusi sukses terakhir (untuk mendeteksi perubahan data sumber)."""
    if pg.nilai("SELECT CASE WHEN to_regclass('meta.etl_run_log') IS NULL THEN 0 ELSE 1 END") != 1:
        return None
    s = pg.nilai("SELECT sidik_staging FROM meta.etl_run_log WHERE status = 'SUKSES' ORDER BY run_id DESC LIMIT 1")
    return None if s is None or pd.isna(s) else str(s)


def load(tables, catatan, uji, run_id, mulai, sidik):
    """Load ke PostgreSQL dalam SATU transaksi: dw + data mart + uji V14-V17 + metadata.
    Bila satu langkah gagal, PostgreSQL membatalkan semuanya (rollback) dan data lama tetap utuh."""
    lama = sidik_terakhir()
    berubah = "eksekusi pertama" if lama is None else ("ya" if lama != sidik else "tidak")
    log.info("Perubahan data sumber dibanding eksekusi sukses terakhir: %s", berubah)

    total = sum(len(v) for v in tables.values())
    versi = f"python {platform.python_version()}, pandas {pd.__version__}"
    bagian = ["SET client_min_messages = notice;", DDL_DW]
    bagian += [pg.copy_dari_df(df, "dw." + nama) for nama, df in tables.items()]   # dimensi dulu, fakta terakhir
    bagian.append((BASE / "sql" / "data_mart.sql").read_text(encoding="utf-8"))
    bagian.append(DDL_META)
    bagian.append("DELETE FROM meta.meta_lineage;\n" + "\n".join(
        f"INSERT INTO meta.meta_lineage VALUES ({pg.lit(a)}, {pg.lit(b)}, {pg.lit(c)});" for a, b, c in LINEAGE))
    bagian.append("\n".join(
        f"INSERT INTO meta.etl_sumber_log VALUES ({pg.lit(run_id)}, {pg.lit(c['sumber'])}, {pg.lit(c['file'])}, "
        f"{pg.lit(c['sha256'])}, {c['baris_mentah']}, {c['baris_staging']}, {c['dibuang_filter_musim']}, {c['nilai_kosong']});"
        for c in catatan))
    bagian.append("\n".join(
        f"INSERT INTO meta.etl_validasi_log VALUES ({pg.lit(run_id)}, {pg.lit(h['kode'])}, {pg.lit(h['nama_uji'])}, "
        f"{pg.lit(h['tahap'])}, {pg.lit(h['hasil'])}, {pg.lit(h['detail'])});" for h in uji.hasil))
    bagian.append(sql_uji_sesudah_load(run_id, tables))
    n_uji = len(uji.hasil) + 4
    bagian.append(
        f"INSERT INTO meta.etl_run_log VALUES ({pg.lit(run_id)}, {pg.lit(mulai.isoformat(timespec='seconds'))}::timestamp, "
        f"clock_timestamp()::timestamp(0), round(extract(epoch FROM clock_timestamp()::timestamp - "
        f"{pg.lit(mulai.isoformat(timespec='seconds'))}::timestamp)::numeric, 2), 'SUKSES', {n_uji}, {n_uji}, {total}, "
        f"{pg.lit(berubah)}, {pg.lit(sidik)}, {pg.lit(versi)} || ', PostgreSQL ' || current_setting('server_version'));")

    try:
        pesan = pg.jalankan_skrip("\n".join(bagian))
    except pg.SQLGagal as e:
        if "GAGAL" in str(e):
            log.error("%s", e)
            raise ValidasiGagal(str(e).split("ERROR:")[-1].strip()) from e
        raise
    for p in pesan:
        if p.count("|") == 2:
            kode, nama, detail = p.split("|")
            uji(kode, nama, "sesudah load", True, detail)
    log.info("Transaksi COMMIT: data warehouse (schema dw), data mart (schema mart), dan metadata (schema meta) diperbarui")


# ======================= 6. EKSPOR =======================
MART = ["mart_poin_tim", "mart_poin_pembalap", "mart_hasil_balapan", "mart_kecepatan_mobil"]


def ekspor(tables, out):
    """Ekspor tabel DWH (dari hasil transformasi yang dimuat) dan data mart (dibaca dari database)."""
    data = dict(tables)
    for m in MART:
        data[m] = pg.query_df(f"SELECT * FROM mart.{m}")
    for n, d in data.items():
        d.to_csv(out / f"{n}.csv", index=False, encoding="utf-8-sig")
    with pd.ExcelWriter(out / "F1_DW_2021_2025.xlsx", engine="openpyxl") as xw:
        for n, d in data.items():
            x = d.copy()
            for c in ("Tanggal", "TanggalLahir"):
                if c in x.columns:
                    x[c] = pd.to_datetime(x[c], format="%Y-%m-%d")
            x.to_excel(xw, sheet_name=n[:31], index=False)
            ws = xw.sheets[n[:31]]
            ws.freeze_panes = "A2"
            for col in ws.columns:
                if col[0].value in ("Tanggal", "TanggalLahir"):
                    for c in col[1:]:
                        c.number_format = "yyyy-mm-dd"
                    ws.column_dimensions[col[0].column_letter].width = 13
                else:
                    w = max(len(str(c.value)) if c.value is not None else 0 for c in col)
                    ws.column_dimensions[col[0].column_letter].width = min(max(w + 2, 10), 40)
    log.info("Ekspor: %d CSV dan F1_DW_2021_2025.xlsx ke %s", len(data), out)


# ======================= PROGRAM UTAMA =======================
def jalankan_etl(src, f1db, out, run_id=None, folder_log=None):
    """Menjalankan seluruh ETL. Mengembalikan ringkasan. Error apa pun dilempar ke pemanggil."""
    mulai = datetime.now()
    run_id = run_id or mulai.strftime("%Y%m%d_%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    uji = Uji()
    log.info("==== ETL MyPit run_id=%s | musim %d-%d | PostgreSQL %s:%s/%s ====", run_id, TAHUN_AWAL, TAHUN_AKHIR,
             pg.KONFIG["host"], pg.KONFIG["port"], pg.KONFIG["dbname"])

    with tahap("1. EXTRACT"):
        stg, catatan = extract(src, f1db)
    with tahap("2. STAGING"):
        tulis_staging(stg)
        stg_baca = baca_staging(list(stg))         # transform membaca dari staging, bukan dari CSV
        sidik = hashlib.sha256("".join(sidik_tabel(stg_baca[k]) for k in sorted(stg_baca)).encode()).hexdigest()[:16]
    with tahap("3. TRANSFORM"):
        tables = transform(stg_baca)
    with tahap("4. VALIDASI SEBELUM LOAD"):
        validasi_sebelum_load(tables, stg, stg_baca, uji)
    with tahap("5. LOAD + DATA MART + VALIDASI SESUDAH LOAD (satu transaksi)"):
        load(tables, catatan, uji, run_id, mulai, sidik)
    with tahap("6. EKSPOR CSV/EXCEL"):
        ekspor(tables, out)

    ringkas = pd.DataFrame(catatan)[["file", "baris_mentah", "baris_staging", "dibuang_filter_musim", "nilai_kosong"]]
    if folder_log:
        ringkas.to_csv(Path(folder_log) / f"ringkasan_data_{run_id}.csv", index=False, encoding="utf-8-sig")
    log.info("Ringkasan data per file sumber:\n%s", ringkas.to_string(index=False))
    durasi = (datetime.now() - mulai).total_seconds()
    log.info("==== ETL SELESAI: %d/%d uji lolos, %.2f detik ====", len(uji.hasil), len(uji.hasil), durasi)
    return {"run_id": run_id, "uji": len(uji.hasil), "durasi_detik": round(durasi, 2)}


def siapkan_log(folder_log, run_id):
    """Log ditulis ke layar dan ke file logs/etl_<run_id>.log."""
    folder_log = Path(folder_log)
    folder_log.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%Y-%m-%d %H:%M:%S")
    log.setLevel(logging.INFO)
    log.handlers.clear()
    for h in (logging.StreamHandler(sys.stdout), logging.FileHandler(folder_log / f"etl_{run_id}.log", encoding="utf-8")):
        h.setFormatter(fmt)
        log.addHandler(h)
    return folder_log / f"etl_{run_id}.log"


def argumen(parser=None):
    p = parser or argparse.ArgumentParser(description="ETL MyPit F1 2021-2025 (PostgreSQL)")
    p.add_argument("--sumber", default=str(BASE / "F1_DATASET"), help="folder CSV Kaggle (raw zone internal)")
    p.add_argument("--f1db", default=str(BASE / "f1db_csv"), help="folder CSV F1DB (raw zone eksternal)")
    p.add_argument("--hasil", default=str(BASE / "hasil"), help="folder ekspor CSV/Excel")
    p.add_argument("--log", default=str(BASE / "logs"), help="folder log")
    return p


if __name__ == "__main__":
    a = argumen().parse_args()
    rid = datetime.now().strftime("%Y%m%d_%H%M%S")
    siapkan_log(a.log, rid)
    try:
        jalankan_etl(Path(a.sumber), Path(a.f1db), Path(a.hasil), rid, a.log)
    except Exception as e:
        log.exception("ETL GAGAL: %s. Data lama di database tidak diubah.", e)
        sys.exit(1)
