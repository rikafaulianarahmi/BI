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
| 1 | M01 Tren poin – garis tim sulit dibedakan | 1, 3, 2 → 2,00 | Nama tim di ujung garis (tim disorot + 4 teratas; tim lain muncul saat kursor diarahkan ke garisnya) dan pilihan **Warna garis: Sorotan / Warna per tim**. Mode Warna per tim memakai warna identitas tim sesuai saran E2; warna yang mirip dibedakan dengan nada (Red Bull biru tua, Racing Bulls biru keunguan, Williams biru muda; Aston Martin hijau tua, Sauber hijau terang) | d3a1059, 70e2a7c, 61db446 |
| 2 | M03 Ringkasan – bingkai musim hilang saat Semua | 1, 0, 3 → 1,33 | Bingkai merah tampil pada semua musim yang sedang ditampilkan, termasuk saat Semua | 1f96d09 |
| 3 | M05 Detail tim – batang poin per musim tanpa pembeda | 0, 2, 2 → 1,33 | Merah = musim dengan poin terbanyak, hitam = musim lain (dengan legenda); label peringkat tanpa "P" | 11d9ee6 |
| 4 | M06 Kartu hubungan kecepatan–poin (−0,93 dikira buruk) | 2, 0, 2 → 1,33 | Nilai kartu berupa kalimat ("Makin cepat, makin banyak poin"); angka korelasi di keterangan; tooltip dan Panduan menjelaskan arti tanda minus | aa646fb |
| 5 | M04 Legenda kotak, titik bulat | 1, 1, 1 → 1,00 | Simbol legenda grafik sebaran bulat | 75a44af |
| 6 | M02 Panel insight terlalu panjang | 0, 1, 1 → 0,67 | Setiap bagian insight berada di kotak berukuran sama (tinggi tetap); teks panjang dibaca dengan menggulir di dalam kotak, sehingga panel tidak memanjang. Versi awal (bagian dilipat, 0ee9ea7) diganti atas permintaan peneliti dan sejalan dengan saran SUS R01, R17 | 0ee9ea7, b15489e |
| 6 | M07 Kartu tidak finis karena mobil rusak/insiden ambigu | 1, 1, 0 → 0,67 | Keterangan menjadi "dari semua hasil balapan" (4 kartu) | 54a0f78 |
| 6 | M08 Grafik tidak finis per tim hanya urut total | 1, 0, 1 → 0,67 | Pilihan **Urutkan menurut: Total tidak finis / Mobil rusak / Insiden**; penyebab terpilih digambar paling kiri | b334bdf |

Tambahan kecil: Panduan "pilih di menu atas" diperbaiki menjadi "menu panel kiri" (navigasi memang di panel kiri).

Pengujian: sintaks lolos (py_compile); fungsi label ujung garis dan urutan M08 diuji dengan data hasil/ (urutan Mobil rusak 2024: Alpine F1 Team teratas, sesuai jawaban acuan B4). Tampilan perlu dicek di localhost:8501 karena Streamlit tidak tersedia di lingkungan pengujian.
Label yang dipakai tugas Set B tetap: nama halaman, "Tampilkan semua musim dan tim", "Pilih tim".
Label yang dipakai tugas Set B tidak diubah: "Tampilkan semua musim dan tim", nama halaman, "Pilih tim".


## Tahap 3 (1 Des 2026) — masukan responden SUS sesi 1 dan perbaikan tampilan

