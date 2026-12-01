# Catatan perubahan dashboard versi 2 (branch `v2`)

Versi 1 = tag `v1.0` di branch `main` (tidak diubah). Setiap perubahan dicatat bersama alasan dan sumbernya.

## Tahap 1 (30 Nov 2026) — perbaikan yang tidak bergantung pada nilai keparahan HE

| No | Perubahan | Alasan / sumber |
|----|-----------|-----------------|
| P1 | Filter Musim: satu klik memilih satu musim saja; pilihan "Semua" untuk 2021–2025 (sebelumnya pilihan ganda yang semua aktif, sehingga klik satu tahun justru mematikannya). Teks bantuan dan Panduan disesuaikan. | Komentar SUS R10; catatan pengembang |
| P2 | Detail tim: kotak "Pilih tim" dipindah dari panel kiri ke halaman; peringkat ditulis "peringkat 4" (bukan "P4"), keterangan "peringkat 1 = juara". "P2" pada kartu Tim teratas dan kalimat insight juga diganti "peringkat 2". Panduan menjelaskan istilah P1/P2. | Komentar SUS R01, R02, R18 |
| P3 | Istilah "Gap ke pole" diganti "Selisih ke waktu tercepat" di kartu, sumbu, tooltip, tabel, perbandingan tim, insight, dan Panduan; istilah resmi tetap disebut di tooltip dan Panduan. | Catatan pengembang |
| P4 | Kursor berubah menjadi tangan pada grafik yang bisa diklik. | Catatan pengembang (fitur klik kurang terlihat) |
| P5 | Ukuran teks kecil dinaikkan (minimum ±11,5–12 px) pada keterangan kartu, label, sumber, dan kartu juara. | Komentar SUS R05 |

## Tahap 2 (1 Des 2026) — perbaikan masalah Heuristic Evaluation M01–M08

Nilai keparahan = rata-rata Form 2 dari E1–E3 (skala 0–4). Tidak ada masalah dengan rata-rata ≥ 2,5; seluruh 8 masalah tetap diperbaiki. Urutan prioritas: rata-rata tertinggi; bila seri, nilai individu tertinggi.

| Prioritas | Masalah | Keparahan (E1, E2, E3 → rata-rata) | Perubahan | Commit |
|---|---|---|---|---|
| 1 | M01 Tren poin – garis tim sulit dibedakan | 1, 3, 2 → 2,00 | Nama tim di ujung garis (tim disorot + 4 teratas; tim lain muncul saat kursor diarahkan ke garisnya) dan pilihan **Warna garis: Sorotan / Warna per tim** | d3a1059 |
| 2 | M03 Ringkasan – bingkai musim hilang saat Semua | 1, 0, 3 → 1,33 | Bingkai merah tampil pada semua musim yang sedang ditampilkan, termasuk saat Semua | 1f96d09 |
| 3 | M05 Detail tim – batang poin per musim tanpa pembeda | 0, 2, 2 → 1,33 | Merah = musim dengan poin terbanyak, hitam = musim lain (dengan legenda); label peringkat tanpa "P" | 11d9ee6 |
| 4 | M06 Kartu hubungan kecepatan–poin (−0,93 dikira buruk) | 2, 0, 2 → 1,33 | Nilai kartu berupa kalimat ("Makin cepat, makin banyak poin"); angka korelasi di keterangan; tooltip dan Panduan menjelaskan arti tanda minus | aa646fb |
| 5 | M04 Legenda kotak, titik bulat | 1, 1, 1 → 1,00 | Simbol legenda grafik sebaran bulat | 75a44af |
| 6 | M02 Panel insight terlalu panjang | 0, 1, 1 → 0,67 | Yang langsung tampil: apa yang terjadi + rekomendasi; mengapa + dampak dilipat ("Lihat alasan dan dampaknya"). Ringkasan: hanya apa yang terjadi, rekomendasi dilipat | 0ee9ea7 |
| 6 | M07 Kartu tidak finis karena mobil rusak/insiden ambigu | 1, 1, 0 → 0,67 | Keterangan menjadi "dari semua hasil balapan" (4 kartu) | 54a0f78 |
| 6 | M08 Grafik tidak finis per tim hanya urut total | 1, 0, 1 → 0,67 | Pilihan **Urutkan menurut: Total tidak finis / Mobil rusak / Insiden**; penyebab terpilih digambar paling kiri | b334bdf |

Tambahan kecil: Panduan "pilih di menu atas" diperbaiki menjadi "menu panel kiri" (navigasi memang di panel kiri).

Pengujian: sintaks lolos (py_compile); fungsi label ujung garis dan urutan M08 diuji dengan data hasil/ (urutan Mobil rusak 2024: Alpine F1 Team teratas, sesuai jawaban acuan B4). Tampilan perlu dicek di localhost:8501 karena Streamlit tidak tersedia di lingkungan pengujian.
Label yang dipakai tugas Set B tetap: nama halaman, "Tampilkan semua musim dan tim", "Pilih tim".
Label yang dipakai tugas Set B tidak diubah: "Tampilkan semua musim dan tim", nama halaman, "Pilih tim".
