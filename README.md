# MyPit F1 Data Warehouse (2021–2025) — PostgreSQL

Proyek UAS Kecerdasan Bisnis (Bidang MTI) — Rika Fauliana Rahmi (2410817120017).

MyPit adalah tim balap Formula 1 fiktif. Performance Analysis Department MyPit memakai data hasil balapan
**seluruh tim** musim 2021–2025 sebagai data *benchmarking* untuk menetapkan target dan keputusan strategis
(target kecepatan mobil, prioritas keandalan, pemilihan pemasok mesin). Datanya nyata dan publik;
organisasinya fiktif.

## Arsitektur

```
Sumber (CSV)  ->  Staging  ->  Data Warehouse (dw)  ->  Data Mart (mart)  ->  Dashboard Streamlit
                                  + Metadata (meta)
```

Semua lapisan berada di satu database PostgreSQL **`mypit_dw`**, dipisah per *schema*:

| Schema | Isi | Siapa yang boleh mengakses |
|---|---|---|
| `staging` | 16 tabel hasil extract, apa adanya (belum ditransformasi) | hanya `etl_engineer` |
| `dw` | **Inti data warehouse**: 6 dimensi + 3 fakta (galaxy schema) | `etl_engineer` (tulis), `data_analyst` (baca) |
| `mart` | 4 data mart untuk dashboard | `etl_engineer` (tulis), `data_analyst` dan `dashboard_reader` (baca) |
| `meta` | Metadata: `etl_run_log`, `etl_validasi_log`, `etl_sumber_log`, `meta_lineage` | `etl_engineer` (tulis), `data_analyst` (baca), `dashboard_reader` (hanya `etl_run_log`) |

## RBAC (Role-Based Access Control)

| Role | Dipakai oleh | Hak akses |
|---|---|---|
| `postgres` | DBA | Superuser: setup database, pemeliharaan |
| `etl_engineer` | Pipeline ETL (Data Engineer) | Pemilik semua schema: baca + tulis |
| `data_analyst` | Analis Performance Analysis Dept. | Hanya membaca `dw`, `mart`, `meta` |
| `dashboard_reader` | Koneksi dashboard Streamlit (stakeholder) | Hanya membaca `mart` + `meta.etl_run_log` |

Hak akses diuji dengan `python uji_rbac.py` (14 skenario; bukti tersimpan di `logs/uji_rbac_*.txt`).

## Struktur folder

```
F1_UAS/
├── F1_DATASET/              Raw zone internal: CSV asli Kaggle (jtrotman/formula-1-race-data), tidak diubah
├── f1db_csv/                Raw zone eksternal: CSV asli F1DB v2026.17.0 (CC BY 4.0), tidak diubah
├── sql/setup_database.sql   Role, database, schema, hak akses (dijalankan sekali oleh setup_database.py)
├── sql/data_mart.sql        Definisi 4 data mart
├── pg.py                    Lapisan akses PostgreSQL (lewat psql, pg_dump, pg_restore)
├── setup_database.py        Setup awal database + simpan password etl_engineer ke pgpass
├── etl_f1.py                ETL: extract -> staging -> transform -> validasi -> load (1 transaksi) -> ekspor
├── backup.py                Backup pg_dump + pemeriksaan + retensi 4 file
├── pulihkan_backup.py       Restore pg_restore (disaster recovery)
├── run_pipeline.py          Runner terjadwal: backup -> ETL (berbasis dependensi, dengan coba ulang)
├── run_pipeline.bat         Dipanggil Windows Task Scheduler
├── scheduler/daftar_jadwal.ps1   Mendaftarkan jadwal Senin 02:00 ke Task Scheduler
├── uji_rbac.py              Uji hak akses setiap role
├── uji_data_rusak.py        Uji validasi: data sumber sengaja dirusak, ETL harus berhenti dan data lama utuh
├── uji_pemulihan.py         Uji pemulihan: tabel fakta dihapus lalu dipulihkan dari backup terbaru
├── salin_ke_cloud.py        Menyalin data mart ke PostgreSQL online (Neon) untuk dashboard yang di-deploy
├── analisis_sql.py          Query tiga analisis langsung ke schema dw
├── dashboard_streamlit.py   Dashboard BI (5 halaman, 12 KPI) yang membaca data mart dengan role dashboard_reader
├── insight.py               Perhitungan KPI dan kalimat insight otomatis untuk dashboard
├── analisis_sus.py          Analisis skor SUS sesi 1 dan 2 (statistik dan grafik per responden)
├── evaluasi/                Ekspor jawaban SUS (kode responden anonim), skor_sus.csv, grafik
├── docs/diagram/            Gambar diagram arsitektur, galaxy schema, storage, dan wireframe
├── assets/                  Logo MyPit dan ilustrasi SVG (buatan sendiri); tim/ = logo tim, pembalap/ = foto
│                            pembalap (opsional); sumber gambar di assets/SUMBER_GAMBAR.md
├── .streamlit/              Tema dashboard (config.toml); secrets.toml berisi password, tidak di-upload
├── hasil/                   Ekspor CSV dan Excel                                     [dibuat otomatis]
├── logs/                    Log tiap eksekusi, riwayat_eksekusi.csv, bukti uji RBAC  [dibuat otomatis]
└── backup/                  File backup .dump                                        [dibuat otomatis]
```