| No | Perubahan | Sumber |
|----|-----------|--------|
| P6 | "Panduan dan istilah" dibuka sebagai jendela popup (sebelumnya bagian lipat di panel kiri yang sempit) | SUS R05, R19 |
| P7 | Kotak insight berukuran sama dengan gulir di dalam kotak (lihat M02) | SUS R01, R17, R19 |
| P8 | Baris sumber menampilkan nama yang mudah dibaca ("Sumber data: Poin tim per musim"); nama tabel data mart dan kolom muncul saat kursor diarahkan ke ikon ⓘ, sehingga angka tetap dapat ditelusuri | SUS R05 |
| P9 | Tim yang disorot tampil sebagai lencana merah di kepala halaman (sebelumnya teks kecil) | SUS R13 |
| P10 | Grafik di Ringkasan diperbesar (tinggi 260 → 300 px) | SUS R05 |
| P11 | Petunjuk penggunaan singkat di bawah kepala Ringkasan (dihapus lagi di tahap 6 atas permintaan peneliti; petunjuk penggunaan tetap tersedia di jendela Panduan dan istilah) | SUS R08, R19 |
| P12 | Logo ikon saat panel kiri ditutup tidak lagi terpotong | Catatan peneliti |

Sudah ditangani di tahap 1: filter musim satu klik (R10), kotak Pilih tim di halaman Detail tim (R18), istilah peringkat tanpa P1/P2 (R01, R02), ukuran teks kecil (R05).

Tidak ditindaklanjuti, beserta alasannya:
- Mode gelap (R05): seluruh warna kartu, grafik, dan teks dirancang untuk latar terang; mode gelap memerlukan palet kedua dan pengujian kontras ulang, tidak sebanding dengan sisa waktu.
- Foto pembalap dan logo tim (R05): gambar tersebut milik pihak lain (hak cipta dan merek dagang). Dashboard sudah mendukung gambar berlisensi bila ditaruh di assets/pembalap/ dan assets/tim/; tanpa gambar, dashboard memakai monogram.
- Waktu muat lama (R05): terutama berasal dari basis data Neon yang "tidur" saat tidak dipakai (cold start) pada paket gratis; hasil kueri sudah di-cache 10 menit.
- Hierarki visual sulit diikuti (R06): ditangani sebagian lewat petunjuk penggunaan, kotak insight yang seragam, dan grafik Ringkasan yang lebih besar.
- Sulit mengingat tugas (R04): berkaitan dengan cara tugas diberikan, bukan dengan dashboard.

Pengujian tahap 3: dashboard lokal (localhost:8501) dibuka lewat browser pada 1440×900: kotak insight Ringkasan 6 kotak sama (273×118 px), halaman Keandalan 4 kotak sama (224×136 px) dengan gulir; popup Panduan terbuka dan tertutup; lencana "Tim disorot: Ferrari" tampil; mode Warna per tim menampilkan 10 warna; logo ikon "MP" utuh saat panel kiri ditutup; tidak ada error di console.

## Tahap 4 (1 Des 2026) — polesan desain atas permintaan peneliti

| No | Perubahan |
|----|-----------|
| D1 | Saat panel kiri ditutup, logo tampil sebagai tulisan "MyPit" utuh (versi latar terang: "My" gelap, "Pit" merah) di atas bilah atas semi-transparan |
| D2 | Arti kelompok penyebab tidak finis (Mobil rusak, Insiden, Lainnya) ditampilkan di halaman Keandalan, di tooltip grafik, di catatan grafik Ringkasan, dan di Panduan; "Lainnya" = mundur tanpa rincian, mengundurkan diri, didiskualifikasi, pembalap sakit, bobot mobil kurang, ban bocor |
| D3 | Jendela Panduan lebih kecil (lebar sedang) dengan kepala bergradasi, dua tab (Cara memakai, Istilah F1), dan butir berupa kartu bernomor |
| D4 | Latar halaman bergradasi merah–putih; kepala halaman bergradasi gelap–merah; panel kiri bergradasi; kartu KPI, panel insight, kartu juara, grafik, dan tabel bergaya kartu putih berbayang dengan sudut membulat; kartu yang disorot berlatar merah sangat muda |

Warna data tidak berubah (merah = sorotan, hitam = data utama, abu-abu = pembanding). Pengujian: dashboard lokal dibuka lewat browser pada 1440×900 dan 800×500; tidak ada error di console.

