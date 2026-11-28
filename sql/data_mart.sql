-- =====================================================================
-- DATA MART MyPit (PostgreSQL) - dibuat ulang otomatis oleh etl_f1.py setiap eksekusi,
-- di dalam transaksi yang sama dengan load data warehouse.
-- Sumber: tabel fakta dan dimensi di schema dw (bukan file mentah).
-- Dipakai oleh dashboard Streamlit (akun dashboard_reader hanya boleh membaca schema mart).
-- Nama kolom diberi tanda kutip agar huruf besar-kecilnya tetap rapi saat dibaca dashboard.
-- Peringkat memakai RANK(): poin sama = peringkat sama.
-- =====================================================================
DROP TABLE IF EXISTS mart.mart_poin_tim, mart.mart_poin_pembalap, mart.mart_hasil_balapan, mart.mart_kecepatan_mobil;

-- ---------------------------------------------------------------------
-- 1. mart_poin_tim -> Halaman Tren Poin (Analisis UTS 1)
--    Satu baris = satu tim pada satu musim. Poin = balapan utama + sprint.
-- ---------------------------------------------------------------------
CREATE TABLE mart.mart_poin_tim (
    "Tahun" INTEGER, "constructorId" INTEGER, "NamaTim" TEXT, "GrupTim" TEXT,
    "PoinBalapan" DOUBLE PRECISION, "PoinSprint" DOUBLE PRECISION, "TotalPoin" DOUBLE PRECISION,
    "Kemenangan" INTEGER, "Podium" INTEGER, "PeringkatTim" INTEGER,
    PRIMARY KEY ("Tahun", "constructorId"));

WITH balapan AS (
    SELECT r.Tahun, f.constructorId, SUM(f.points) AS poin,
           COUNT(*) FILTER (WHERE f.positionOrder = 1) AS menang,
           COUNT(*) FILTER (WHERE f.positionOrder <= 3) AS podium
    FROM dw.fact_results f JOIN dw.dim_race r ON r.raceId = f.raceId
    GROUP BY r.Tahun, f.constructorId),
sprint AS (
    SELECT r.Tahun, f.constructorId, SUM(f.points) AS poin
    FROM dw.fact_sprint_results f JOIN dw.dim_race r ON r.raceId = f.raceId
    GROUP BY r.Tahun, f.constructorId)
INSERT INTO mart.mart_poin_tim
SELECT b.Tahun, b.constructorId, c.NamaTim, c.GrupTim,
       b.poin, COALESCE(s.poin, 0), b.poin + COALESCE(s.poin, 0),
       b.menang, b.podium,
       RANK() OVER (PARTITION BY b.Tahun ORDER BY b.poin + COALESCE(s.poin, 0) DESC)
FROM balapan b
LEFT JOIN sprint s ON s.Tahun = b.Tahun AND s.constructorId = b.constructorId
JOIN dw.dim_constructor c ON c.constructorId = b.constructorId;

-- ---------------------------------------------------------------------
-- 2. mart_poin_pembalap -> Halaman Tren Poin (Analisis UTS 1)
--    Satu baris = satu pembalap pada satu musim. Kolom Tim = semua tim yang dibela pada musim itu.
-- ---------------------------------------------------------------------
CREATE TABLE mart.mart_poin_pembalap (
    "Tahun" INTEGER, "driverId" INTEGER, "NamaPembalap" TEXT, "Kode" TEXT, "Tim" TEXT,
    "PoinBalapan" DOUBLE PRECISION, "PoinSprint" DOUBLE PRECISION, "TotalPoin" DOUBLE PRECISION,
    "Kemenangan" INTEGER, "Podium" INTEGER, "PeringkatPembalap" INTEGER,
    PRIMARY KEY ("Tahun", "driverId"));

WITH balapan AS (
    SELECT r.Tahun, f.driverId, SUM(f.points) AS poin,
           COUNT(*) FILTER (WHERE f.positionOrder = 1) AS menang,
           COUNT(*) FILTER (WHERE f.positionOrder <= 3) AS podium,
           STRING_AGG(DISTINCT c.NamaTim, ', ' ORDER BY c.NamaTim) AS tim
    FROM dw.fact_results f
    JOIN dw.dim_race r ON r.raceId = f.raceId
    JOIN dw.dim_constructor c ON c.constructorId = f.constructorId
    GROUP BY r.Tahun, f.driverId),
sprint AS (
    SELECT r.Tahun, f.driverId, SUM(f.points) AS poin
    FROM dw.fact_sprint_results f JOIN dw.dim_race r ON r.raceId = f.raceId
    GROUP BY r.Tahun, f.driverId)
INSERT INTO mart.mart_poin_pembalap
SELECT b.Tahun, b.driverId, d.NamaPembalap, d.Kode, b.tim,
       b.poin, COALESCE(s.poin, 0), b.poin + COALESCE(s.poin, 0),
       b.menang, b.podium,
       RANK() OVER (PARTITION BY b.Tahun ORDER BY b.poin + COALESCE(s.poin, 0) DESC)
FROM balapan b
LEFT JOIN sprint s ON s.Tahun = b.Tahun AND s.driverId = b.driverId
JOIN dw.dim_driver d ON d.driverId = b.driverId;

