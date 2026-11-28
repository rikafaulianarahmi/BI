-- =====================================================================
-- SETUP DATABASE MyPit (dijalankan SEKALI oleh DBA dengan akun postgres, lewat setup_database.py)
-- Membuat: 3 role (RBAC), database mypit_dw, 4 schema, dan hak akses.
-- Password role dibaca dari environment variable (tidak ditulis di file ini).
-- =====================================================================
\set ON_ERROR_STOP on
\getenv pw_etl MYPIT_PW_ETL
\getenv pw_analyst MYPIT_PW_ANALYST
\getenv pw_dashboard MYPIT_PW_DASHBOARD

-- 1. ROLE (RBAC)
--    etl_engineer     : menjalankan pipeline; pemilik semua schema (baca + tulis)
--    data_analyst     : membaca data warehouse inti, data mart, dan metadata (tidak bisa mengubah)
--    dashboard_reader : akun dashboard Streamlit; hanya membaca data mart (+ riwayat eksekusi untuk info "data terakhir diperbarui")
--    (DBA memakai akun bawaan postgres)
SELECT format('CREATE ROLE %I LOGIN', r) FROM unnest(ARRAY['etl_engineer','data_analyst','dashboard_reader']) AS r
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) \gexec
SELECT format('ALTER ROLE etl_engineer PASSWORD %L', :'pw_etl') \gexec
SELECT format('ALTER ROLE data_analyst PASSWORD %L', :'pw_analyst') \gexec
SELECT format('ALTER ROLE dashboard_reader PASSWORD %L', :'pw_dashboard') \gexec

-- 2. DATABASE
SELECT 'CREATE DATABASE mypit_dw OWNER etl_engineer ENCODING ''UTF8'' TEMPLATE template0'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'mypit_dw') \gexec
REVOKE ALL ON DATABASE mypit_dw FROM PUBLIC;
GRANT CONNECT ON DATABASE mypit_dw TO etl_engineer, data_analyst, dashboard_reader;

\connect mypit_dw

-- 3. SCHEMA (lapisan arsitektur: Staging -> Data Warehouse -> Data Mart, + Metadata)
REVOKE ALL ON SCHEMA public FROM PUBLIC;
CREATE SCHEMA IF NOT EXISTS staging AUTHORIZATION etl_engineer;   -- data hasil extract, belum ditransformasi
CREATE SCHEMA IF NOT EXISTS dw      AUTHORIZATION etl_engineer;   -- inti data warehouse: 6 dimensi + 3 fakta
CREATE SCHEMA IF NOT EXISTS mart    AUTHORIZATION etl_engineer;   -- 4 data mart untuk dashboard
CREATE SCHEMA IF NOT EXISTS meta    AUTHORIZATION etl_engineer;   -- metadata: log eksekusi, hasil uji, lineage

-- 4. HAK AKSES
--    staging hanya untuk etl_engineer (pemilik); tidak ada GRANT untuk role lain.
GRANT USAGE ON SCHEMA dw, mart, meta TO data_analyst;
GRANT USAGE ON SCHEMA mart, meta TO dashboard_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA dw, mart, meta TO data_analyst;
GRANT SELECT ON ALL TABLES IN SCHEMA mart TO dashboard_reader;
-- Tabel dibuat ulang setiap ETL berjalan, jadi hak akses juga diberikan otomatis untuk tabel baru:
ALTER DEFAULT PRIVILEGES FOR ROLE etl_engineer IN SCHEMA dw, mart, meta GRANT SELECT ON TABLES TO data_analyst;
ALTER DEFAULT PRIVILEGES FOR ROLE etl_engineer IN SCHEMA mart GRANT SELECT ON TABLES TO dashboard_reader;

SELECT 'Setup selesai: database mypit_dw, schema staging/dw/mart/meta, role etl_engineer/data_analyst/dashboard_reader' AS hasil;
