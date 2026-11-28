"""Menjalankan tiga analisis UTS langsung dari data warehouse PostgreSQL (schema dw).
Pemakaian:  python analisis_sql.py"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pg  # noqa: E402

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 20)


def tampil(judul, sql):
    print("\n=== " + judul + " ===")
    print(pg.query_df(sql).to_string(index=False))


# Analisis 1 - Tren poin tim per musim (poin balapan + poin sprint, dua tabel fakta digabung dengan UNION ALL)
tampil("1. Total poin tim per musim (balapan + sprint)", """
WITH semua AS (
    SELECT raceId, constructorId, points FROM dw.fact_results
    UNION ALL
    SELECT raceId, constructorId, points FROM dw.fact_sprint_results)
SELECT r.Tahun, c.NamaTim, SUM(s.points) AS TotalPoin
FROM semua s
JOIN dw.dim_race r        ON r.raceId = s.raceId
JOIN dw.dim_constructor c ON c.constructorId = s.constructorId
GROUP BY r.Tahun, c.NamaTim
ORDER BY r.Tahun, TotalPoin DESC;
""")

# Analisis 2a - Seberapa sering tidak diklasifikasikan per tim (balapan utama)
tampil("2a. Persen tidak diklasifikasikan per tim (GrupTim: tim yang berganti nama disatukan)", """
SELECT c.GrupTim AS Tim,
       COUNT(*) AS JumlahBaris,
       COUNT(*) FILTER (WHERE f.Diklasifikasikan = 'Tidak') AS TidakDiklasifikasikan,
       ROUND(100.0 * COUNT(*) FILTER (WHERE f.Diklasifikasikan = 'Tidak') / COUNT(*), 1) AS Persen
FROM dw.fact_results f
JOIN dw.dim_constructor c ON c.constructorId = f.constructorId
GROUP BY c.GrupTim
ORDER BY Persen DESC;
""")

# Analisis 2b - Penyebab terbanyak
tampil("2b. Lima penyebab tidak diklasifikasikan terbanyak", """
SELECT s.Status, COUNT(*) AS Jumlah
FROM dw.fact_results f
JOIN dw.dim_status s ON s.statusId = f.statusId
WHERE f.Diklasifikasikan = 'Tidak'
GROUP BY s.Status
ORDER BY Jumlah DESC
LIMIT 5;
""")

# Analisis 2c - Keandalan per pemasok mesin (dim_engine)
tampil("2c. Persen tidak diklasifikasikan per pemasok mesin", """
SELECT e.PemasokMesin,
       COUNT(*) AS JumlahBaris,
       COUNT(*) FILTER (WHERE f.Diklasifikasikan = 'Tidak') AS TidakDiklasifikasikan,
       ROUND(100.0 * COUNT(*) FILTER (WHERE f.Diklasifikasikan = 'Tidak') / COUNT(*), 1) AS Persen
FROM dw.fact_results f
JOIN dw.dim_engine e ON e.engineId = f.engineId
GROUP BY e.PemasokMesin
ORDER BY Persen DESC;
""")

# Analisis 2d (UAS) - Kategori penyebab (T11) dan keandalan per grup pemasok mesin (T12)
tampil("2d. Tingkat gagal teknis dan insiden per grup pemasok mesin (KategoriStatus)", """
SELECT e.GrupPemasokMesin,
       COUNT(*) AS JumlahEntri,
       COUNT(*) FILTER (WHERE s.KategoriStatus = 'Teknis') AS GagalTeknis,
       ROUND(100.0 * COUNT(*) FILTER (WHERE s.KategoriStatus = 'Teknis') / COUNT(*), 1) AS PersenTeknis,
       COUNT(*) FILTER (WHERE s.KategoriStatus = 'Insiden') AS Insiden,
       ROUND(100.0 * COUNT(*) FILTER (WHERE s.KategoriStatus = 'Insiden') / COUNT(*), 1) AS PersenInsiden
FROM dw.fact_results f
JOIN dw.dim_engine e ON e.engineId = f.engineId
JOIN dw.dim_status s ON s.statusId = f.statusId
GROUP BY e.GrupPemasokMesin
ORDER BY PersenTeknis DESC;
""")

# Analisis 3 - Kecepatan mobil (fact_qualifying) vs peringkat poin (fact_results + fact_sprint_results), digabung lewat dim_car
tampil("3. Peringkat kecepatan mobil vs peringkat poin (musim 2021-2025)", """
WITH terbaik AS (               -- di tiap balapan, ambil pembalap tim yang paling cepat
    SELECT carId, raceId, MIN(SelisihKePolePersen) AS gap
    FROM dw.fact_qualifying WHERE SelisihKePolePersen IS NOT NULL
    GROUP BY carId, raceId),
kecepatan AS (SELECT carId, AVG(gap) AS GapRata FROM terbaik GROUP BY carId),
poin AS (
    SELECT carId, SUM(points) AS TotalPoin FROM (
        SELECT carId, points FROM dw.fact_results
        UNION ALL
        SELECT carId, points FROM dw.fact_sprint_results) AS semua
    GROUP BY carId)
SELECT car.Tahun, car.NamaTim, car.Chassis, ROUND(k.GapRata::NUMERIC, 3) AS GapRataPersen,
       RANK() OVER (PARTITION BY car.Tahun ORDER BY k.GapRata)        AS PeringkatKecepatan,
       RANK() OVER (PARTITION BY car.Tahun ORDER BY p.TotalPoin DESC) AS PeringkatPoin,
       p.TotalPoin
FROM dw.dim_car car
JOIN kecepatan k ON k.carId = car.carId
JOIN poin p      ON p.carId = car.carId
ORDER BY car.Tahun, PeringkatKecepatan;
""")