-- ---------------------------------------------------------------------
-- 3. mart_hasil_balapan -> Halaman Keandalan dan Detail Tim (Analisis UTS 2)
--    Satu baris = satu pembalap pada satu balapan UTAMA (sama dengan grain fact_results).
--    Kolom penanda 0/1 memudahkan perhitungan jumlah dan persentase di dashboard.
-- ---------------------------------------------------------------------
CREATE TABLE mart.mart_hasil_balapan (
    "resultId" INTEGER PRIMARY KEY, "raceId" INTEGER, "Tahun" INTEGER, "Putaran" INTEGER,
    "NamaBalapan" TEXT, "Tanggal" DATE, "driverId" INTEGER, "NamaPembalap" TEXT,
    "constructorId" INTEGER, "NamaTim" TEXT, "GrupTim" TEXT, "carId" INTEGER, "Chassis" TEXT,
    "engineId" INTEGER, "PemasokMesin" TEXT, "GrupPemasokMesin" TEXT,
    "positionText" TEXT, "positionOrder" INTEGER, "points" DOUBLE PRECISION, "laps" INTEGER,
    "Status" TEXT, "KategoriStatus" TEXT, "Diklasifikasikan" TEXT,
    "Menang" INTEGER, "GagalTeknis" INTEGER, "Insiden" INTEGER, "TidakDiklasifikasikan" INTEGER);

INSERT INTO mart.mart_hasil_balapan
SELECT f.resultId, f.raceId, r.Tahun, r.Putaran, r.NamaBalapan, r.Tanggal,
       f.driverId, d.NamaPembalap, f.constructorId, c.NamaTim, c.GrupTim,
       f.carId, car.Chassis, f.engineId, e.PemasokMesin, e.GrupPemasokMesin,
       f.positionText, f.positionOrder, f.points, f.laps,
       s.Status, s.KategoriStatus, f.Diklasifikasikan,
       (f.positionOrder = 1)::INT, (s.KategoriStatus = 'Teknis')::INT, (s.KategoriStatus = 'Insiden')::INT,
       (f.Diklasifikasikan = 'Tidak')::INT
FROM dw.fact_results f
JOIN dw.dim_race r        ON r.raceId = f.raceId
JOIN dw.dim_driver d      ON d.driverId = f.driverId
JOIN dw.dim_constructor c ON c.constructorId = f.constructorId
JOIN dw.dim_car car       ON car.carId = f.carId
JOIN dw.dim_engine e      ON e.engineId = f.engineId
JOIN dw.dim_status s      ON s.statusId = f.statusId;

-- ---------------------------------------------------------------------
-- 4. mart_kecepatan_mobil -> Halaman Kecepatan vs Hasil (Analisis UTS 3)
--    Satu baris = satu mobil (tim x musim). Di tiap balapan diambil pembalap tim yang paling cepat,
--    lalu dirata-rata per mobil. SelisihPeringkat > 0 berarti hasil poin LEBIH BAIK daripada kecepatannya.
-- ---------------------------------------------------------------------
CREATE TABLE mart.mart_kecepatan_mobil (
    "carId" INTEGER PRIMARY KEY, "Tahun" INTEGER, "NamaTim" TEXT, "GrupTim" TEXT, "Chassis" TEXT,
    "PemasokMesin" TEXT, "GrupPemasokMesin" TEXT,
    "JumlahBalapanTerukur" INTEGER, "GapRataPersen" DOUBLE PRECISION, "KelompokGap" TEXT, "TotalPoin" DOUBLE PRECISION,
    "PeringkatKecepatan" INTEGER, "PeringkatPoin" INTEGER, "SelisihPeringkat" INTEGER);

WITH terbaik AS (
    SELECT carId, raceId, MIN(SelisihKePolePersen) AS gap
    FROM dw.fact_qualifying WHERE SelisihKePolePersen IS NOT NULL
    GROUP BY carId, raceId),
kecepatan AS (
    SELECT carId, COUNT(*) AS n, AVG(gap) AS gap FROM terbaik GROUP BY carId),
poin AS (
    SELECT carId, SUM(points) AS poin FROM (
        SELECT carId, points FROM dw.fact_results
        UNION ALL
        SELECT carId, points FROM dw.fact_sprint_results) AS semua
    GROUP BY carId),
mobil AS (
    SELECT DISTINCT carId, constructorId, engineId FROM dw.fact_results),
gabung AS (
    SELECT car.carId, car.Tahun, car.NamaTim, c.GrupTim, car.Chassis,
           e.PemasokMesin, e.GrupPemasokMesin, k.n, k.gap, p.poin,
           RANK() OVER (PARTITION BY car.Tahun ORDER BY k.gap)       AS rk_cepat,
           RANK() OVER (PARTITION BY car.Tahun ORDER BY p.poin DESC) AS rk_poin
    FROM dw.dim_car car
    JOIN mobil m              ON m.carId = car.carId
    JOIN dw.dim_constructor c ON c.constructorId = m.constructorId
    JOIN dw.dim_engine e      ON e.engineId = m.engineId
    JOIN kecepatan k          ON k.carId = car.carId
    JOIN poin p               ON p.carId = car.carId)
INSERT INTO mart.mart_kecepatan_mobil
SELECT carId, Tahun, NamaTim, GrupTim, Chassis, PemasokMesin, GrupPemasokMesin,
       n, ROUND(gap::NUMERIC, 3),
       CASE WHEN gap <= 0.5 THEN '1. <= 0,5%'
            WHEN gap <= 1.0 THEN '2. 0,5-1%'
            WHEN gap <= 1.5 THEN '3. 1-1,5%'
            WHEN gap <= 2.0 THEN '4. 1,5-2%'
            ELSE '5. > 2%' END,
       poin, rk_cepat, rk_poin, rk_cepat - rk_poin
FROM gabung;