## Prasyarat

1. **PostgreSQL** (versi 15 atau lebih baru) dengan komponen *Command Line Tools* (psql, pg_dump, pg_restore).
2. **Python 3.11** + library: `pip install -r requirements.txt` (pandas, openpyxl, streamlit, psycopg; scipy dan matplotlib untuk `analisis_sus.py`). Pipeline ETL,
   backup, dan restore memakai klien resmi PostgreSQL (psql, pg_dump, pg_restore). Library `psycopg` hanya dipakai
   dashboard bila psql tidak tersedia, yaitu saat di-deploy ke Streamlit Community Cloud.

## Cara menjalankan

| Langkah | Perintah | Kapan |
|---|---|---|
| 1. Setup database, role, dan hak akses | `python setup_database.py` | Sekali saja |
| 2. Jalankan pipeline (backup lalu ETL) | `python run_pipeline.py` atau klik dua kali `run_pipeline.bat` | Kapan saja / terjadwal |
| 3. Uji hak akses (RBAC) | `python uji_rbac.py` | Untuk bukti dan demo |
| 4. Daftarkan jadwal mingguan | `powershell -ExecutionPolicy Bypass -File scheduler\daftar_jadwal.ps1` | Sekali saja |
| 5. Jalankan dashboard | `streamlit run dashboard_streamlit.py` | Kapan saja |
| Lihat hasil analisis | `python analisis_sql.py` | Kapan saja |
| Backup manual | `python backup.py` | Kapan saja |
| Pulihkan dari backup terbaru | `python pulihkan_backup.py` | Bila data rusak/hilang |
| Uji validasi dengan data rusak | `python uji_data_rusak.py` | Untuk bukti; memakai database salinan `mypit_uji` (dipulihkan dari backup), bukan `mypit_dw` |
| Uji pemulihan backup | `python uji_pemulihan.py` | Untuk bukti; memakai database salinan `mypit_uji`, bukan `mypit_dw` |

`setup_database.py` menyimpan password `etl_engineer` di file *pgpass* milik pengguna Windows
(`%APPDATA%\postgresql\pgpass.conf`), sehingga pipeline terjadwal bisa login tanpa password tertulis di kode
atau di GitHub. Pengaturan koneksi lain (host, port) dapat diubah lewat environment variable `MYPIT_PG_*`
(lihat `pg.py`).

## Alur pipeline

```
Task Scheduler (Senin 02:00, satu pemicu)
  └─ run_pipeline.py
       [1] BACKUP pg_dump + periksa isi file ──gagal──> berhenti (ETL tidak dijalankan)
            │ berhasil (langsung lanjut, tanpa jeda)
       [2] ETL  etl_f1.py
            1. EXTRACT    16 CSV, catat jumlah baris dan SHA-256 tiap file, filter musim 2021–2025
            2. STAGING    simpan ke schema staging; transform membaca dari sini
            3. TRANSFORM  aturan T1–T12
            4. VALIDASI   13 uji (V01–V13)      ──gagal──> berhenti, database tidak disentuh
            5. LOAD       SATU TRANSAKSI: tabel dw dibuat ulang + COPY data + data mart + uji V14–V17
                          + metadata. Gagal di langkah mana pun -> ROLLBACK, data lama tetap utuh
            6. EKSPOR     CSV dan Excel
       Catat: logs/etl_<run_id>.log, logs/riwayat_eksekusi.csv, tabel meta.* di database
```