## Tahap 5 (1 Des 2026) — perbaikan tata letak dan kartu insight bolak-balik

| No | Perubahan |
|----|-----------|
| D5 | Gradasi latar juga dipasang pada bilah atas (keduanya menempel pada layar), sehingga bagian atas halaman tidak tampak terpotong |
| D6 | Kartu grafik dipasang pada wadah luar grafik, sehingga lebar grafik dihitung dari ruang di dalam kartu dan grafik tidak keluar dari kotaknya |
| D7 | Panel insight menjadi kartu bolak-balik (flip card): sisi depan = insight (Ringkasan: apa yang terjadi; halaman analisis: apa yang terjadi, mengapa, dampak), sisi belakang = rekomendasi; kartu berbalik saat kursor diarahkan atau kartu difokus/disentuh. Menggantikan kotak bergulir (M02) atas permintaan peneliti |
| D8 | Ringkasan: judul, kartu KPI, dan catatan ketiga analisis disusun dalam satu grid, lalu grafik, lalu kartu insight dalam satu grid, sehingga semua kartu sejajar pada setiap lebar layar dan setiap pilihan musim |
| D9 | Keandalan, Kecepatan vs hasil, dan Tren poin disusun per baris (judul, pilihan, grafik) sehingga grafik kiri dan kanan sejajar; kedua grafik Keandalan dibuat sama tinggi. Tab pertama Tren poin kini berisi grafik tren tim dan pembalap teratas ("Tren poin tim dan pembalap") |
| D10 | Tabel peringkat kecepatan vs poin dan tabel pembalap di Detail tim: lebar kolom tetap agar semua kolom muat tanpa gulir ke samping |

Pengujian otomatis lewat browser (lebar 1280, 1366, 1440, 1920; musim Semua dan 2023; kelima halaman): tidak ada grafik yang keluar dari kartunya, tidak ada elemen yang melewati lebar halaman, tidak ada isi kartu KPI yang meluap, tidak ada tabel yang bergulir ke samping, tidak ada error Python; kartu KPI, kartu insight, dan grafik pada satu baris memiliki posisi atas yang sama.


## Tahap 6 (1 Des 2026) — tata letak lebih lega dan polesan lanjutan (permintaan peneliti; acuan gaya: dashboard contoh yang diberikan peneliti)

| No | Perubahan |
|----|-----------|
| D11 | Kotak "Cara memakai" di Ringkasan dihapus; petunjuk penggunaan tetap ada di jendela Panduan dan istilah |
| D12 | Ringkasan disusun menjadi tiga pita (satu per analisis): dua kartu KPI di kiri setinggi kartu grafik yang lebar di kanan, lalu kartu insight selebar halaman. Grafik tren di Ringkasan kini juga menampilkan nama tim di ujung garis |
| D13 | Halaman Tren poin, Keandalan, dan Kecepatan vs hasil: setiap grafik dan tabel memakai lebar penuh (bertumpuk), sehingga tidak terhimpit walau panel kiri terbuka; tabel peringkat memakai judul kolom lengkap |
| D14 | Panel kiri lebih ramping (272 px) |
| D15 | Bilah atas transparan, sehingga isi halaman bergulir sampai tepi atas layar tanpa terpotong |
| D16 | Tulisan petunjuk "Arahkan kursor…" pada kartu insight dihapus |
| D17 | Waktu "Data diperbarui" dan sumber data dipindah dari kepala setiap halaman ke bagian bawah panel kiri |
| D18 | Kartu KPI pertama tiap analisis menjadi kartu utama (latar gelap bergradasi merah, angka putih) |
| D19 | Kartu KPI 3.2 (lanjutan M06): judul dipendekkan menjadi "Kecepatan vs poin" (sebelumnya terpotong "kecepatan–" / "poin"); nilai utama kini berupa angka kekuatan hubungan "0,93 dari 1" (nilai mutlak korelasi Spearman), arah hubungan tetap dijelaskan dengan kalimat di keterangan; nilai asli bertanda minus tetap disebut di tooltip ⓘ; teks insight dan Panduan disesuaikan agar angkanya konsisten |
| D20 | Keamanan tampilan: judul dan keterangan kartu KPI kini di-escape sebelum ditampilkan sebagai HTML (nama tim dari database tidak dapat menyisipkan HTML) |
| D21 | Kartu insight tidak lagi bergulir: tinggi kartu menyesuaikan teks terpanjang (sisi depan atau belakang), sebab teks yang perlu digulir tidak dapat dibaca karena kartu langsung berbalik saat kursor masuk (temuan peneliti saat uji v2 online). Kalimat korelasi di insight dipendekkan |
| D22 | Area konten sempit (layar 1024 px atau skala tampilan Windows 125-150% dengan panel kiri terbuka): kolom yang berisi grafik otomatis bertumpuk (kartu KPI di atas, grafik selebar halaman di bawah), sehingga grafik tidak terhimpit dan nama pembalap tidak terpotong di tengah kata (temuan uji v2 online pada lebar 1024 px) |