## Aturan transformasi

| Kode | Kategori | Aturan |
|---|---|---|
| T1 | Cleaning | Filter musim 2021–2025 lewat tabel races |
| T2 | Cleaning | `\N` dibaca sebagai kosong; spasi awal/akhir teks dipotong |
| T3 | Cleaning | Dimensi hanya berisi baris yang dipakai; atribut sirkuit digabung ke dim_race |
| T4 | Standardisasi | USA/UK/UAE → nama negara lengkap |
| T5 | Standardisasi | Waktu kualifikasi m:ss.xxx → milidetik |
| T6 | Standardisasi | Nama kolom bahasa Indonesia; TURBOCHARGED_HYBRID → Turbo Hybrid |
| T7 | Enrichment | Diklasifikasikan (Ya/Tidak) dari positionText |
| T8 | Enrichment | WaktuTerbaikMs dan SelisihKePolePersen |
| T9 | Enrichment | NamaPembalap; GrupTim (tim yang berganti nama disatukan) |
| T10 | Integrasi | Pemetaan tim ke F1DB; carId dan engineId (surrogate key) |
| **T11** | Enrichment (UAS) | **KategoriStatus**: Finis / Teknis / Insiden / Diskualifikasi / Lainnya |
| **T12** | Standardisasi (UAS) | **GrupPemasokMesin**: Honda, RBPT, Honda RBPT → Honda RBPT |

Aturan T11 (ditetapkan Data Steward): kategori ditentukan dari teks status, bukan tebakan penyebab.
Status yang penyebabnya tidak jelas (Retired, Withdrew, Illness, Puncture) masuk "Lainnya". Status baru yang
belum terdaftar membuat uji V10 gagal, sehingga harus diklasifikasikan dulu sebelum data dimuat.

Catatan PostgreSQL: nama kolom tanpa tanda kutip disimpan dalam huruf kecil (mis. `NamaTim` → `namatim`)
di schema `dw`. Kolom data mart diberi tanda kutip agar tetap `NamaTim` saat dibaca dashboard.

## Uji validasi (17)

| Kode | Uji | Tahap |
|---|---|---|
| V01 | Staging lengkap (jumlah baris extract = staging) | sebelum load |
| V02 | Kunci asing fakta cocok dengan dimensi | sebelum load |
| V03 | Setiap baris fakta punya mobil dan mesin | sebelum load |
| V04 | Tidak ada pembalap ganda pada balapan yang sama | sebelum load |
| V05 | Tepat satu pemenang per balapan (utama dan sprint) | sebelum load |
| V06 | Satu mobil per tim per musim, chassis dan mesin terisi | sebelum load |
| V07 | Semua mobil dan mesin terpakai | sebelum load |
| V08 | Selisih ke pole ≥ 0 dan tiap balapan punya waktu pole | sebelum load |
| V09 | Standardisasi negara dan GrupTim | sebelum load |
| V10 | Setiap status punya KategoriStatus (T11) | sebelum load |
| V11 | Setiap mesin punya GrupPemasokMesin (T12) | sebelum load |
| V12 | Poin pembalap = klasemen akhir pembalap (110 kombinasi) | sebelum load |
| V13 | Poin tim = klasemen akhir konstruktor (50 kombinasi) | sebelum load |
| V14 | Semua tabel dw dan mart terbentuk dengan primary key (13 tabel) | sesudah load, dalam transaksi |
| V15 | Kunci asing ditegakkan PostgreSQL (17 constraint FK aktif) | sesudah load, dalam transaksi |
| V16 | Jumlah baris di database = hasil transformasi | sesudah load, dalam transaksi |
| V17 | Data mart cocok dengan tabel fakta | sesudah load, dalam transaksi |

## Penanganan kesalahan (sudah diuji)