## Tahap 7 (5 Des 2026) — v2.1, sesudah evaluasi (permintaan peneliti)

Versi yang dievaluasi pada SUS sesi 2 (2 Des 2026) ditandai dengan tag `v2.0-evaluasi`. Perubahan di bawah ini
dibuat **sesudah** seluruh evaluasi selesai, bersifat tampilan, dan tidak ikut diukur oleh SUS maupun Heuristic
Evaluation. Data, KPI, filter, dan insight tidak berubah.

| No | Perubahan |
|----|-----------|
| D23 | Kepala halaman lebih besar (tinggi minimal 176 px, judul 32 px, lencana "Untuk" dan "Tim disorot" tersusun dalam satu baris). Banner kepala diganti ilustrasi lintasan dengan siluet mobil balap |
| D24 | Panel kiri lebih lebar (272 → 320 px); menu halaman, label filter, dan tombol berhuruf lebih besar |
| D25 | Latar aplikasi bertema balap: siluet mobil, lintasan, garis kecepatan, dan bendera finis yang samar di atas gradasi merah-putih (assets/latar_f1.svg). Semua ilustrasi dibuat sendiri, bukan foto atau livery tim tertentu |
| D26 | Detail tim: tabel "Pembalap tim ini" diganti kartu pembalap (poin balapan utama, menang, podium, tidak finis, musim, jumlah balapan); kartu pembalap dengan poin terbanyak berbingkai merah. Foto diambil dari assets/pembalap/ bila disediakan; bila tidak ada, ilustrasi helm. Grafik "Poin per musim" kini selebar halaman |
| D27 | Logo tim dan foto pembalap dapat ditambahkan tanpa mengubah kode (assets/tim/, assets/pembalap/; daftar nama file di BACA_SAYA.md masing-masing folder, sumber dan lisensi dicatat di assets/SUMBER_GAMBAR.md) |
| D28 | Grafik tren: sumbu tahun dibuat kuantitatif agar setiap label nama tim dihubungkan ke titik ujung garisnya dengan garis tipis; label yang berdekatan disebar merata di sekitar ujungnya. Sebelumnya label Williams dan Racing Bulls berada jauh dari garisnya sehingga garisnya tampak hilang (garisnya ada, tetapi berada di dasar grafik karena poin Williams 2021–2024 hanya 8–28) |
| D29 | Grafik "Tim mana yang paling sering tidak finis?": tim disorot ditandai latar merah muda di belakang barisnya; batang tidak lagi diberi garis tepi, karena garis tepi menimpa tepi batang sehingga segmen merah tampak terpotong |
| D30 | 12 logo tim dari peneliti dipasang di assets/tim/ (dipotong persegi 256×256 px); logo tampil di kartu KPI, kartu juara tiap musim, profil Detail tim, dan perbandingan tim |