| Skenario | Deteksi | Tindakan otomatis | Hasil uji |
|---|---|---|---|
| File CSV sumber hilang | FileNotFoundError | Coba ulang 3× tiap 5 menit, lalu berhenti | Data lama utuh |
| Data ganda dari sumber | V04 | Berhenti, tidak dicoba ulang | Data lama utuh |
| Poin sumber rusak | V12 (109/110 cocok) | Berhenti | Data lama utuh |
| Status baru belum diklasifikasikan | V10 | Berhenti; Data Steward menambah aturan T11 | Data lama utuh |
| Data mart salah hitung | V17 (di dalam transaksi) | ROLLBACK seluruh load | Data lama utuh, termasuk tabel dw yang sempat dibuat ulang |
| Server PostgreSQL mati | KoneksiGagal | Coba ulang 3×, lalu berhenti dengan petunjuk | Data lama utuh |
| Password salah | AutentikasiGagal | Berhenti (tidak dicoba ulang) dengan petunjuk | Data lama utuh |
| Tabel terhapus / data rusak | — | `python pulihkan_backup.py` | Data kembali identik, hak akses tetap 14/14 |
| Laptop mati pukul 02:00 | Task Scheduler | StartWhenAvailable: jalan saat laptop menyala | — |

## Backup dan pemulihan

- **Frekuensi:** setiap eksekusi pipeline (mingguan), sebelum ETL. Retensi 4 file terakhir.
- **Format:** `pg_dump -Fc` (struktur + data + hak akses). Setiap file diperiksa dengan `pg_restore --list`.
- **Lokasi:** `backup/` (bawaan), dapat diarahkan ke disk eksternal lewat `FOLDER_BACKUP` di `run_pipeline.bat`.
- **RPO:** schema `dw` dan `mart` tidak kehilangan data, karena dapat dibangun ulang penuh dari raw zone (tidak pernah
  diubah) dengan `python run_pipeline.py`. Schema `meta` (riwayat eksekusi): maksimal satu minggu (satu periode jadwal).
- **RTO:** target maksimal 1 jam. Pemulihan dari backup atau pembangunan ulang lewat ETL hanya butuh beberapa detik;
  sisanya waktu deteksi dan tindakan Data Engineer.

## Menjalankan dashboard

1. Salin `.streamlit/secrets.toml.contoh` menjadi `.streamlit/secrets.toml`, lalu isi password `dashboard_reader`.
   File ini tercantum di `.gitignore` sehingga tidak ikut ter-upload.
2. Jalankan `streamlit run dashboard_streamlit.py`, lalu buka `http://localhost:8501`.

Dashboard hanya membaca schema `mart` (dan `meta.etl_run_log` untuk waktu pembaruan data) dengan role
`dashboard_reader`, sehingga tidak dapat mengubah data warehouse.

## Deploy dashboard (Streamlit Community Cloud + Neon)

Streamlit Community Cloud tidak dapat membaca PostgreSQL di laptop, sehingga data mart disalin ke PostgreSQL
online (Neon, paket gratis). Yang disalin hanya 4 tabel `mart` dan `meta.etl_run_log`; schema `staging` dan `dw`
tetap di laptop.

1. Buat project Neon dengan versi PostgreSQL yang sama dengan laptop (18).
2. Jalankan `python salin_ke_cloud.py`, tempel connection string Neon, lalu isi password baru `dashboard_reader`.
   Skrip memuat data dalam satu transaksi, membuat role `dashboard_reader` (hanya baca), lalu memeriksa jumlah
   baris, hak akses, dan kesamaan isi data sel per sel. Ringkasan tersimpan di `logs/salin_cloud_<waktu>.txt`.
3. Di Streamlit Community Cloud, isi *Settings → Secrets* dengan teks yang ditampilkan skrip
   (`dashboard_reader_password` dan bagian `[database]`).

Selama evaluasi MTI (heuristic evaluation dan SUS), data di Neon tidak diperbarui agar semua responden melihat
data yang sama. Data online diperbarui dengan menjalankan ulang `salin_ke_cloud.py` setelah ETL.

## Sumber data

- **Internal (skenario):** Formula 1 Race Data, jtrotman, Kaggle — https://www.kaggle.com/datasets/jtrotman/formula-1-race-data
- **Eksternal:** F1DB v2026.17.0 — https://github.com/f1db/f1db (CC BY 4.0)

Catatan: file sumber juga memuat musim 2026. Data itu sengaja tidak dipakai karena berada di luar cakupan
(filter T1). Untuk memperluas cakupan, ubah `TAHUN_AKHIR` di `etl_f1.py` dan lengkapi pemetaan tim baru di `MAP_F1DB`.
