"""Dashboard MyPit (Streamlit) - Benchmarking performa Formula 1 musim 2021-2025.

Prinsip desain (lihat laporan subbab 2.12):
  - satu halaman menjawab satu pertanyaan bisnis; Ringkasan = gambaran umum, halaman lain = rincian
    (overview first, zoom and filter, then details-on-demand);
  - setiap kartu adalah KPI berkode x.y (x = nomor analisis); maksimal 4 KPI per halaman analisis;
  - setiap analisis memiliki panel insight berpola: apa yang terjadi -> mengapa -> dampak -> rekomendasi;
  - warna: merah hanya untuk sorotan/hal yang perlu diperhatikan, hitam untuk data utama, abu-abu untuk konteks;
    tidak memakai warna identitas tim agar arti warna tetap konsisten;
  - teks memenuhi kontras minimum WCAG 2.2 (4,5:1); setiap grafik mencantumkan tabel sumbernya.

Sumber data : 4 tabel data mart + meta.etl_run_log di PostgreSQL (database mypit_dw),
              dibaca dengan role dashboard_reader (hanya boleh membaca data mart).
Menjalankan : streamlit run dashboard_streamlit.py
Password    : .streamlit/secrets.toml  ->  dashboard_reader_password = "..."
Butuh       : streamlit >= 1.50 (Altair ikut terpasang bersama Streamlit)
"""
import base64
import re
import sys
import unicodedata
from functools import lru_cache
from html import escape
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pg  # noqa: E402  (modul koneksi PostgreSQL yang sama dengan pipeline ETL)
import insight as ins  # noqa: E402  (insight otomatis; dapat diuji terpisah tanpa Streamlit)
from insight import (STATUS_ID, angka, korelasi_peringkat, kekuatan_korelasi, ket_korelasi, kpi_insiden,  # noqa: E402
                     kpi_keandalan, peringkat, persen, status_id)

# ---------------------------------------------------------------- palet (pedoman desain)
MERAH, HITAM, ABU_TUA, ABU, ABU_MUDA = "#E10600", "#15151E", "#4B4B55", "#8C8C96", "#C9C9D0"
TEKS2 = "#6B6B76"     # teks sekunder: kontras 5,3:1 di latar putih (WCAG 2.2 SC 1.4.3 minimal 4,5:1)
KONTEKS = ABU         # garis/titik/batang "lainnya": kontras 3,3:1 (WCAG 2.2 SC 1.4.11 minimal 3:1)
SEMUA = "Semua tim"
FOLDER = Path(__file__).resolve().parent
PALET_KATEGORI = ["#15151E", "#2F6FED", "#F2A900", "#8C8C96"]   # dipakai bila titik diwarnai menurut pemasok mesin
TANPA = "(tanpa pembanding)"
PALET_PEMBALAP = [MERAH, HITAM, "#2F6FED", "#F2A900", "#8C8C96", "#1B9E77", "#7B3FE4", "#D95F02", "#66A61E", "#A6761D"]
# Mode "Warna per tim" pada grafik tren (perbaikan M01, permintaan evaluator E2): warna mendekati warna identitas
# tiap tim. Tim yang warnanya mirip dibedakan dengan nada: Red Bull biru tua, Racing Bulls biru keunguan,
# Williams biru muda; Aston Martin hijau tua, Sauber hijau terang. Nilai heksadesimal adalah perkiraan warna livery.
WARNA_TIM = {
    "Red Bull": "#1B2B6B", "Racing Bulls": "#6E7DF2", "Williams": "#3FB5F0",
    "Ferrari": "#DC0000", "McLaren": "#FF8000", "Mercedes": "#00A19C",
    "Aston Martin": "#00594F", "Sauber": "#3DCB3D", "Alpine F1 Team": "#F25CA2", "Haas F1 Team": "#7A7F85",
}
AVATAR_KARTU = {"Tim teratas": "tim", "Pembalap teratas": "pembalap", "Kemenangan terbanyak (tim)": "tim"}
# Kode KPI "x.y": x = nomor analisis (1 Tren poin, 2 Keandalan, 3 Kecepatan vs hasil), y = urutan KPI.
# Tiap halaman analisis memuat 4 KPI; Ringkasan memuat KPI x.1 dan x.2; Detail tim memakai KPI yang sama untuk satu tim.


def uri_svg(nama):
    """Ubah berkas SVG di folder assets menjadi data-URI untuk CSS. Bila berkas tidak ada, hasilnya kosong."""
    try:
        return "data:image/svg+xml;base64," + base64.b64encode((FOLDER / "assets" / nama).read_bytes()).decode()
    except OSError:
        return ""


BANNER = uri_svg("banner_balap.svg")
LATAR_BANNER = f'url("{BANNER}")' if BANNER else "none"
LATAR_F1 = uri_svg("latar_f1.svg")   # v2.1: latar bertema balap (siluet mobil, lintasan, bendera finis; buatan sendiri)

st.set_page_config(page_title="Dashboard MyPit", page_icon=":material/sports_motorsports:", layout="wide")
st.markdown(f"""
<style>
.block-container {{padding-top: 4.2rem; padding-bottom: 2rem; max-width: 1500px;}}
.mp-header {{background-color:{HITAM}; background-image:{LATAR_BANNER}; background-repeat:no-repeat;
            background-position:right center; background-size:auto 100%;
            border-bottom:4px solid {MERAH}; padding:16px 24px 14px; border-radius:8px; margin-bottom:6px;}}
.mp-header .t {{color:#FFFFFF; font-size:24px; font-weight:700; line-height:1.3;}}
.mp-header .s {{color:#C9C9D0; font-size:13px; margin-top:4px;}}
.mp-grup {{color:{HITAM}; font-size:17px; font-weight:700; margin:12px 0 0 0; line-height:1.3;}}
.mp-tanya {{color:{ABU_TUA}; font-size:13px; margin:2px 0 22px 0; line-height:1.4; min-height:37px;}}
.mp-grid {{display:grid; gap:12px; margin:0 0 6px 0;}}
.mp-kartu {{background:#FFFFFF; border:1px solid #E2E2E7; border-top:3px solid {HITAM}; border-radius:0 0 8px 8px;
           padding:12px 14px; position:relative; min-height:128px; box-sizing:border-box;
           transition:box-shadow .15s, transform .15s;}}
.mp-kartu:hover {{box-shadow:0 4px 14px rgba(21,21,30,.10); transform:translateY(-2px);}}
.mp-kartu.sorot {{border-top-color:{MERAH};}}
.mp-kartu .j {{color:{ABU_TUA}; font-size:13px; line-height:1.3; display:flex; justify-content:space-between; gap:6px;
              min-height:20px;}}
.mp-kartu .i {{color:{TEKS2}; cursor:help; font-size:14px;}}
.mp-kartu .n {{color:{HITAM}; font-size:26px; font-weight:700; line-height:1.2; margin:4px 0 4px;}}
.mp-kartu .n.teks {{font-size:19px; line-height:1.2; overflow-wrap:anywhere;}}
.mp-kartu.sorot .n {{color:{MERAH};}}
.mp-kartu .k {{color:{ABU_TUA}; font-size:12px; line-height:1.35;}}
.mp-kartu .b {{color:{ABU_TUA}; font-size:12px; line-height:1.35; margin-top:6px; padding-top:5px; border-top:1px dotted #D6D6DB;}}
.mp-catatan {{color:{ABU_TUA}; font-size:12.5px; margin:10px 0 16px 0; line-height:1.4; min-height:54px;}}
.mp-catatan b {{color:{HITAM};}}
.mp-sublabel {{color:{TEKS2}; font-size:12px; letter-spacing:.08em; text-transform:uppercase; margin:0 0 6px 0; height:20px;}}
.mp-label {{color:#B4B4BD; font-size:12px; letter-spacing:.08em; text-transform:uppercase; margin:14px 0 4px 0;}}
.mp-ikon {{color:{MERAH}; vertical-align:-3px; margin-right:8px;}}
.mp-av {{display:inline-flex; align-items:center; justify-content:center; border-radius:50%; object-fit:cover; flex:none;}}
.mp-av.mon {{color:#FFFFFF; font-weight:800; letter-spacing:.02em;}}
.mp-kartu .nv {{display:flex; align-items:center; gap:8px; margin:4px 0 4px;}}
.mp-kartu .nv .n {{margin:0; min-width:0;}}
.mp-kartu.ada-av .n.teks {{font-size:17px;}}
.mp-av.logo {{border-radius:8px; background:#FFFFFF; border:1px solid #E2E2E7; object-fit:cover; padding:0;
             box-sizing:border-box;}}
.mp-musim {{background:#FFFFFF; border:1px solid #E2E2E7; border-top:3px solid {HITAM}; border-radius:8px;
           padding:10px 12px; box-sizing:border-box; transition:box-shadow .15s, transform .15s;}}
.mp-musim:hover {{box-shadow:0 4px 14px rgba(21,21,30,.10); transform:translateY(-2px);}}
.mp-musim.aktif {{border-top-color:{MERAH}; box-shadow:0 0 0 1px {MERAH};}}
.mp-musim .th {{color:{HITAM}; font-size:20px; font-weight:800; line-height:1.1;}}
.mp-musim .rw {{display:flex; gap:9px; align-items:center; margin-top:9px;}}
.mp-musim .lb {{color:{TEKS2}; font-size:11.5px; letter-spacing:.03em; text-transform:uppercase; line-height:1.3;}}
.mp-musim .nm {{color:{HITAM}; font-size:13.5px; font-weight:700; line-height:1.2;}}
.mp-musim .pt {{color:{ABU_TUA}; font-size:12px;}}
.mp-profil {{display:flex; gap:16px; align-items:center; background:#FFFFFF; border:1px solid #E2E2E7; border-radius:8px;
            padding:12px 16px; margin:12px 0 4px 0;}}
.mp-profil .nm {{color:{HITAM}; font-size:20px; font-weight:800; line-height:1.2;}}
.mp-profil .sb {{color:{ABU_TUA}; font-size:12.5px; margin:2px 0 6px 0;}}
.mp-chip {{display:inline-block; background:#F4F4F6; border:1px solid #E2E2E7; border-radius:999px; padding:2px 10px;
          font-size:12px; color:{ABU_TUA}; margin:2px 6px 2px 0;}}
.mp-chip.juara {{background:{MERAH}; border-color:{MERAH}; color:#FFFFFF; font-weight:700;}}
.mp-bd {{margin:0 0 14px 0;}}
.mp-bd .j {{color:{ABU_TUA}; font-size:12.5px; margin-bottom:4px;}}
.mp-bd .r {{display:flex; align-items:center; gap:10px; margin:3px 0;}}
.mp-bd .bar {{flex:1; background:#ECECF0; border-radius:4px; height:12px; overflow:hidden;}}
.mp-bd .bar i {{display:block; height:100%; border-radius:4px;}}
.mp-bd .v {{width:92px; text-align:right; color:{ABU_TUA}; font-size:13px;}}
.mp-bd .v.menang {{color:{HITAM}; font-weight:800;}}
.mp-vs {{display:flex; align-items:center; gap:10px; margin:6px 0 12px 0; color:{HITAM}; font-weight:700;}}
.mp-header .utk {{display:inline-block; margin-top:8px; font-size:12px; color:#FFFFFF; background:rgba(255,255,255,.10);
                 border:1px solid rgba(255,255,255,.22); border-radius:999px; padding:2px 10px;}}
.mp-ins {{background:#FFFFFF; border:1px solid #E2E2E7; border-left:4px solid {HITAM}; border-radius:8px;
         padding:12px 16px; margin:14px 0 10px 0;}}
.mp-ins .hd {{display:flex; flex-wrap:wrap; align-items:center; gap:6px 12px; color:{HITAM}; font-size:15px; font-weight:700;
             margin-bottom:8px;}}
.mp-ins .hd .mp-ikon {{margin-right:0;}}
.mp-ins .utk {{font-size:12px; font-weight:400; color:{TEKS2}; background:#F4F4F6; border-radius:999px; padding:1px 9px;}}
/* Kotak insight: ukuran semua kotak sama; teks panjang dibaca dengan menggulir di dalam kotak (perbaikan M02,
   komentar SUS R01, R17, R19). Judul kotak tetap terlihat saat digulir. */
.mp-ins .gr {{display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:12px;}}
@media (max-width: 1150px) {{ .mp-ins .gr {{grid-template-columns:repeat(2, minmax(0, 1fr));}} }}
.mp-ins .it {{background:#F7F7F9; border:1px solid #ECECF0; border-radius:8px; padding:0 12px 10px 12px; height:136px;
             overflow-y:auto; box-sizing:border-box; scrollbar-width:thin; scrollbar-color:#C9C9D0 transparent;}}
.mp-ins .it::-webkit-scrollbar {{width:6px;}}
.mp-ins .it::-webkit-scrollbar-thumb {{background:#C9C9D0; border-radius:3px;}}
.mp-ins .it .lb {{position:sticky; top:0; background:inherit; padding:9px 0 4px 0; font-size:11.5px; font-weight:700;
                 letter-spacing:.06em; text-transform:uppercase; color:{TEKS2};}}
.mp-ins .it .tx {{font-size:13px; line-height:1.5; color:{HITAM};}}
.mp-ins .it.rek {{background:#FDF2F1; border-color:#F6D5D2;}}
.mp-ins .it.rek .lb {{color:#B00500;}}
.mp-ins.ringkas {{padding:10px 12px; margin:6px 0 4px 0;}}
.mp-ins.ringkas .gr {{grid-template-columns:1fr; gap:8px;}}
.mp-ins.ringkas .it {{height:118px;}}
.mp-sumber {{color:{TEKS2}; font-size:12px; margin:2px 0 10px 0;}}
.mp-sumber code {{font-size:11.5px; color:{ABU_TUA}; background:#ECECF0; padding:0 4px; border-radius:3px;}}
.mp-sumber .i {{cursor:help; color:{TEKS2}; font-size:13px; margin-left:2px;}}
.mp-header .sorot {{display:inline-block; margin:8px 0 0 8px; font-size:13px; font-weight:700; color:#FFFFFF;
                   background:{MERAH}; border-radius:999px; padding:2px 12px;}}
.mp-petunjuk {{background:#FFFFFF; border:1px dashed #D6D6DB; border-radius:8px; padding:8px 14px; margin:2px 0 12px 0;
              color:{ABU_TUA}; font-size:13px; line-height:1.5;}}
.mp-petunjuk b {{color:{HITAM};}}
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------- polesan desain v2 tahap 4 (permintaan peneliti)
# Latar gradasi merah-putih, kartu dan grafik bergaya kartu putih berbayang, kepala halaman bergradasi gelap-merah,
# panel kiri bergradasi, dan gaya jendela Panduan. Warna data (merah = sorotan) tidak berubah.
st.markdown("""
<style>
/* Gradasi yang sama dipasang pada latar aplikasi DAN bilah atas, keduanya menempel pada layar (fixed),
   sehingga bilah atas menyatu dengan latar dan tidak tampak terpotong. */
[data-testid="stApp"] {
  background:
    LATARF1
    radial-gradient(1300px 620px at 100% -10%, rgba(225,6,0,.30), rgba(225,6,0,0) 60%),
    radial-gradient(1000px 480px at -10% 105%, rgba(225,6,0,.14), rgba(225,6,0,0) 60%),
    linear-gradient(165deg, #FFDCD9 0%, #FFF1F0 30%, #FFFFFF 58%, #FFF6F5 100%) !important;
  background-attachment: fixed !important;
}
/* Bilah atas transparan: isi halaman bergulir sampai ke tepi atas layar, tidak terpotong oleh bilah */
[data-testid="stHeader"] {background: transparent !important; border-bottom: none; box-shadow: none;}
/* Panel kiri lebih ramping agar area grafik lebih lega */
section[data-testid="stSidebar"][aria-expanded="true"] {width:272px !important; min-width:272px !important; max-width:272px !important;}
.mp-diperbarui {margin:18px 0 4px 0; padding:10px 12px; border-radius:10px; background:rgba(255,255,255,.06);
  border:1px solid rgba(255,255,255,.10); color:#C9C9D0; font-size:12px; line-height:1.45;}
.mp-diperbarui b {color:#FFFFFF; font-size:13px;}
/* Kartu KPI utama (kartu pertama tiap analisis): latar gelap bergradasi merah, angka putih */
.mp-kartu.hero, .mp-grid > .mp-kartu:first-child {border:none !important; color:#FFFFFF;
  background: radial-gradient(260px 140px at 100% 0%, rgba(255,77,69,.35), rgba(255,77,69,0) 70%),
              linear-gradient(135deg, #15151E 0%, #241417 58%, #7A0D08 100%) !important;
  box-shadow: 0 10px 26px rgba(225,6,0,.22) !important;}
.mp-kartu.hero .j, .mp-grid > .mp-kartu:first-child .j,
.mp-kartu.hero .i, .mp-grid > .mp-kartu:first-child .i {color:#D6D6DB !important;}
.mp-kartu.hero .n, .mp-grid > .mp-kartu:first-child .n {color:#FFFFFF !important;}
.mp-kartu.hero .k, .mp-grid > .mp-kartu:first-child .k,
.mp-kartu.hero .b, .mp-grid > .mp-kartu:first-child .b {color:#E6E6EA !important; border-top-color:rgba(255,255,255,.22) !important;}
.mp-kartu.hero .mp-av, .mp-grid > .mp-kartu:first-child .mp-av {box-shadow:0 0 0 2px rgba(255,255,255,.85);}
/* Ringkasan: tumpukan dua kartu KPI setinggi kartu grafik di sebelahnya */
.mp-pita-kartu {display:grid; grid-template-rows:1fr 1fr; gap:12px; height:320px;}
.mp-pita-kartu .mp-kartu {height:100%; min-height:0; display:flex; flex-direction:column; justify-content:center;}
.mp-pita-kartu .mp-kartu .n {font-size:30px;}
.mp-pita-kartu .mp-kartu .n.teks {font-size:22px;}
.mp-catatan.pita {min-height:0; margin:8px 0 2px 0;}
[data-testid="stSidebar"] {background: linear-gradient(180deg, #15151E 0%, #1A1A25 55%, #2B0F0E 100%);}
[data-testid="stSidebarNavLink"][aria-current="page"] {box-shadow: inset 3px 0 0 #FF4D45;}
.mp-header {background-color:#15151E !important;
  background-image: url("BANNER"), linear-gradient(115deg, #15151E 0%, #1E1E2A 52%, #5C0A06 100%) !important;
  background-size: auto 100%, 100% 100% !important; background-position: right center, center !important;
  border-radius: 14px !important; box-shadow: 0 12px 30px rgba(225,6,0,.16), 0 2px 6px rgba(21,21,30,.10);}
.mp-kartu {border-radius:12px !important; border:1px solid rgba(21,21,30,.07) !important; border-top:3px solid #15151E !important;
  box-shadow: 0 1px 2px rgba(21,21,30,.05), 0 8px 22px rgba(21,21,30,.06);}
.mp-kartu.sorot {border-top-color:#E10600 !important; background: linear-gradient(180deg, #FFF4F3 0%, #FFFFFF 55%);}
.mp-kartu:hover {box-shadow: 0 2px 4px rgba(21,21,30,.06), 0 14px 30px rgba(225,6,0,.12) !important;}
.mp-ins {border-radius:14px !important; border:1px solid rgba(21,21,30,.07) !important; border-left:4px solid #15151E !important;
  box-shadow: 0 1px 2px rgba(21,21,30,.05), 0 8px 22px rgba(21,21,30,.06);}
.mp-musim {border-radius:12px !important; box-shadow: 0 1px 2px rgba(21,21,30,.05), 0 8px 22px rgba(21,21,30,.06);}
.mp-musim.aktif {background: linear-gradient(180deg, #FFF4F3 0%, #FFFFFF 60%);}
.mp-profil {border-radius:12px !important; box-shadow: 0 8px 22px rgba(21,21,30,.06);}
/* Kartu grafik dipasang pada wadah luar (bukan pada grafiknya), agar lebar grafik dihitung dari ruang di dalam
   kartu dan tidak keluar dari kotak. */
[data-testid="stElementContainer"]:has([data-testid="stVegaLiteChart"]) {background:#FFFFFF; border:1px solid rgba(21,21,30,.07);
  border-radius:14px; padding:12px 12px 6px 8px; box-sizing:border-box;
  box-shadow: 0 1px 2px rgba(21,21,30,.05), 0 8px 22px rgba(21,21,30,.06);}
/* Kartu insight bolak-balik (flip card): depan = insight, belakang = rekomendasi (permintaan peneliti; M02, SUS R01/R17/R19) */
/* Kartu insight bolak-balik: kedua sisi ditumpuk di satu sel grid, sehingga tinggi kartu = tinggi sisi yang terpanjang.
   Seluruh teks selalu terlihat tanpa perlu digulir (menggulir tidak mungkin karena kartu langsung berbalik saat kursor masuk). */
.mp-flip {perspective:1400px; margin:14px 0 12px 0; outline:none; cursor:pointer;}
.mp-flip.ringkas {margin:10px 0 30px 0;}
.mp-flip .inner {position:relative; display:grid; min-height:150px; transition:transform .7s cubic-bezier(.2,.75,.25,1); transform-style:preserve-3d;}
.mp-flip:hover .inner, .mp-flip:focus .inner, .mp-flip:focus-within .inner {transform:rotateY(180deg);}
.mp-flip.ringkas .inner {min-height:96px;}
.mp-flip .face {position:relative; grid-area:1 / 1; backface-visibility:hidden; -webkit-backface-visibility:hidden; border-radius:16px;
  padding:14px 18px 14px 18px; box-sizing:border-box; display:flex; flex-direction:column; overflow:hidden;}
.mp-flip .depan {background:#FFFFFF; border:1px solid rgba(21,21,30,.07);
  box-shadow: 0 1px 2px rgba(21,21,30,.05), 0 10px 26px rgba(21,21,30,.07);}
.mp-flip .depan::before {content:""; position:absolute; left:0; top:0; bottom:0; width:5px;
  background:linear-gradient(180deg, #E10600, #15151E);}
.mp-flip .belakang {transform:rotateY(180deg); color:#FFFFFF;
  background: radial-gradient(500px 220px at 100% 0%, rgba(255,77,69,.35), rgba(255,77,69,0) 70%),
              linear-gradient(130deg, #15151E 0%, #241417 55%, #7A0D08 100%);
  box-shadow: 0 14px 34px rgba(225,6,0,.22);}
.mp-flip .hd {display:flex; align-items:center; gap:8px; font-size:15px; font-weight:800; color:#15151E; margin-bottom:10px;
  flex:none;}
.mp-flip .hd .mp-ikon {margin:0;}
.mp-flip .belakang .hd {color:#FFFFFF;}
.mp-flip .belakang .hd .mp-ikon {color:#FF6A63;}
.mp-flip .hint {margin-left:auto; font-size:11.5px; font-weight:600; color:#6B6B76; background:#F4F4F6; border-radius:999px;
  padding:2px 10px; white-space:nowrap;}
.mp-flip .utk {margin-left:auto; font-size:11.5px; font-weight:600; color:#FFFFFF; background:rgba(255,255,255,.12);
  border:1px solid rgba(255,255,255,.22); border-radius:999px; padding:2px 10px;}
.mp-flip .cols {display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); gap:18px; flex:1; min-height:0;}
.mp-flip .col {padding:0 6px 0 12px; border-left:2px solid #F3D9D7;}
.mp-flip .lb {font-size:11px; font-weight:800; letter-spacing:.08em; text-transform:uppercase; color:#B00500; margin-bottom:4px;}
.mp-flip .tx {font-size:13.5px; line-height:1.55; color:#15151E;}
.mp-flip .depan > .isi, .mp-flip .belakang > .isi {flex:1; padding-right:6px;}
.mp-flip .depan > .isi {padding-left:2px;}
.mp-flip .belakang .tx {font-size:15px; line-height:1.6; color:#FFFFFF; font-weight:500;}
.mp-flip .col, .mp-flip .isi {scrollbar-width:thin; scrollbar-color:#D0C4C3 transparent;}
.mp-flip .col::-webkit-scrollbar, .mp-flip .isi::-webkit-scrollbar {width:6px;}
.mp-flip .col::-webkit-scrollbar-thumb, .mp-flip .isi::-webkit-scrollbar-thumb {background:#D0C4C3; border-radius:3px;}
.mp-flip .belakang .isi {scrollbar-color:rgba(255,255,255,.35) transparent;}
.mp-flip.ringkas .belakang .hd {flex-wrap:wrap; row-gap:6px;}
.mp-ringkas-grid {display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); column-gap:2rem; row-gap:12px;
  align-items:stretch; margin-bottom:4px;}
.mp-ringkas-grid > .mp-kartu {min-height:118px;}
.mp-ringkas-grid .mp-tanya {margin-bottom:10px;}
.mp-ringkas-grid .mp-catatan {margin:4px 0 6px 0; min-height:0;}
.mp-ringkas-grid.insight {margin-top:4px;}
.mp-ringkas-grid.insight .mp-flip {margin:0;}
@media (max-width: 640px) { .mp-ringkas-grid {grid-template-columns:1fr;} }
.mp-flip:not(.ringkas) .belakang .isi {display:flex; align-items:center; padding:0 8px 6px 8px;}
.mp-flip:not(.ringkas) .belakang .tx {font-size:17px; line-height:1.6; max-width:1000px;}
.mp-flip:not(.ringkas) .belakang .tx::before {content:"\\201C"; color:#FF6A63; font-size:30px; line-height:0; vertical-align:-10px;
  margin-right:4px; font-weight:800;}
.mp-flip.ringkas .belakang .utk {margin-left:0; flex-basis:auto;}
.mp-flip.ringkas .hint {font-size:11px;}
@media (max-width: 900px) { .mp-flip .cols {grid-template-columns:1fr;} }
[data-testid="stDataFrame"] {border-radius:12px; overflow:hidden; box-shadow: 0 8px 22px rgba(21,21,30,.06);}
.mp-grup {letter-spacing:-.01em;}
.mp-petunjuk {background: linear-gradient(90deg, #FFFFFF 0%, #FFF6F5 100%) !important; border:1px solid #F6D5D2 !important;
  border-left:4px solid #E10600 !important; border-radius:10px !important;}
.mp-keterangan {display:flex; flex-wrap:wrap; gap:8px 18px; background:#FFFFFF; border:1px solid rgba(21,21,30,.07);
  border-radius:10px; padding:8px 14px; margin:2px 0 14px 0; font-size:12.5px; color:#4B4B55; line-height:1.4;}
.mp-keterangan .ke {display:inline-flex; align-items:baseline; gap:6px;}
.mp-keterangan i {display:inline-block; width:10px; height:10px; border-radius:2px; flex:none; transform:translateY(1px);}
.mp-keterangan b {color:#15151E;}
/* jendela Panduan */
.mp-pd-head {display:flex; gap:12px; align-items:center; color:#FFFFFF; border-radius:12px; padding:12px 16px; margin:-4px 0 4px 0;
  background: linear-gradient(115deg, #15151E 0%, #26262F 55%, #6A0B07 100%);}
.mp-pd-head .mp-ikon {color:#FF4D45; margin:0;}
.mp-pd-head .t {font-size:17px; font-weight:800; line-height:1.2;}
.mp-pd-head .s {font-size:12.5px; color:#D6D6DB;}
.mp-pd-grid {display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:10px; margin-top:4px;}
.mp-pd-it {display:flex; gap:10px; background:#FFFFFF; border:1px solid #ECECF0; border-radius:10px; padding:10px 12px;
  box-shadow: 0 2px 8px rgba(21,21,30,.04);}
.mp-pd-it .no {flex:none; width:24px; height:24px; border-radius:50%; background:#FDECEB; color:#E10600; font-weight:800;
  font-size:12px; display:flex; align-items:center; justify-content:center;}
.mp-pd-it .j {display:block; color:#15151E; font-weight:700; font-size:13.5px; margin-bottom:2px;}
.mp-pd-it .tx {display:block; color:#4B4B55; font-size:12.8px; line-height:1.45;}
.mp-pd-it .dot {display:inline-block; width:9px; height:9px; border-radius:2px; margin-right:6px;}
@media (max-width: 700px) { .mp-pd-grid {grid-template-columns:1fr;} }
/* Area konten sempit (mis. layar 1024 px, atau laptop dengan skala tampilan 125-150% sambil panel kiri terbuka):
   kolom berisi grafik disusun bertumpuk agar grafik tidak terhimpit dan nama di kartu KPI tidak terpotong di
   tengah kata. Diukur dari lebar area konten (container query), bukan lebar layar, sehingga ikut berubah saat
   panel kiri dibuka atau ditutup. */
[data-testid="stMainBlockContainer"] {container-type:inline-size; container-name:konten;}
@container konten (max-width: 800px) {
  [data-testid="stHorizontalBlock"]:has([data-testid="stVegaLiteChart"]) {flex-wrap:wrap; row-gap:12px;}
  [data-testid="stHorizontalBlock"]:has([data-testid="stVegaLiteChart"]) > [data-testid="stColumn"] {
    flex:1 1 100% !important; width:100% !important; min-width:100% !important;}
  .mp-pita-kartu {grid-template-rows:none; grid-template-columns:repeat(2, minmax(0, 1fr)); height:auto; margin-bottom:18px;}
  .mp-pita-kartu .mp-kartu {height:auto; min-height:128px;}
}
@container konten (max-width: 480px) { .mp-pita-kartu {grid-template-columns:1fr;} }

/* ---------------- v2.1 (5 Des 2026, sesudah evaluasi SUS sesi 2; permintaan peneliti) ---------------- */
/* Kepala halaman lebih besar */
.mp-header {padding:30px 36px 26px !important; min-height:176px; box-sizing:border-box; display:flex !important;
  flex-direction:column; justify-content:center;}
.mp-header .t {font-size:32px !important; line-height:1.2 !important; letter-spacing:-.01em;}
.mp-header .s {font-size:15px !important; margin-top:6px !important;}
.mp-header .chips {display:flex; flex-wrap:wrap; gap:8px; margin-top:14px;}
.mp-header .chips .utk, .mp-header .chips .sorot {margin:0 !important; font-size:13.5px !important; padding:4px 14px !important;}
@container konten (max-width: 800px) { .mp-header {min-height:140px; padding:22px 24px !important;}
  .mp-header .t {font-size:25px !important;} }
/* Panel kiri lebih lebar, menu lebih besar */
section[data-testid="stSidebar"][aria-expanded="true"] {width:320px !important; min-width:320px !important; max-width:320px !important;}
[data-testid="stSidebarNavLink"] {padding:10px 14px !important; min-height:46px; border-radius:10px !important;}
[data-testid="stSidebarNavLink"] span {font-size:16px !important;}
[data-testid="stSidebarNavLink"] [data-testid="stIconMaterial"] {font-size:22px !important;}
[data-testid="stSidebarNavSectionHeader"] {font-size:14px !important;}
[data-testid="stSidebarHeader"] img, [data-testid="stSidebarLogo"], [data-testid="stLogo"] {height:2.6rem !important; max-height:2.6rem !important;}
[data-testid="stSidebar"] .mp-label {font-size:13px; margin-top:20px;}
[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p {font-size:15px !important;}
[data-testid="stSidebar"] button p {font-size:15px !important;}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {font-size:13px !important;}
.mp-diperbarui {font-size:13px !important;}
/* Detail tim: kartu pembalap */
.mp-drv-grid {display:grid; grid-template-columns:repeat(auto-fill, minmax(300px, 1fr)); gap:14px; margin:4px 0 22px 0;}
.mp-drv {position:relative; overflow:hidden; border-radius:16px; min-height:196px; color:#FFFFFF; padding:16px 18px;
  box-sizing:border-box; transition:transform .15s, box-shadow .15s;
  background: radial-gradient(340px 220px at 100% 100%, rgba(255,77,69,.40), rgba(255,77,69,0) 70%),
              linear-gradient(135deg, #15151E 0%, #241417 60%, #7A0D08 100%);
  box-shadow: 0 10px 26px rgba(225,6,0,.18);}
.mp-drv:hover {transform:translateY(-2px); box-shadow:0 16px 34px rgba(225,6,0,.26);}
.mp-drv .kode {position:absolute; right:14px; top:6px; font-size:66px; font-weight:900; line-height:1; letter-spacing:.02em;
  color:rgba(255,255,255,.08); pointer-events:none;}
.mp-drv .foto {position:absolute; right:0; bottom:0; top:0; width:46%; display:flex; align-items:flex-end; justify-content:flex-end;}
.mp-drv .foto img {width:100%; height:100%; object-fit:cover; object-position:top center;
  -webkit-mask-image:linear-gradient(90deg, transparent 0, #000 38%); mask-image:linear-gradient(90deg, transparent 0, #000 38%);}
.mp-drv .foto svg {width:118px; height:118px; margin:0 14px 16px 0;}
.mp-drv .isi {position:relative; width:60%;}
.mp-drv .lb {font-size:11px; font-weight:800; letter-spacing:.1em; text-transform:uppercase; color:#FF8A84;}
.mp-drv .nm {font-size:20px; font-weight:800; line-height:1.15; margin:3px 0 4px 0;}
.mp-drv .ms {font-size:12.5px; color:#D6D6DB; line-height:1.4;}
.mp-drv .st {display:grid; grid-template-columns:repeat(2, minmax(0, auto)); gap:10px 22px; margin-top:14px; justify-content:start;}
.mp-drv .st b {display:block; font-size:21px; font-weight:800; line-height:1.1;}
.mp-drv .st span {font-size:11.5px; color:#C9C9D0;}
.mp-drv.utama {box-shadow:0 0 0 2px #FF4D45, 0 12px 30px rgba(225,6,0,.28);}
.mp-profil .mp-av {width:72px !important; height:72px !important;}
</style>
""".replace("BANNER", BANNER).replace("LATARF1", f'url("{LATAR_F1}") center / cover no-repeat,' if LATAR_F1 else ""), unsafe_allow_html=True)


# ---------------------------------------------------------------- data
def atur_koneksi():
    """Saat di-deploy, secrets berisi bagian [database] (host, port, dbname, sslmode) yang menunjuk ke server
    PostgreSQL online. Saat dijalankan di laptop, bagian itu tidak ada sehingga koneksi tetap ke localhost."""
    try:
        db = dict(st.secrets["database"])
    except Exception:
        return
    for kunci in ("host", "port", "dbname", "sslmode"):
        if db.get(kunci) not in (None, ""):
            pg.KONFIG[kunci] = str(db[kunci])


@st.cache_data(ttl=600, show_spinner="Mengambil data dari data mart...")
def muat_data(password, host):
    """host ikut menjadi kunci cache agar data server lokal dan server online tidak tertukar."""
    env = pg.lingkungan(user="dashboard_reader", password=password)
    data = {
        "tim": pg.query_df("SELECT * FROM mart.mart_poin_tim", env),
        "pembalap": pg.query_df("SELECT * FROM mart.mart_poin_pembalap", env),
        "hasil": pg.query_df("SELECT * FROM mart.mart_hasil_balapan", env),
        "mobil": pg.query_df("SELECT * FROM mart.mart_kecepatan_mobil", env),
        "riwayat": pg.query_df("SELECT selesai, status FROM meta.etl_run_log", env),
    }
    data["hasil"]["Tanggal"] = pd.to_datetime(data["hasil"]["Tanggal"])
    data["riwayat"]["selesai"] = pd.to_datetime(data["riwayat"]["selesai"])
    return data


def ambil_password():
    try:
        return st.secrets["dashboard_reader_password"]
    except Exception:
        st.error("Password dashboard_reader belum diatur. Salin file .streamlit/secrets.toml.contoh menjadi "
                 ".streamlit/secrets.toml, isi passwordnya, lalu muat ulang halaman ini.")
        st.stop()


# ---------------------------------------------------------------- format angka gaya Indonesia (konsisten di semua tempat)
def sumbu(judul, des=0, **kw):
    """Sumbu grafik dengan angka gaya Indonesia (1.000 ; 0,5)."""
    if des == 0:
        ekspresi = "replace(format(datum.value, ',.0f'), ',', '.')"
    else:
        ekspresi = f"replace(format(datum.value, '.{des}f'), '.', ',')"
    return alt.Axis(title=judul, labelExpr=ekspresi, **kw)


def tabel_id(df, desimal=None, khusus=None):
    """Styler agar angka di tabel memakai format Indonesia. Nilai asli tetap angka, jadi pengurutan kolom tetap benar."""
    gaya = df.style
    for kolom, des in (desimal or {}).items():
        gaya = gaya.format(precision=des, decimal=",", thousands=".", na_rep="–", subset=[kolom])
    for kolom, fungsi in (khusus or {}).items():
        gaya = gaya.format(fungsi, subset=[kolom])
    return gaya


def label_periode(tahun):
    t = sorted(tahun)
    if len(t) == 1:
        return f"Musim {t[0]}"
    if t[-1] - t[0] + 1 == len(t):
        return f"Musim {t[0]}–{t[-1]}"
    return "Musim " + ", ".join(str(x) for x in t)


# ---------------------------------------------------------------- perhitungan KPI: lihat insight.py (definisi = Tabel 20 laporan)
def penyebab(kategori):
    return {"Teknis": "Mobil rusak", "Insiden": "Insiden"}.get(kategori, "Lainnya")


ARTI_PENYEBAB = {
    "Mobil rusak": "masalah teknis mobil: mesin, girboks, rem, hidrolik, dan sejenisnya",
    "Insiden": "tabrakan, kecelakaan, atau tergelincir keluar lintasan",
    "Lainnya": "mundur tanpa rincian, mengundurkan diri, didiskualifikasi, pembalap sakit, bobot mobil kurang, ban bocor",
}


def keterangan_penyebab():
    """Arti tiga kelompok penyebab tidak finis, ditampilkan di dekat grafik (pengguna bertanya arti 'Lainnya')."""
    warna = {"Mobil rusak": MERAH, "Insiden": HITAM, "Lainnya": KONTEKS}
    isi = "".join(f'<span class="ke"><i style="background:{warna[k]}"></i><b>{k}</b> = {escape(v)}</span>'
                  for k, v in ARTI_PENYEBAB.items())
    st.markdown(f'<div class="mp-keterangan">{isi}</div>', unsafe_allow_html=True)


def komposisi_tidak_finis(hasil, per):
    total = hasil.groupby(per).size().rename("n")
    td = hasil[hasil["TidakDiklasifikasikan"] == 1].copy()
    td["Penyebab"] = td["KategoriStatus"].map(penyebab)
    k = td.groupby([per, "Penyebab"]).size().rename("jumlah").reset_index().merge(total, on=per)
    k["persen"] = k["jumlah"] / k["n"] * 100
    k["Urutan"] = k["Penyebab"].map({"Mobil rusak": 0, "Insiden": 1, "Lainnya": 2})
    k["Arti"] = k["Penyebab"].map(ARTI_PENYEBAB)
    k["PersenTeks"] = k["persen"].map(lambda v: f"{v:.1f}".replace(".", ",") + "%")
    return k


# ---------------------------------------------------------------- pembanding musim sebelumnya (hanya bila 1 musim dipilih)
class Banding:
    """Menyiapkan data musim sebelumnya. Aktif hanya bila tepat satu musim dipilih."""

    def __init__(self, ctx):
        self.aktif = len(ctx["tahun"]) == 1
        self.musim = ctx["tahun"][0] if self.aktif else None
        self.lalu = self.musim - 1 if self.aktif else None
        semua = ctx["data"]
        self.ada = self.aktif and (semua["tim"]["Tahun"] == self.lalu).any()
        self.d = {k: (v[v["Tahun"] == self.lalu] if "Tahun" in v.columns else v) for k, v in semua.items()} if self.ada else {}

    def kosong(self):
        """Kalimat bila pembanding tidak tersedia (None = tidak perlu ditampilkan)."""
        if not self.aktif:
            return None
        if not self.ada:
            return f"Belum ada pembanding: data dimulai {self.musim}."
        return ""

    def nama(self, df, kolom_nama):
        """Juara musim lalu: 'Musim 2024: McLaren (666 poin)'."""
        if self.kosong() is not None and self.kosong() != "":
            return self.kosong()
        if not self.aktif:
            return None
        p = peringkat(self.d[df], kolom_nama)
        return f"Musim {self.lalu}: {p[kolom_nama].iloc[0]} ({angka(p['TotalPoin'].iloc[0])} poin)"

    def persen(self, sekarang, dulu, kecil_lebih_baik=True, des=1, catatan=""):
        """'Membaik dari 12,3% (2024)' / 'Memburuk dari ...' / 'Sama seperti 2024'."""
        if self.kosong() is not None and self.kosong() != "":
            return self.kosong()
        if not self.aktif:
            return None
        if dulu is None or pd.isna(dulu) or sekarang is None or pd.isna(sekarang):
            return f"Tidak ada data musim {self.lalu} untuk pembanding."
        if round(sekarang * 100, des) == round(dulu * 100, des):
            return f"Sama seperti musim {self.lalu}{catatan}."
        lebih_baik = (sekarang < dulu) if kecil_lebih_baik else (sekarang > dulu)
        return f"{'Membaik' if lebih_baik else 'Memburuk'} dari {persen(dulu, des)} di musim {self.lalu}{catatan}."

    def netral(self, teks_dulu):
        if self.kosong() is not None and self.kosong() != "":
            return self.kosong()
        if not self.aktif:
            return None
        return f"Musim {self.lalu}: {teks_dulu}."

    def tim(self, df, grup):
        """Data musim lalu untuk grup tim yang sama (tim berganti nama tetap terbandingkan)."""
        return self.d[df][self.d[df]["GrupTim"] == grup] if grup else self.d[df]

    def nama_lalu(self, grup, nama_sekarang):
        if not grup:
            return ""
        lama = self.d["tim"].loc[self.d["tim"]["GrupTim"] == grup, "NamaTim"]
        return f", saat bernama {lama.iloc[0]}" if len(lama) and lama.iloc[0] != nama_sekarang else ""


# ---------------------------------------------------------------- komponen tampilan
def kepala(judul, ctx, tampil_tim=True, untuk=None):
    """Kepala halaman: judul, periode, sasaran pengguna. Waktu pembaruan data dan sumber ada di panel kiri."""
    # komentar SUS R13: tim yang disorot ditampilkan lebih besar dan menonjol (lencana merah di kepala halaman)
    fokus = (f'<span class="sorot">Tim disorot: {escape(ctx["tim"])}</span>' if tampil_tim and ctx["tim"] else "")
    lencana = (f'<span class="utk">Untuk: {escape(untuk)}</span>' if untuk else '') + fokus
    st.markdown(f'<div class="mp-header"><div class="t">{judul}</div>'
                f'<div class="s">{label_periode(ctx["tahun"])}</div>'
                + (f'<div class="chips">{lencana}</div>' if lencana else '') + '</div>',
                unsafe_allow_html=True)


IKON = {   # ikon sederhana (24x24); dibuat inline agar tidak bergantung pada font atau berkas luar
    "trofi": "<path d='M19 5h-2V3H7v2H5c-1.1 0-2 .9-2 2v1c0 2.55 1.92 4.63 4.39 4.94.63 1.5 1.98 2.63 3.61 2.96V19H7v2h10v-2h-4v-3.1c1.63-.33 2.98-1.46 3.61-2.96C19.08 12.63 21 10.55 21 8V7c0-1.1-.9-2-2-2zM5 8V7h2v3.82C5.84 10.4 5 9.3 5 8zm14 0c0 1.3-.84 2.4-2 2.82V7h2v1z'/>",
    "perkakas": "<path d='M22.7 19l-9.1-9.1c.9-2.3.4-5-1.5-6.9-2-2-5-2.4-7.4-1.3L9 6 6 9 1.6 4.7C.4 7.1.9 10.1 2.9 12.1c1.9 1.9 4.6 2.4 6.9 1.5l9.1 9.1c.4.4 1 .4 1.4 0l2.3-2.3c.5-.4.5-1.1.1-1.4z'/>",
    "lampu": "<path d='M9 21h6v-1H9v1zm3-19a7 7 0 0 0-4 12.74V17a1 1 0 0 0 1 1h6a1 1 0 0 0 1-1v-2.26A7 7 0 0 0 12 2zm2.85 11.1-.85.6V16h-4v-2.3l-.85-.6A5 5 0 1 1 14.85 13.1z'/>",
    "kecepatan": "<path d='M20.38 8.57l-1.23 1.85a8 8 0 0 1-.22 7.58H5.07A8 8 0 0 1 15.58 6.85l1.85-1.23A10 10 0 0 0 3.35 19a2 2 0 0 0 1.72 1h13.85a2 2 0 0 0 1.74-1 10 10 0 0 0-.27-10.44zm-9.79 6.84a2 2 0 0 0 2.83 0l5.66-8.49-8.49 5.66a2 2 0 0 0 0 2.83z'/>",
}


def ikon_svg(nama, ukuran=20):
    return (f'<svg class="mp-ikon" width="{ukuran}" height="{ukuran}" viewBox="0 0 24 24" fill="currentColor" '
            f'aria-hidden="true">{IKON[nama]}</svg>')


def html_judul_grup(teks, pertanyaan, ikon=None):
    gambar = ikon_svg(ikon) if ikon else ""
    return f'<div class="mp-grup">{gambar}{teks}</div><div class="mp-tanya">{pertanyaan}</div>'


def judul_grup(teks, pertanyaan, ikon=None):
    st.markdown(html_judul_grup(teks, pertanyaan, ikon), unsafe_allow_html=True)


def slug(teks):
    t = unicodedata.normalize("NFKD", str(teks)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


@lru_cache(maxsize=None)
def gambar_aset(jenis, nama):
    """Cari foto/logo milik pengguna di assets/<jenis>/<nama>.png|jpg|webp|svg (jenis = 'tim' atau 'pembalap').
    Contoh: assets/pembalap/max-verstappen.png, assets/tim/red-bull.png. Bila tidak ada, hasilnya None."""
    for ekstensi, mime in (("png", "image/png"), ("jpg", "image/jpeg"), ("jpeg", "image/jpeg"),
                           ("webp", "image/webp"), ("svg", "image/svg+xml")):
        berkas = FOLDER / "assets" / jenis / f"{slug(nama)}.{ekstensi}"
        try:
            if berkas.is_file():
                return f"data:{mime};base64," + base64.b64encode(berkas.read_bytes()).decode()
        except OSError:
            continue
    return None


def inisial(nama):
    kata = [k for k in str(nama).replace("-", " ").split() if k.upper() not in ("F1", "TEAM")]
    if not kata:
        return "?"
    return (kata[0][:2] if len(kata) == 1 else kata[0][0] + kata[-1][0]).upper()


def helm(nama, ukuran, dasar=HITAM):
    """Ilustrasi helm balap (SVG buatan sendiri, bukan foto) untuk pembalap. dasar = warna cangkang helm."""
    return (f'<svg class="mp-av" width="{ukuran}" height="{ukuran}" viewBox="0 0 64 64" role="img" aria-label="{escape(str(nama))}">'
            f'<path d="M9 45C5.5 29 14.5 11.5 34 11c14.5-.4 23.5 9.6 23.5 21.5V44c0 3.6-2.6 6-6.2 6H14.2C11.6 50 9.6 48 9 45Z" fill="{dasar}"/>'
            f'<path d="M13.5 33C15.5 21 24.5 15 35 15c9.4 0 16.5 5.2 19.5 12.5" fill="none" stroke="{MERAH}" stroke-width="4.2" stroke-linecap="round"/>'
            f'<path d="M31 27h26.4c.1 1.2.1 2.4.1 3.6V36H33.4c-1.8 0-3.2-1.4-3.2-3.2v-3.6c0-1.2.4-2.2.8-2.2Z" fill="{ABU_TUA}"/>'
            f'<path d="M34 29.5h18" stroke="#FFFFFF" stroke-opacity=".55" stroke-width="1.6" stroke-linecap="round"/>'
            f'<rect x="11" y="47.5" width="46" height="5" rx="2.5" fill="{ABU_TUA}"/></svg>')


def avatar(jenis, nama, ukuran=44):
    """Logo/foto milik pengguna dari assets bila ada. Bila tidak ada: helm berinisial (pembalap) atau kotak inisial
    (tim). Semua warna netral agar tidak bertabrakan dengan arti warna merah = sorotan."""
    uri = gambar_aset(jenis, nama)
    if uri:
        return (f'<img class="mp-av{" logo" if jenis == "tim" else ""}" src="{uri}" alt="{escape(str(nama))}" '
                f'style="width:{ukuran}px;height:{ukuran}px">')
    if jenis == "pembalap":
        return helm(nama, ukuran)
    return (f'<span class="mp-av mon" translate="no" style="width:{ukuran}px;height:{ukuran}px;background:{HITAM};'
            f'border-radius:{max(6, ukuran // 5)}px;font-size:{int(ukuran * 0.36)}px">{escape(inisial(nama))}</span>')


def lajur_musim(data, terpilih):
    """Satu kartu per musim: tim dan pembalap juara. Bingkai merah menandai musim yang sedang ditampilkan; bila
    Semua dipilih, semua kartu berbingkai merah (perbaikan M03: status filter tetap terlihat)."""
    semua = sorted(data["tim"]["Tahun"].unique().tolist())
    kartu_musim = []
    for y in semua:
        jt = data["tim"][(data["tim"]["Tahun"] == y) & (data["tim"]["PeringkatTim"] == 1)]
        jp = data["pembalap"][(data["pembalap"]["Tahun"] == y) & (data["pembalap"]["PeringkatPembalap"] == 1)]
        if jt.empty or jp.empty:
            continue
        jt, jp = jt.iloc[0], jp.iloc[0]
        aktif = " aktif" if y in terpilih else ""
        kartu_musim.append(
            f'<div class="mp-musim{aktif}">'
            f'<div class="th">{ikon_svg("trofi", 17)}{y}</div>'
            f'<div class="rw">{avatar("tim", jt["NamaTim"], 34)}<div><div class="lb">Tim juara</div>'
            f'<div class="nm">{escape(jt["NamaTim"])}</div><div class="pt">{angka(jt["TotalPoin"])} poin</div></div></div>'
            f'<div class="rw">{avatar("pembalap", jp["NamaPembalap"], 34)}<div><div class="lb">Pembalap juara</div>'
            f'<div class="nm">{escape(jp["NamaPembalap"])}</div><div class="pt">{angka(jp["TotalPoin"])} poin</div></div></div>'
            f'</div>')
    st.markdown('<div class="mp-grid" style="grid-template-columns:repeat(auto-fit, minmax(140px, 1fr))">'
                + "".join(kartu_musim) + '</div>', unsafe_allow_html=True)


def profil_tim(nama, tim):
    """Kepala halaman Detail tim: avatar, nama, dan peringkat tim tiap musim yang dipilih."""
    chip = "".join(f'<span class="mp-chip{" juara" if r == 1 else ""}">{int(t)} · peringkat {int(r)}</span>'
                   for t, r in tim.sort_values("Tahun")[["Tahun", "PeringkatTim"]].itertuples(index=False))
    st.markdown(f'<div class="mp-profil" style="border-left:5px solid {MERAH}">{avatar("tim", nama, 56)}<div><div class="nm">{escape(nama)}</div>'
                f'<div class="sb">Peringkat tim di klasemen tiap musim (peringkat 1 = juara)</div>{chip}</div></div>',
                unsafe_allow_html=True)


def rentang_musim(tahun):
    t = sorted({int(x) for x in tahun})
    if not t:
        return "-"
    return f"{t[0]}–{t[-1]}" if t == list(range(t[0], t[-1] + 1)) and len(t) > 1 else ", ".join(map(str, t))


def kartu_pembalap(hasil, pembalap):
    """v2.1 Detail tim: satu kartu per pembalap tim ini (poin balapan utama, menang, podium, tidak finis).
    Foto diambil dari assets/pembalap/<nama>.png|jpg|webp bila disediakan pengguna; bila tidak ada, ilustrasi helm."""
    if hasil.empty:
        return
    kode = pembalap.drop_duplicates("NamaPembalap").set_index("NamaPembalap")["Kode"].to_dict()
    p = (hasil.assign(Podium=hasil["positionText"].astype(str).isin(["1", "2", "3"]).astype(int))
         .groupby("NamaPembalap").agg(Balapan=("raceId", "count"), Poin=("points", "sum"), Menang=("Menang", "sum"),
                                       Podium=("Podium", "sum"), TidakFinis=("TidakDiklasifikasikan", "sum"),
                                       Musim=("Tahun", lambda s: rentang_musim(s.unique())))
         .sort_values(["Poin", "Balapan"], ascending=False).reset_index())
    kartu_html = []
    for i, r in enumerate(p.itertuples(index=False)):
        foto = gambar_aset("pembalap", r.NamaPembalap)
        gambar = (f'<img src="{foto}" alt="{escape(r.NamaPembalap)}">' if foto
                  else helm(r.NamaPembalap, 118, dasar="#F4F4F6"))
        kd = kode.get(r.NamaPembalap)
        kd = escape(str(kd)) if kd is not None and not pd.isna(kd) else escape(inisial(r.NamaPembalap))
        kartu_html.append(
            f'<div class="mp-drv{" utama" if i == 0 else ""}"><div class="kode" translate="no">{kd}</div>'
            f'<div class="foto">{gambar}</div><div class="isi">'
            f'<div class="lb">{"Poin terbanyak di tim" if i == 0 else "Pembalap"}</div>'
            f'<div class="nm">{escape(r.NamaPembalap)}</div>'
            f'<div class="ms">Musim {r.Musim} · {angka(r.Balapan, 0)} balapan</div>'
            f'<div class="st"><div><b>{angka(r.Poin)}</b><span>poin</span></div>'
            f'<div><b>{angka(r.Menang, 0)}</b><span>menang</span></div>'
            f'<div><b>{angka(r.Podium, 0)}</b><span>podium</span></div>'
            f'<div><b>{angka(r.TidakFinis, 0)}</b><span>tidak finis</span></div></div></div></div>')
    st.markdown('<div class="mp-drv-grid">' + "".join(kartu_html) + '</div>', unsafe_allow_html=True)


METRIK_BANDING = [   # (label, kunci, pemformat, True bila nilai besar lebih baik)
    ("Total poin", "poin", lambda v: angka(v), True),
    ("Kemenangan", "menang", lambda v: angka(v, 0), True),
    ("Podium", "podium", lambda v: angka(v, 0), True),
    ("Tidak finis", "tidak_finis", lambda v: persen(v), False),
    ("Tidak finis karena mobil rusak", "rusak", lambda v: persen(v), False),
    ("Selisih ke waktu tercepat", "gap", lambda v: persen(v, 2), False),
]


def metrik_tim(d, nama):
    tim, hasil, mobil = (d[k][d[k]["NamaTim"] == nama] for k in ("tim", "hasil", "mobil"))
    td, tk = kpi_keandalan(hasil)
    return {"poin": tim["TotalPoin"].sum(), "menang": tim["Kemenangan"].sum(), "podium": tim["Podium"].sum(),
            "tidak_finis": td, "rusak": tk, "gap": mobil["GapRataPersen"].mean() / 100 if len(mobil) else None}


def bandingkan(d, a, b):
    """Dua tim berdampingan. Batang proporsional terhadap nilai terbesar; nilai yang lebih baik dicetak tebal."""
    ma, mb = metrik_tim(d, a), metrik_tim(d, b)
    wa, wb = MERAH, HITAM     # tim yang sedang dilihat = merah (sorotan), pembanding = hitam
    st.markdown(f'<div class="mp-vs">{avatar("tim", a, 32)}<span style="color:{wa}">{escape(a)}</span>'
                f'<span style="color:{TEKS2};font-weight:400">vs</span>{avatar("tim", b, 32)}<span style="color:{wb}">{escape(b)}</span></div>',
                unsafe_allow_html=True)
    baris = []
    for label, kunci, fmt, besar_baik in METRIK_BANDING:
        va, vb = ma[kunci], mb[kunci]
        ada = va is not None and vb is not None and not pd.isna(va) and not pd.isna(vb)
        puncak = max(va, vb) if ada else 0
        lebar = lambda v: (max(3, v / puncak * 100) if ada and puncak > 0 else 0)
        unggul = None
        if ada and va != vb:
            unggul = "a" if (va > vb) == besar_baik else "b"
        sisi = []
        for kode, v, warna in (("a", va, wa), ("b", vb, wb)):
            teks = fmt(v) if v is not None and not pd.isna(v) else "-"
            sisi.append(f'<div class="r"><div class="bar"><i style="width:{lebar(v) if ada else 0}%;background:{warna}"></i></div>'
                        f'<span class="v{" menang" if unggul == kode else ""}">{teks}</span></div>')
        baris.append(f'<div class="mp-bd"><div class="j">{label}</div>{"".join(sisi)}</div>')
    st.markdown("".join(baris), unsafe_allow_html=True)
    st.caption("Nilai tebal = lebih baik (poin, kemenangan, podium: makin besar makin baik; tidak finis dan selisih ke waktu tercepat: makin kecil makin baik).")


def catatan(teks, ringkas=False):
    """ringkas=True: catatan di kolom Ringkasan; tingginya disamakan agar grafik ketiga kolom sejajar."""
    st.markdown(f'<div class="mp-catatan{" ringkas" if ringkas else ""}">{teks}</div>', unsafe_allow_html=True)


NAMA_TABEL = {"mart.mart_poin_tim": "Poin tim per musim", "mart.mart_poin_pembalap": "Poin pembalap per musim",
              "mart.mart_hasil_balapan": "Hasil per balapan", "mart.mart_kecepatan_mobil": "Kecepatan mobil per musim"}


def sumber(tabel, keterangan=""):
    """Baris kecil di bawah grafik: asal angka, agar setiap angka dapat ditelusuri. Komentar SUS R05 (nama tabel
    terlalu teknis): yang tampil nama yang mudah dibaca; nama tabel data mart dan kolomnya muncul saat kursor
    diarahkan ke ikon ⓘ."""
    nama = ", ".join(NAMA_TABEL.get(t.strip(), t.strip()) for t in tabel.split(","))
    teknis = f"Tabel data mart: {tabel}" + (f" · {keterangan}" if keterangan else "")
    st.markdown(f'<div class="mp-sumber">Sumber data: {escape(nama)} '
                f'<span class="i" title="{escape(teknis)}">&#9432;</span></div>', unsafe_allow_html=True)


LABEL_INSIGHT = [("terjadi", "Apa yang terjadi"), ("mengapa", "Mengapa"), ("dampak", "Dampak"), ("rekomendasi", "Rekomendasi")]


def kotak_insight(d, ringkas=False):
    html = html_insight(d, ringkas)
    if html:
        st.markdown(html, unsafe_allow_html=True)


def html_insight(d, ringkas=False):
    """Panel insight berpola UAS: apa yang terjadi -> mengapa -> dampak -> rekomendasi (kalimat dibentuk dari data).
    Perbaikan M02 dan komentar SUS (R01, R17, R19): kartu bolak-balik; tinggi kartu mengikuti sisi yang teksnya
    terpanjang sehingga seluruh teks terlihat tanpa digulir. ringkas=True (Ringkasan): 'apa yang terjadi' dan
    'rekomendasi' saja."""
    if not d:
        return ""
    # Kartu bolak-balik: sisi depan = insight (Ringkasan: apa yang terjadi; halaman analisis: apa yang terjadi,
    # mengapa, dampak), sisi belakang = rekomendasi. Berbalik saat kursor diarahkan atau kartu disentuh/difokus.
    if ringkas:
        depan = f'<div class="isi"><div class="lb">Apa yang terjadi</div><div class="tx">{escape(d["terjadi"])}</div></div>'
    else:
        depan = '<div class="cols">' + "".join(
            f'<div class="col"><div class="lb">{lb}</div><div class="tx">{escape(d[k])}</div></div>'
            for k, lb in LABEL_INSIGHT if k != "rekomendasi") + '</div>'
    untuk = f'<span class="utk">Untuk: {escape(d["untuk"])}</span>' if d.get("untuk") else ""
    return (
        f'<div class="mp-flip{" ringkas" if ringkas else ""}" tabindex="0"><div class="inner">'
        f'<div class="face depan"><div class="hd">{ikon_svg("lampu", 18)}<span>Insight</span>'
        f'</div>{depan}</div>'
        f'<div class="face belakang"><div class="hd">{ikon_svg("lampu", 18)}<span>Rekomendasi</span>{untuk}</div>'
        f'<div class="isi"><div class="tx">{escape(d["rekomendasi"])}</div></div></div>'
        f'</div></div>')


def unduh(df, nama_berkas, key):
    """Tombol unduh data yang sedang tampil (CSV, terbaca di Excel)."""
    st.download_button("Unduh data (CSV)", df.to_csv(index=False).encode("utf-8-sig"), file_name=nama_berkas,
                       mime="text/csv", key=key, icon=":material/download:")


def kalimat_korelasi(k):
    """Nilai kartu KPI 3.2 dalam kalimat (perbaikan M06): tanda minus pada korelasi mudah dikira 'buruk',
    sehingga kartu menampilkan artinya; angka korelasi tetap tampil di keterangan kartu."""
    if k is None or pd.isna(k):
        return "Data belum cukup"
    if k <= -0.7:
        return "Makin cepat, makin banyak poin"
    if k <= -0.4:
        return "Cenderung: makin cepat, makin banyak poin"
    return "Kecepatan kurang menentukan poin" if k < 0 else "Mobil cepat belum tentu dapat poin"


def ket_kartu_korelasi(k):
    """Keterangan kartu 3.2: arah hubungan dalam kalimat + label kekuatannya."""
    return f"{kalimat_korelasi(k).lower()} · {ket_korelasi(k)}"


def info_korelasi(k):
    asli = "-" if k is None or pd.isna(k) else angka(k, 2).replace("-", "−")
    return ("Kekuatan hubungan antara peringkat kecepatan (selisih ke waktu tercepat) dan peringkat poin, skala 0 sampai 1: "
            "makin dekat ke 1, makin konsisten mobil yang lebih cepat juga meraih poin lebih banyak. Dihitung dengan "
            f"korelasi peringkat Spearman (nilai aslinya {asli}; tanda minus hanya berarti selisih waktu yang kecil "
            "berpasangan dengan poin yang besar, bukan buruk). Menunjukkan hubungan, bukan sebab-akibat.")


def kartu(kolom, kode, judul, nilai, ket, info, sorot=False, teks=False, banding=None, avatar_kartu=True, hero=False):
    """Kartu KPI. teks=True untuk nilai berupa nama. banding = kalimat pembanding dengan musim sebelumnya.
    Kartu tertentu (AVATAR_KARTU) menampilkan monogram/logo/foto di kiri nama; avatar_kartu=False menghilangkannya
    (dipakai pada kartu sempit di Ringkasan). Kartu tim mendapat garis atas berwarna tim."""
    baris_banding = f'<div class="b">{escape(banding)}</div>' if banding else ""
    jenis = AVATAR_KARTU.get(judul)
    nilai_html = (f'<div class="n{" teks" if teks else ""}" title="{escape(str(nilai))}">{escape(str(nilai))}</div>')
    if jenis and avatar_kartu:
        nilai_html = f'<div class="nv">{avatar(jenis, nilai, 34)}{nilai_html}</div>'
    kolom.markdown(
        f'<div class="mp-kartu{" sorot" if sorot else ""}{" hero" if hero else ""}{" ada-av" if jenis and avatar_kartu else ""}" '
        f'>'
        f'<div class="j"><span>{escape(judul)}</span><span class="i" title="{escape(f"KPI {kode}: {info}")}">&#9432;</span></div>'
        f'{nilai_html}<div class="k">{escape(ket)}</div>{baris_banding}</div>', unsafe_allow_html=True)


class _Tangkap:
    """Penampung HTML satu kartu (dipakai Ringkasan untuk menyusun kartu dalam satu grid)."""
    html = ""

    def markdown(self, html, unsafe_allow_html=True):
        self.html = html


class _SlotKartu:
    """Penampung satu kartu. Setelah semua slot dalam satu baris terisi, baris digambar sebagai satu grid."""
    def __init__(self, baris, i):
        self.baris, self.i = baris, i

    def markdown(self, html, unsafe_allow_html=True):
        self.baris.isi[self.i] = html
        if all(x is not None for x in self.baris.isi):
            st.markdown(f'<div class="mp-grid" style="grid-template-columns:repeat(auto-fit, minmax({self.baris.lebar_min}px, 1fr))">'
                        + "".join(self.baris.isi) + "</div>", unsafe_allow_html=True)


class _BarisKartu:
    def __init__(self, n, lebar_min):
        self.isi, self.lebar_min = [None] * n, lebar_min


def baris_kartu(n=4, lebar_min=190):
    """Satu baris berisi n kartu KPI dengan tinggi sama. Grid CSS membuat kartu otomatis turun baris bila layar
    sempit, sehingga teks tidak pernah terpotong pada zoom browser 100%."""
    baris = _BarisKartu(n, lebar_min)
    return [_SlotKartu(baris, i) for i in range(n)]


def tinggi_tabel(baris, maks=420):
    return min(maks, 38 + 35 * max(baris, 1))


NAMA_KLIK = "klik_tim"


def tampilkan(chart, tinggi, key=None, pilih=None):
    """Tampilkan grafik Altair. Bila `pilih` diisi, klik pada grafik akan memilih tim (callback)."""
    chart = (chart.properties(height=tinggi, background="#FFFFFF").configure_view(stroke=None)
             .configure_axis(labelColor=ABU_TUA, titleColor=ABU_TUA, gridColor="#E6E6EA", labelFontSize=12,
                             titleFontSize=12, titleFontWeight="normal")
             .configure_legend(labelColor=ABU_TUA, orient="top", labelFontSize=11.5, labelLimit=0, symbolType="square",
                              symbolSize=60, columnPadding=6, labelOffset=3, padding=0)
             .configure_text(fontSize=12))
    if pilih:
        chart = chart.configure_mark(cursor="pointer")
        st.altair_chart(chart, width="stretch", key=key, on_select=pilih, selection_mode=[NAMA_KLIK])
    else:
        st.altair_chart(chart, width="stretch")


# ---------------------------------------------------------------- interaksi: klik grafik memilih tim
def klik_tim(key, kolom, peta=None, ke_detail=False):
    """Callback: ambil tim yang diklik pada grafik lalu jadikan tim yang disorot di seluruh dashboard."""
    def cb():
        state = st.session_state.get(key)
        try:
            pilihan = state["selection"][NAMA_KLIK]
        except (KeyError, TypeError):
            return
        if isinstance(pilihan, dict):
            pilihan = [pilihan]
        if not pilihan:
            st.session_state["tim_aktif"] = SEMUA
            st.toast("Sorotan tim dibatalkan", icon=":material/restart_alt:")
            return
        nilai = pilihan[0].get(kolom)
        nilai = (peta or {}).get(nilai, nilai)
        if nilai in st.session_state.get("opsi_tim", []):
            st.session_state["tim_aktif"] = nilai
            st.toast(f"Tim disorot: {nilai}", icon=":material/flag:")
            if ke_detail:
                st.session_state["buka_detail"] = True
    return cb


def param_klik(kolom):
    return alt.selection_point(name=NAMA_KLIK, fields=[kolom], on="click", clear="dblclick")


def param_hover(nama, kolom):
    return alt.selection_point(name=nama, fields=[kolom], on="mouseover", clear="mouseout", empty=False)


WARNA_PENYEBAB = alt.Scale(domain=["Mobil rusak", "Insiden", "Lainnya"], range=[MERAH, HITAM, KONTEKS])


# ---------------------------------------------------------------- grafik
def posisi_label(akhir, metrik, semua=False, n_atas=4):
    """Label nama tim di ujung garis (perbaikan M01). Default: tim disorot + n_atas tim teratas musim terakhir;
    semua=True: semua tim. Posisi vertikal label digeser seperlunya agar tidak saling menumpuk."""
    a = akhir.sort_values(metrik, ascending=(metrik != "TotalPoin")).reset_index(drop=True)
    if not semua:
        a = a[a["Sorot"] | (a.index < n_atas)].reset_index(drop=True)
    nilai = a[metrik].astype(float).tolist()
    if metrik == "TotalPoin" and nilai:
        # v2.1: label yang berdekatan dikelompokkan lalu disebar MERATA di sekitar rata-rata titik ujungnya
        # (sebelumnya semua label didorong ke atas, sehingga label Williams/Racing Bulls jauh dari garisnya).
        jarak = max(float(akhir[metrik].max()), 1.0) * 0.042
        kelompok = [[v] for v in nilai]                   # nilai sudah urut dari besar ke kecil
        def posisi(k):                                    # posisi label teratas sebuah kelompok
            return sum(k) / len(k) + jarak * (len(k) - 1) / 2
        gabung = True
        while gabung:
            gabung = False
            for i in range(len(kelompok) - 1):
                bawah_atas = posisi(kelompok[i]) - jarak * (len(kelompok[i]) - 1)
                if bawah_atas - posisi(kelompok[i + 1]) < jarak:
                    kelompok[i:i + 2] = [kelompok[i] + kelompok[i + 1]]
                    gabung = True
                    break
        y = []
        for k in kelompok:
            y += [posisi(k) - jarak * j for j in range(len(k))]
        lantai = 0.0                                      # label tidak di bawah nol agar sumbu tetap mulai dari 0
        if y and y[-1] < lantai:
            y = [v + (lantai - y[-1]) for v in y]
        nilai = y
    return a.assign(LabelY=nilai)


def grafik_tren(tim, sorot_grup, label=True, metrik="TotalPoin", warna_tim=False):
    """Garis per grup tim. metrik = TotalPoin (poin) atau PeringkatTim (peringkat; 1 di atas).
    warna_tim=False (mode Sorotan): merah = tim disorot, abu-abu = tim lain; nama tim disorot dan empat tim teratas
    tampil di ujung garis, nama tim lain muncul saat kursor diarahkan ke garisnya.
    warna_tim=True (mode Warna per tim): setiap tim satu warna dan semua nama tim tampil di ujung garis."""
    agregat = "sum" if metrik == "TotalPoin" else "min"
    data = (tim.groupby(["Tahun", "GrupTim"], as_index=False)[metrik].agg(agregat)
               .sort_values(["GrupTim", "Tahun"]))
    data["Sorot"] = data["GrupTim"].eq(sorot_grup)
    # Segmen baru setiap kali ada musim yang dilewati, agar garis tidak menyambung melintasi musim yang tidak dipilih.
    data["Segmen"] = data["GrupTim"] + "_" + (data.groupby("GrupTim")["Tahun"].diff().fillna(1).gt(1)
                                             .groupby(data["GrupTim"]).cumsum().astype(str))
    rentang = list(range(int(data["Tahun"].min()), int(data["Tahun"].max()) + 1))
    data["NilaiTeks"] = data[metrik].map(lambda v: angka(v, 1 if metrik == "TotalPoin" else 0))
    akhir = data[data["Tahun"] == data["Tahun"].max()]
    hover = param_hover("hover_tren", "GrupTim")
    # v2.1: sumbu tahun kuantitatif (bukan kategori) agar garis penghubung label dapat digambar dari ujung garis
    # ke labelnya. Tampilan sumbu tetap satu tanda per musim.
    lebar_domain = max(rentang[-1] - rentang[0], 0) + (0.6 if len(rentang) > 1 else 1.0)
    awal = rentang[0] - (0.3 if len(rentang) > 1 else 0.5)
    skala_x = alt.Scale(domain=[awal, awal + lebar_domain], nice=False, zero=False)
    x = alt.X("Tahun:Q", title=None, scale=skala_x,
              axis=alt.Axis(labelAngle=0, values=rentang, format="d", grid=False, tickCount=len(rentang)))
    if metrik == "TotalPoin":
        def sumbu_y(kolom):
            return alt.Y(f"{kolom}:Q", axis=sumbu("Total poin"))
        judul_nilai = "Poin"
    else:
        domain_y = [0.5, float(data[metrik].max()) + 0.5]

        def sumbu_y(kolom):
            return alt.Y(f"{kolom}:Q", scale=alt.Scale(reverse=True, nice=False, domain=domain_y),
                         axis=alt.Axis(title="Peringkat tim (1 = juara)", tickMinStep=1, format="d"))
        judul_nilai = "Peringkat"
    y = sumbu_y(metrik)
    urut_tim = akhir.sort_values(metrik, ascending=(metrik != "TotalPoin"))["GrupTim"].tolist()
    urut_tim += sorted(set(data["GrupTim"]) - set(urut_tim))
    skala_tim = alt.Scale(domain=urut_tim, range=[WARNA_TIM.get(t, ABU_TUA) for t in urut_tim])
    if warna_tim:
        warna = alt.Color("GrupTim:N", scale=skala_tim, legend=None)
    else:
        warna = alt.condition("datum.Sorot", alt.value(MERAH), alt.value(KONTEKS))
    garis = alt.Chart(data).mark_line(point=alt.OverlayMarkDef(size=60, filled=True)).encode(
        x=x, y=y, detail="Segmen:N",
        color=warna,
        strokeWidth=alt.condition(hover, alt.value(4.5), alt.value(2.4 if warna_tim else 1.6)),
        order=alt.Order("Sorot:N"),
        tooltip=[alt.Tooltip("GrupTim:N", title="Tim"), alt.Tooltip("Tahun:O", title="Musim"),
                 alt.Tooltip("NilaiTeks:N", title=judul_nilai)],
    ).add_params(hover, param_klik("GrupTim"))
    if not label:
        return garis
    lab = posisi_label(akhir, metrik, semua=warna_tim)
    # Label diletakkan sedikit di kanan ujung garis; garis tipis menghubungkan titik ujung ke labelnya, sehingga
    # label yang terpaksa digeser (karena tim lain berdekatan) tetap jelas milik garis yang mana.
    lab = lab.assign(XLabel=lab["Tahun"] + lebar_domain * 0.035)
    x_lab = alt.X("XLabel:Q", scale=skala_x)
    teks = dict(x=x_lab, y=sumbu_y("LabelY"), text="GrupTim:N")
    hubung = dict(x=x, y=y, x2="XLabel:Q", y2="LabelY:Q")
    if warna_tim:
        lapisan = [alt.Chart(lab).mark_rule(strokeWidth=1, opacity=0.7).encode(
                       color=alt.Color("GrupTim:N", scale=skala_tim, legend=None), **hubung),
                   alt.Chart(lab).mark_text(align="left", dx=3, fontSize=11.5, fontWeight="bold").encode(
                       color=alt.Color("GrupTim:N", scale=skala_tim, legend=None), **teks)]
    else:
        sisa = akhir[~akhir["GrupTim"].isin(lab["GrupTim"])]
        lapisan = [
            alt.Chart(lab).mark_rule(strokeWidth=1, color=ABU, opacity=0.7).encode(**hubung),
            alt.Chart(lab[~lab["Sorot"]]).mark_text(align="left", dx=3, fontSize=11.5, color=ABU_TUA).encode(**teks),
            alt.Chart(lab[lab["Sorot"]]).mark_text(align="left", dx=3, fontSize=12, fontWeight="bold", color=MERAH)
            .encode(**teks),
            # nama tim yang belum berlabel muncul saat kursor diarahkan ke garisnya
            alt.Chart(sisa).mark_text(align="left", dx=8, fontSize=11.5, fontWeight="bold", color=HITAM)
            .encode(x=x, y=y, text="GrupTim:N").transform_filter({"param": "hover_tren", "empty": False}),
        ]
    return alt.layer(garis, *lapisan).properties(padding={"left": 5, "top": 5, "bottom": 5, "right": 115})


def grafik_sebaran(mobil, sorot_tim=None, warna="Tim"):
    """warna = 'Tim' (sorot tim / 3 besar) atau 'Pemasok mesin' (satu warna per pemasok)."""
    data = mobil.copy()
    if warna == "Pemasok mesin":
        data["Kelompok"] = data["GrupPemasokMesin"]
        urut = sorted(data["Kelompok"].unique())
        skala = alt.Scale(domain=urut, range=(PALET_KATEGORI * 3)[:len(urut)])
    elif sorot_tim:
        data["Kelompok"] = data["NamaTim"].eq(sorot_tim).map({True: sorot_tim, False: "Tim lain"})
        skala = alt.Scale(domain=[sorot_tim, "Tim lain"], range=[MERAH, ABU])
    else:
        data["Kelompok"] = data["PeringkatPoin"].le(3).map({True: "3 besar musim itu", False: "Lainnya"})
        skala = alt.Scale(domain=["3 besar musim itu", "Lainnya"], range=[MERAH, ABU])
    data["GapTeks"] = data["GapRataPersen"].map(lambda v: angka(v, 3) + "%")
    data["PoinTeks"] = data["TotalPoin"].map(angka)
    hover = param_hover("hover_mobil", "carId")
    return alt.Chart(data).mark_circle(opacity=0.9, stroke="#FFFFFF", strokeWidth=1).encode(
        x=alt.X("GapRataPersen:Q", axis=sumbu("Selisih ke waktu tercepat (%), kiri = cepat", des=1)),
        y=alt.Y("TotalPoin:Q", axis=sumbu("Poin semusim")),
        # legenda berbentuk bulat seperti titiknya (perbaikan M04; bawaan legenda dashboard = kotak)
        color=alt.Color("Kelompok:N", scale=skala, title=None, legend=alt.Legend(symbolType="circle")),
        size=alt.condition(hover, alt.value(260), alt.value(90)),
        tooltip=[alt.Tooltip("NamaTim:N", title="Tim"), alt.Tooltip("Tahun:O", title="Musim"),
                 alt.Tooltip("Chassis:N", title="Mobil"), alt.Tooltip("GrupPemasokMesin:N", title="Pemasok mesin"),
                 alt.Tooltip("GapTeks:N", title="Selisih ke waktu tercepat"),
                 alt.Tooltip("PoinTeks:N", title="Poin"), alt.Tooltip("PeringkatPoin:Q", title="Peringkat poin")],
    ).add_params(hover, param_klik("NamaTim"))


def grafik_perebutan(hasil, tahun, n):
    """Poin kumulatif balapan utama per putaran untuk n pembalap teratas pada satu musim (tanpa poin sprint)."""
    h = hasil[hasil["Tahun"] == tahun]
    urut = h.groupby("NamaPembalap")["points"].sum().sort_values(ascending=False).head(n).index.tolist()
    g = (h[h["NamaPembalap"].isin(urut)].groupby(["NamaPembalap", "Putaran", "NamaBalapan"], as_index=False)["points"]
         .sum().sort_values(["NamaPembalap", "Putaran"]))
    g["Kumulatif"] = g.groupby("NamaPembalap")["points"].cumsum()
    g["KumulatifTeks"] = g["Kumulatif"].map(angka)
    legenda = alt.selection_point(name="legenda_perebutan", fields=["NamaPembalap"], bind="legend")
    hover = param_hover("hover_perebutan", "NamaPembalap")
    return alt.Chart(g).mark_line(point=alt.OverlayMarkDef(size=36, filled=True)).encode(
        x=alt.X("Putaran:Q", axis=alt.Axis(title="Putaran balapan", tickMinStep=1, format="d")),
        y=alt.Y("Kumulatif:Q", axis=sumbu("Poin kumulatif (balapan utama)")),
        color=alt.Color("NamaPembalap:N", scale=alt.Scale(domain=urut, range=(PALET_PEMBALAP * 2)[:len(urut)]), title=None),
        opacity=alt.condition(legenda, alt.value(1), alt.value(0.15)),
        strokeWidth=alt.condition(hover, alt.value(4), alt.value(2)),
        tooltip=[alt.Tooltip("NamaPembalap:N", title="Pembalap"), alt.Tooltip("NamaBalapan:N", title="Balapan"),
                 alt.Tooltip("Putaran:Q", title="Putaran"), alt.Tooltip("KumulatifTeks:N", title="Poin kumulatif")],
    ).add_params(legenda, hover)


def grafik_tidak_finis_musim(hasil):
    k = komposisi_tidak_finis(hasil, "Tahun")
    legenda = alt.selection_point(name="legenda_musim", fields=["Penyebab"], bind="legend")
    return alt.Chart(k).mark_bar(size=34).encode(
        x=alt.X("Tahun:O", title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("persen:Q", stack=True, axis=sumbu("% hasil balapan")),
        color=alt.Color("Penyebab:N", scale=WARNA_PENYEBAB, title=None),
        opacity=alt.condition(legenda, alt.value(1), alt.value(0.2)),
        order=alt.Order("Urutan:Q"),
        tooltip=[alt.Tooltip("Tahun:O", title="Musim"), alt.Tooltip("Penyebab:N"), alt.Tooltip("Arti:N", title="Artinya"),
                 alt.Tooltip("PersenTeks:N", title="% hasil balapan"), alt.Tooltip("jumlah:Q", title="Jumlah")],
    ).add_params(legenda)


# ---------------------------------------------------------------- halaman
CTX = {}


def halaman_ringkasan():
    ctx = CTX
    kepala("Ringkasan performa F1 · MyPit", ctx, tampil_tim=False,
           untuk="Team Principal · Performance Analysis Department")
    d = ctx["d"]
    tim, pemb, hasil, mobil = d["tim"], d["pembalap"], d["hasil"], d["mobil"]
    pt, pp = peringkat(tim, "NamaTim"), peringkat(pemb, "NamaPembalap")
    selisih = pt["TotalPoin"].iloc[0] - pt["TotalPoin"].iloc[1] if len(pt) > 1 else None
    tidak_finis, teknis = kpi_keandalan(hasil)
    kor = korelasi_peringkat(mobil)
    grup_teratas = tim.loc[tim["NamaTim"] == pt["NamaTim"].iloc[0], "GrupTim"].iloc[0]
    b = Banding(ctx)
    td_lalu, tk_lalu = kpi_keandalan(b.d["hasil"]) if b.ada else (None, None)
    gap_lalu = b.d["mobil"]["GapRataPersen"].mean() / 100 if b.ada else None
    kor_lalu = korelasi_peringkat(b.d["mobil"]) if b.ada else None

    # Tata letak Ringkasan: satu pita per analisis. Di kiri dua kartu KPI (kartu pertama bergaya utama), di kanan
    # grafik yang lebar, lalu kartu insight selebar halaman. Tinggi tumpukan kartu = tinggi kartu grafik, sehingga
    # keduanya selalu sejajar dan grafik tidak terhimpit walau panel kiri terbuka.
    def pita(judul, tanya, ikon, kartu_atas, kartu_bawah, gambar, keterangan, tabel, insight_):
        judul_grup(judul, tanya, ikon=ikon)
        kiri, kanan = st.columns([1, 2], gap="medium")
        with kiri:
            st.markdown(f'<div class="mp-pita-kartu">{kartu_atas}{kartu_bawah}</div>', unsafe_allow_html=True)
        with kanan:
            gambar()
            st.markdown(f'<div class="mp-catatan pita">{keterangan}</div>', unsafe_allow_html=True)
            sumber(tabel)
        kotak_insight(insight_, ringkas=True)

    sel = {k: _Tangkap() for k in ("11", "12", "21", "22", "31", "32")}
    kartu(sel["11"], "1.1", "Tim teratas", pt["NamaTim"].iloc[0],
          f'{angka(pt["TotalPoin"].iloc[0])} poin · unggul {angka(selisih)} dari peringkat 2',
          "Tim dengan total poin (balapan utama + sprint) terbanyak pada musim terpilih. "
          "Peringkat 2 = tim di posisi kedua.", teks=True, banding=b.nama("tim", "NamaTim"), hero=True)
    kartu(sel["12"], "1.2", "Pembalap teratas", pp["NamaPembalap"].iloc[0], f'{angka(pp["TotalPoin"].iloc[0])} poin',
          "Pembalap dengan total poin (balapan utama + sprint) terbanyak pada musim terpilih.", teks=True,
          banding=b.nama("pembalap", "NamaPembalap"))
    kartu(sel["21"], "2.1", "Tidak finis", persen(tidak_finis), f"dari {angka(len(hasil), 0)} hasil balapan",
          "Persentase hasil balapan yang tidak diklasifikasikan di hasil resmi "
          "(gagal menyelesaikan jarak minimum).", banding=b.persen(tidak_finis, td_lalu), hero=True)
    kartu(sel["22"], "2.2", "Tidak finis karena mobil rusak", persen(teknis), "dari semua hasil balapan",
          "Persentase hasil balapan yang tidak finis karena masalah teknis mobil (mesin, rem, girboks, dll.). "
          "Ini penyebab yang paling bisa diperbaiki tim.", sorot=True, banding=b.persen(teknis, tk_lalu))
    kartu(sel["31"], "3.1", "Selisih ke waktu tercepat", persen(mobil["GapRataPersen"].mean() / 100, 2), "makin kecil, makin cepat",
          "Rata-rata selisih waktu kualifikasi terbaik mobil terhadap waktu tercepat (istilah F1: gap ke pole), dalam persen.",
          banding=b.persen(mobil["GapRataPersen"].mean() / 100, gap_lalu, des=2), hero=True)
    kartu(sel["32"], "3.2", "Kecepatan vs poin", f"{kekuatan_korelasi(kor)} dari 1", ket_kartu_korelasi(kor),
          info_korelasi(kor), banding=b.netral(f"{kekuatan_korelasi(kor_lalu)} dari 1"))

    pita("1 · Tren poin", "Siapa yang paling unggul, dan bagaimana perubahannya?", "trofi",
         sel["11"].html, sel["12"].html,
         lambda: tampilkan(grafik_tren(tim, grup_teratas, label=True), 300, key="r_tren",
                           pilih=klik_tim("r_tren", "GrupTim", ctx["grup_ke_tim"], ke_detail=True)),
         f'<b>Merah</b> = {escape(grup_teratas)}. Arahkan kursor ke garis untuk melihat nama tim; '
         f'<b>klik garis</b> untuk membuka detail tim itu.', "mart.mart_poin_tim", ins.insight_tren(tim, pemb))
    pita("2 · Keandalan", "Seberapa sering tidak finis, dan karena apa?", "perkakas",
         sel["21"].html, sel["22"].html,
         lambda: tampilkan(grafik_tidak_finis_musim(hasil), 300),
         'Tinggi batang = persentase tidak finis. <b>Lainnya</b> = mundur, didiskualifikasi, dan sejenisnya. '
         '<b>Klik penyebab</b> di legenda untuk menonjolkannya.', "mart.mart_hasil_balapan", ins.insight_keandalan(hasil))
    pita("3 · Kecepatan vs hasil", "Apakah mobil yang cepat selalu dapat poin banyak?", "kecepatan",
         sel["31"].html, sel["32"].html,
         lambda: tampilkan(grafik_sebaran(mobil), 300, key="r_mobil", pilih=klik_tim("r_mobil", "NamaTim", ke_detail=True)),
         'Satu titik = satu mobil (tim per musim). <b>Klik titik</b> untuk membuka detail tim itu.',
         "mart.mart_kecepatan_mobil", ins.insight_kecepatan(mobil))

    judul_grup("Konteks: juara tiap musim",
               "Tim dan pembalap dengan poin terbanyak di tiap musim. Bingkai merah = musim yang sedang ditampilkan "
               "(semua musim berbingkai merah bila Semua dipilih).",
               ikon="trofi")
    lajur_musim(ctx["data"], ctx["tahun"])
    sumber("mart.mart_poin_tim, mart.mart_poin_pembalap", "kolom PeringkatTim dan PeringkatPembalap = 1")


def tautan_detail(ctx):
    if ctx["tim"]:
        st.page_link(HALAMAN_DETAIL, label=f"Lihat detail {ctx['tim']}", icon=":material/arrow_forward:")


def halaman_tren():
    ctx = CTX
    kepala("Tren poin pembalap dan tim", ctx, untuk="Team Principal · Commercial and Partnerships")
    tim, pemb = ctx["d"]["tim"], ctx["d"]["pembalap"]
    pt, pp = peringkat(tim, "NamaTim"), peringkat(pemb, "NamaPembalap")
    b = Banding(ctx)
    k1, k2, k3, k4 = baris_kartu()
    kartu(k1, "1.1", "Tim teratas", pt["NamaTim"].iloc[0],
          f'{angka(pt["TotalPoin"].iloc[0])} poin · unggul {angka(pt["TotalPoin"].iloc[0] - pt["TotalPoin"].iloc[1])} dari peringkat 2',
          "Dihitung untuk semua tim, tidak terpengaruh tim yang disorot. Peringkat 2 = tim di posisi kedua.", teks=True,
          banding=b.nama("tim", "NamaTim"))
    kartu(k2, "1.2", "Pembalap teratas", pp["NamaPembalap"].iloc[0], f'{angka(pp["TotalPoin"].iloc[0])} poin',
          "Dihitung untuk semua pembalap, tidak terpengaruh tim yang disorot.", teks=True,
          banding=b.nama("pembalap", "NamaPembalap"))
    if ctx["tim"]:
        rinci = tim[tim["NamaTim"] == ctx["tim"]]
        posisi = pt.index[pt["NamaTim"] == ctx["tim"]]
        kartu(k3, "1.3", f"Poin {ctx['tim']}", angka(rinci["TotalPoin"].sum()),
              f"peringkat {posisi[0] + 1} dari {len(pt)} tim" if len(posisi) else "tidak berlomba di periode ini",
              "Total poin tim yang disorot pada musim terpilih.", sorot=True)
        kartu(k4, "1.4", f"Kemenangan {ctx['tim']}", angka(rinci["Kemenangan"].sum(), 0),
              f'{angka(rinci["Podium"].sum(), 0)} podium',
              "Jumlah kemenangan dan podium (finis 3 besar) di balapan utama.", sorot=True)
    else:
        menang = tim.groupby("NamaTim")["Kemenangan"].sum().sort_values(ascending=False)
        kartu(k3, "1.3", "Total poin semua tim", angka(tim["TotalPoin"].sum()),
              f'{angka(tim["NamaTim"].nunique(), 0)} tim · balapan utama + sprint',
              "Jumlah poin seluruh tim pada musim terpilih. Pilih tim di panel kiri untuk melihat poin satu tim.")
        kartu(k4, "1.4", "Kemenangan terbanyak (tim)", menang.index[0], f"{angka(menang.iloc[0], 0)} kemenangan",
              "Tim dengan kemenangan terbanyak di balapan utama pada musim terpilih.", teks=True)
    kotak_insight(ins.insight_tren(tim, pemb))

    sorot = ctx["grup_tim"] or tim.loc[tim["NamaTim"] == pt["NamaTim"].iloc[0], "GrupTim"].iloc[0]
    # Tiap grafik memakai lebar penuh agar tidak terhimpit walau panel kiri terbuka.
    tab_tren, tab_balapan = st.tabs(["Tren poin tim dan pembalap", "Perebutan juara balapan demi balapan"])
    with tab_tren:
        judul_grup("Bagaimana poin tim berubah dari musim ke musim?",
                   f"Mode Sorotan: merah = {escape(sorot)}; nama tim ada di ujung garis, arahkan kursor ke garis lain untuk "
                   "melihat namanya. Mode <b>Warna per tim</b>: setiap tim memakai warnanya sendiri. <b>Klik garis</b> untuk "
                   "menyorot tim; klik dua kali untuk batal. "
                   "Tim yang berganti nama digabung "
                   "(Alfa Romeo → Sauber; AlphaTauri dan RB F1 Team → Racing Bulls).")
        ka, kb, _ = st.columns([1, 1, 1], gap="small")
        with ka:
            tampilan = st.segmented_control("Tampilan grafik", ["Total poin", "Peringkat tim"], default="Total poin",
                                            key="tampilan_tren",
                                            help="Total poin = jumlah poin per musim. Peringkat tim = posisi tim di klasemen tiap musim.") \
                or "Total poin"
        with kb:
            mode_warna = st.segmented_control(
                "Warna garis", ["Sorotan", "Warna per tim"], default="Sorotan", key="warna_tren",
                help="Sorotan: merah = tim disorot, abu-abu = tim lain, nama empat tim teratas di ujung garis. "
                     "Warna per tim: setiap tim memakai warna identitasnya; tim berwarna mirip dibedakan "
                     "dengan nada (misalnya Red Bull biru tua, Williams biru muda).") or "Sorotan"
        tampilkan(grafik_tren(tim, sorot, metrik="TotalPoin" if tampilan == "Total poin" else "PeringkatTim",
                              warna_tim=mode_warna == "Warna per tim"), 400,
                  key="t_tren", pilih=klik_tim("t_tren", "GrupTim", ctx["grup_ke_tim"]))
        sumber("mart.mart_poin_tim", "kolom TotalPoin dan PeringkatTim, dijumlahkan per GrupTim")
        tautan_detail(ctx)
        with st.expander("Lihat angka poin per tim per musim"):
            matriks = tim.pivot_table(index="GrupTim", columns="Tahun", values="TotalPoin", aggfunc="sum")
            matriks["Total"] = matriks.sum(axis=1)
            matriks = matriks.sort_values("Total", ascending=False)
            matriks.index.name = "Tim"
            matriks.columns = [str(c) for c in matriks.columns]
            st.dataframe(tabel_id(matriks, {c: 1 for c in matriks.columns}), width="stretch",
                         height=tinggi_tabel(len(matriks)))
            unduh(matriks.reset_index(), "mypit_poin_tim_per_musim.csv", "unduh_tren")
        judul_grup("Siapa pembalap teratas?",
                   "10 pembalap teratas. Poin = balapan utama + sprint; kemenangan dan podium = balapan utama.")
        metrik = st.segmented_control("Urutkan menurut", ["Total poin", "Kemenangan", "Podium"], default="Total poin",
                                      key="metrik_pembalap") or "Total poin"
        kolom = {"Total poin": "TotalPoin", "Kemenangan": "Kemenangan", "Podium": "Podium"}[metrik]
        top = peringkat(pemb, "NamaPembalap", kolom).head(10).copy()
        top["Teratas"] = top.index == 0
        top["NilaiTeks"] = top[kolom].map(angka)
        hover = param_hover("hover_pembalap", "NamaPembalap")
        x = alt.X(f"{kolom}:Q", axis=sumbu(metrik, tickMinStep=1),
                  scale=alt.Scale(domain=[0, max(top[kolom].max(), 1) * 1.3], nice=False))
        y = alt.Y("NamaPembalap:N", sort="-x", title=None, axis=alt.Axis(labelOverlap=False))
        batang = alt.Chart(top).mark_bar(cornerRadiusEnd=3).encode(
            x=x, y=y,
            color=alt.condition("datum.Teratas", alt.value(MERAH), alt.value(HITAM)),
            opacity=alt.condition(hover, alt.value(1), alt.value(0.85)),
            tooltip=[alt.Tooltip("NamaPembalap:N", title="Pembalap"), alt.Tooltip("NilaiTeks:N", title=metrik)],
        ).add_params(hover)
        teks = alt.Chart(top).mark_text(align="left", dx=5, color=ABU_TUA).encode(x=x, y=y, text="NilaiTeks:N")
        tampilkan(alt.layer(batang, teks).properties(padding={"left": 5, "top": 5, "bottom": 5, "right": 30}), 380)
        sumber("mart.mart_poin_pembalap")
    with tab_balapan:
        musim_opsi = sorted(ctx["tahun"])
        if st.session_state.get("musim_perebutan") not in musim_opsi:
            st.session_state["musim_perebutan"] = musim_opsi[-1]
        ca, cb = st.columns(2, gap="small")
        with ca:
            musim = st.selectbox("Musim", musim_opsi, key="musim_perebutan")
        with cb:
            n_pemb = st.slider("Jumlah pembalap", 3, 10, 5, key="n_perebutan")
        judul_grup("Siapa memimpin klasemen setelah tiap balapan?",
                   "Poin kumulatif dari balapan utama saja (tanpa sprint), sehingga angka akhir dapat lebih kecil dari "
                   "total poin pada KPI. <b>Klik legenda</b> untuk menonjolkan satu pembalap.")
        tampilkan(grafik_perebutan(ctx["d"]["hasil"], musim, n_pemb), 380)
        sumber("mart.mart_hasil_balapan", "kolom points per Putaran, balapan utama saja")


def halaman_keandalan():
    ctx = CTX
    kepala("Keandalan: seberapa sering tidak finis dan apa penyebabnya", ctx,
           untuk="Technical Director · Race Operations")
    hasil_semua = ctx["d"]["hasil"]
    hasil = hasil_semua[hasil_semua["NamaTim"] == ctx["tim"]] if ctx["tim"] else hasil_semua
    tidak_finis, teknis = kpi_keandalan(hasil)
    siapa = ctx["tim"] or "semua tim"
    td = hasil[hasil["TidakDiklasifikasikan"] == 1]
    b = Banding(ctx)
    td_lalu, tk_lalu = kpi_keandalan(b.tim("hasil", ctx["grup_tim"])) if b.ada else (None, None)
    nama_lalu = b.nama_lalu(ctx["grup_tim"], ctx["tim"]) if b.ada else ""
    k1, k2, k3, k4 = baris_kartu()
    insiden = kpi_insiden(hasil)
    ins_lalu = kpi_insiden(b.tim("hasil", ctx["grup_tim"])) if b.ada else None
    kartu(k1, "2.1", f"Tidak finis ({siapa})", persen(tidak_finis), f"dari {angka(len(hasil), 0)} hasil balapan",
          "Persentase hasil balapan yang tidak diklasifikasikan di hasil resmi.",
          banding=b.persen(tidak_finis, td_lalu, catatan=nama_lalu))
    kartu(k2, "2.2", f"Tidak finis karena mobil rusak ({siapa})", persen(teknis), "dari semua hasil balapan",
          "Persentase hasil balapan yang tidak finis karena masalah teknis mobil.", sorot=True,
          banding=b.persen(teknis, tk_lalu, catatan=nama_lalu))
    hitung = td["Status"].value_counts()
    teratas = hitung[hitung == hitung.max()].index.tolist() if len(hitung) else []
    tampil = teratas[:3]
    lebih = f" +{len(teratas) - 3} lainnya" if len(teratas) > 3 else ""
    kartu(k3, "2.3", "Penyebab terbanyak", (", ".join(STATUS_ID.get(x, x) for x in tampil) + lebih) or "-",
          (f'{", ".join(tampil)}{lebih} · {angka(hitung.max(), 0)} kali' + (" (seri)" if len(teratas) > 1 else ""))
          if teratas else "tidak ada",
          "Penyebab tidak finis yang paling sering muncul. Istilah resmi F1 ditulis di bawahnya.", teks=True)
    kartu(k4, "2.4", f"Tidak finis karena insiden ({siapa})", persen(insiden), "dari semua hasil balapan",
          "Persentase hasil balapan yang tidak finis karena insiden di lintasan (tabrakan, kecelakaan, dan sejenisnya), "
          "bukan karena kerusakan mobil.", banding=b.persen(insiden, ins_lalu, catatan=nama_lalu))
    kotak_insight(ins.insight_keandalan(hasil_semua, ctx["tim"]))
    keterangan_penyebab()

    # Kedua grafik memakai lebar penuh (bertumpuk) agar label penyebab dan nama tim tidak terhimpit.
    judul_grup("Apa penyebab tidak finis yang paling sering?",
               f"10 penyebab terbanyak ({escape(siapa)}); istilah resmi F1 muncul saat kursor diarahkan. <b>Klik legenda</b> untuk "
               "menonjolkan satu jenis penyebab.")
    p = td.groupby(["Status", "KategoriStatus"]).size().rename("Jumlah").reset_index()
    p = p.sort_values("Jumlah", ascending=False).head(10)
    p["Penyebab"] = p["KategoriStatus"].map(penyebab)
    p["Arti"] = p["Penyebab"].map(ARTI_PENYEBAB)
    p["Nama"] = p["Status"].map(status_id)                      # contoh: "Tabrakan (Collision)" untuk tooltip
    p["Label"] = p["Status"].map(lambda x: STATUS_ID.get(x, x))  # label sumbu lebih pendek agar legenda tidak terpotong
    legenda = alt.selection_point(name="legenda_penyebab", fields=["Penyebab"], bind="legend")
    tampilkan(alt.Chart(p).mark_bar(cornerRadiusEnd=3).encode(
        x=alt.X("Jumlah:Q", axis=sumbu("Jumlah kejadian", tickMinStep=1)),
        y=alt.Y("Label:N", sort="-x", title=None, axis=alt.Axis(labelOverlap=False, labelLimit=260)),
        color=alt.Color("Penyebab:N", scale=WARNA_PENYEBAB, title=None),
        opacity=alt.condition(legenda, alt.value(1), alt.value(0.2)),
        tooltip=[alt.Tooltip("Nama:N", title="Penyebab"), alt.Tooltip("Penyebab:N", title="Jenis"),
                 alt.Tooltip("Arti:N", title="Artinya"),
                 "Jumlah:Q"]).add_params(legenda),
        max(320, 34 * len(p)))
    sumber("mart.mart_hasil_balapan", "kolom Status dan KategoriStatus, hanya TidakDiklasifikasikan = 1")
    judul_grup("Tim mana yang paling sering tidak finis?",
               "Persentase hasil tidak finis per tim, menurut penyebab. <b>Klik batang</b> untuk menyorot tim; "
               "tim yang disorot diberi tanda ▶ dan latar merah muda.")
    # perbaikan M08: urutan bisa dipilih per penyebab; penyebab terpilih digambar paling kiri agar mudah dibandingkan
    urut_menurut = st.segmented_control("Urutkan menurut", ["Total tidak finis", "Mobil rusak", "Insiden"],
                                        default="Total tidak finis", key="urut_andal",
                                        help="Urutkan tim menurut total tidak finis atau menurut satu penyebab.") \
        or "Total tidak finis"
    k2 = komposisi_tidak_finis(hasil_semua, "NamaTim")
    k2["Tim"] = k2["NamaTim"].map(lambda n: f"▶ {n}" if n == ctx["tim"] else n)
    total = k2.groupby("Tim")["persen"].sum()
    if urut_menurut == "Total tidak finis":
        kunci = total
    else:
        kunci = k2[k2["Penyebab"] == urut_menurut].groupby("Tim")["persen"].sum().reindex(total.index, fill_value=0)
        k2["Urutan"] = k2["Penyebab"].map(
            {urut_menurut: 0, **{p: i + 1 for i, p in enumerate(x for x in ["Mobil rusak", "Insiden", "Lainnya"]
                                                            if x != urut_menurut)}})
    urut = (pd.DataFrame({"kunci": kunci, "total": total}).sort_values(["kunci", "total"], ascending=False)
            .index.tolist())
    hover = param_hover("hover_andal", "NamaTim")
    y_tim = alt.Y("Tim:N", sort=urut, title=None, axis=alt.Axis(labelOverlap=False))
    batang = alt.Chart(k2).mark_bar(size=22).encode(
        x=alt.X("persen:Q", stack=True, axis=sumbu("% hasil balapan")),
        y=y_tim,
        color=alt.Color("Penyebab:N", scale=WARNA_PENYEBAB, title=None),
        order=alt.Order("Urutan:Q"),
        tooltip=[alt.Tooltip("NamaTim:N", title="Tim"), "Penyebab:N", alt.Tooltip("Arti:N", title="Artinya"),
                 alt.Tooltip("PersenTeks:N", title="% hasil balapan"), alt.Tooltip("jumlah:Q", title="Jumlah")],
    ).add_params(hover, param_klik("NamaTim"))
    # v2.1: baris tim yang disorot (atau diarahkan kursor) diberi LATAR sorotan di belakang batang; batang sendiri tidak
    # diberi garis tepi, karena garis tepi menimpa tepi batang sehingga segmen merah tampak terpotong.
    k_total = k2.groupby(["Tim", "NamaTim"], as_index=False)["persen"].sum()
    k_total["Ujung"] = float(k_total["persen"].max())   # selebar batang terpanjang; sumbu tidak melebar
    latar = alt.Chart(k_total).mark_bar(size=32, cornerRadius=6).encode(
        x=alt.X("Ujung:Q"), y=y_tim, tooltip=alt.value(None))
    if ctx["tim"]:
        latar = latar.encode(color=alt.value("#FDDCD9")).transform_filter(alt.datum.NamaTim == ctx["tim"])
    else:
        latar = latar.encode(color=alt.value("#F1F1F4")).transform_filter({"param": "hover_andal", "empty": False})
    tampilkan(alt.layer(latar, batang), max(360, 34 * len(urut)), key="k_tim", pilih=klik_tim("k_tim", "NamaTim"))
    sumber("mart.mart_hasil_balapan")
    tautan_detail(ctx)
    unduh(k2[["NamaTim", "Penyebab", "jumlah", "n", "persen"]].rename(
        columns={"NamaTim": "Tim", "jumlah": "Jumlah", "n": "HasilBalapan", "persen": "Persen"}),
        "mypit_tidak_finis_per_tim.csv", "unduh_andal")


def halaman_kecepatan():
    ctx = CTX
    kepala("Kecepatan mobil vs hasil balapan", ctx, untuk="Technical Director · Race Operations")
    mobil = ctx["d"]["mobil"]
    kor = korelasi_peringkat(mobil)
    pilih = mobil[mobil["NamaTim"] == ctx["tim"]] if ctx["tim"] else mobil
    siapa = ctx["tim"] or "semua tim"
    b = Banding(ctx)
    gap_lalu = b.tim("mobil", ctx["grup_tim"])["GapRataPersen"].mean() / 100 if b.ada else None
    kor_lalu = korelasi_peringkat(b.d["mobil"]) if b.ada else None
    nama_lalu = b.nama_lalu(ctx["grup_tim"], ctx["tim"]) if b.ada else ""
    k1, k2, k3, k4 = baris_kartu()
    kartu(k1, "3.1", f"Selisih ke waktu tercepat ({siapa})", persen(pilih["GapRataPersen"].mean() / 100, 2), "makin kecil, makin cepat",
          "Rata-rata selisih waktu kualifikasi terbaik mobil terhadap waktu tercepat (istilah F1: gap ke pole), dalam persen.", sorot=bool(ctx["tim"]),
          banding=b.persen(pilih["GapRataPersen"].mean() / 100, gap_lalu, des=2, catatan=nama_lalu))
    kartu(k2, "3.2", "Kecepatan vs poin", f"{kekuatan_korelasi(kor)} dari 1", ket_kartu_korelasi(kor) + " (semua tim)",
          info_korelasi(kor) + " Selalu dihitung untuk semua tim.",
          banding=b.netral(f"{kekuatan_korelasi(kor_lalu)} dari 1"))
    kartu(k3, "3.3", "Lebih baik dari kecepatannya", f'{(pilih["SelisihPeringkat"] > 0).sum()} mobil',
          f"dari {len(pilih)} mobil", "Mobil yang peringkat poinnya lebih baik daripada peringkat kecepatannya.")
    kartu(k4, "3.4", "Lebih buruk dari kecepatannya", f'{(pilih["SelisihPeringkat"] < 0).sum()} mobil',
          f"dari {len(pilih)} mobil", "Mobil yang peringkat poinnya lebih buruk daripada peringkat kecepatannya.")
    kotak_insight(ins.insight_kecepatan(mobil))

    # Grafik sebaran dan tabel memakai lebar penuh (bertumpuk) agar tidak terhimpit.
    judul_grup("Apakah mobil yang cepat selalu dapat poin banyak?",
               "Satu titik = satu mobil. Kiri atas = cepat dan poin banyak. <b>Klik titik</b> untuk menyorot timnya; "
               "klik dua kali untuk batal.")
    warna = st.segmented_control("Warna titik menurut", ["Tim disorot", "Pemasok mesin"], default="Tim disorot",
                                 key="warna_sebaran",
                                 help="Pemasok mesin: Mercedes, Ferrari, Honda RBPT, atau Renault.") or "Tim disorot"
    tampilkan(grafik_sebaran(mobil, ctx["tim"], "Pemasok mesin" if warna == "Pemasok mesin" else "Tim"), 430,
              key="c_mobil", pilih=klik_tim("c_mobil", "NamaTim"))
    sumber("mart.mart_kecepatan_mobil", "kolom GapRataPersen dan TotalPoin")
    tautan_detail(ctx)
    judul_grup("Peringkat kecepatan vs peringkat poin",
               "Selisih positif = hasil lebih baik dari kecepatannya; negatif = lebih buruk. "
               "Klik judul kolom untuk mengurutkan.")
    tabel = pilih.sort_values(["Tahun", "PeringkatPoin"]).assign(
        Mobil=lambda x: x["NamaTim"] + " " + x["Tahun"].astype(str))[
        ["Mobil", "GapRataPersen", "PeringkatKecepatan", "PeringkatPoin", "SelisihPeringkat"]]
    st.dataframe(tabel_id(tabel, {"GapRataPersen": 3}, {"SelisihPeringkat": lambda v: f"{v:+d}" if v else "0"}), hide_index=True, width="stretch",
                 height=tinggi_tabel(len(tabel), 430), column_config={
                     # lebar kolom tetap (px): tabel kini selebar halaman, kolom cukup lebar untuk judul lengkap
                     "Mobil": st.column_config.TextColumn("Mobil (tim, musim)", width=240),
                     "GapRataPersen": st.column_config.Column("Ke waktu tercepat (%)", width=160,
                                                               help="Selisih ke waktu tercepat (gap ke pole), dalam persen"),
                     "PeringkatKecepatan": st.column_config.NumberColumn("Peringkat cepat", format="%d", width=130,
                                                                         help="Peringkat kecepatan pada musim itu"),
                     "PeringkatPoin": st.column_config.NumberColumn("Peringkat poin", format="%d", width=120,
                                                                    help="Peringkat poin pada musim itu"),
                     "SelisihPeringkat": st.column_config.Column("Selisih", width=90,
                                                                 help="Positif = hasil lebih baik dari kecepatannya"),
                 })
    sumber("mart.mart_kecepatan_mobil", "kolom PeringkatKecepatan, PeringkatPoin, SelisihPeringkat")
    unduh(tabel, "mypit_kecepatan_vs_poin.csv", "unduh_cepat")


def halaman_detail():
    ctx = CTX
    d = ctx["d"]
    nama = ctx["tim_detail"]
    kepala(f"Detail tim: {escape(nama)}", ctx, tampil_tim=False,
           untuk="Team Principal · Commercial and Partnerships · Technical Director")
    kiri, _ = st.columns([1, 2])
    with kiri:
        st.selectbox("Pilih tim", st.session_state["opsi_tim"][1:], key="tim_widget_detail",
                     on_change=simpan_tim_detail, help="Bila belum memilih, ditampilkan tim dengan poin terbanyak.")
    tim = d["tim"][d["tim"]["NamaTim"] == nama]
    hasil = d["hasil"][d["hasil"]["NamaTim"] == nama]
    mobil = d["mobil"][d["mobil"]["NamaTim"] == nama]
    tidak_finis, teknis = kpi_keandalan(hasil)
    profil_tim(nama, tim)
    st.markdown('<div class="mp-sublabel" style="margin-top:12px">Profil tim (angka untuk tim ini saja)</div>',
                unsafe_allow_html=True)
    k = baris_kartu(5, lebar_min=140)
    kartu(k[0], "1.3", "Total poin", angka(tim["TotalPoin"].sum()), "balapan utama + sprint", "Total poin tim pada musim terpilih.")
    kartu(k[1], "1.4", "Kemenangan", angka(tim["Kemenangan"].sum(), 0), f'{angka(tim["Podium"].sum(), 0)} podium',
          "Jumlah kemenangan dan podium (finis 3 besar) di balapan utama.")
    kartu(k[2], "2.1", "Tidak finis", persen(tidak_finis), f"dari {angka(len(hasil), 0)} hasil balapan",
               "Persentase hasil balapan tim yang tidak diklasifikasikan.")
    kartu(k[3], "2.2", "Tidak finis karena mobil rusak", persen(teknis), "dari semua hasil balapan",
               "Persentase hasil balapan tim yang tidak finis karena masalah teknis.")
    kartu(k[4], "3.1", "Selisih ke waktu tercepat", persen(mobil["GapRataPersen"].mean() / 100, 2), "makin kecil, makin cepat",
          "Rata-rata selisih waktu kualifikasi terbaik mobil tim terhadap waktu tercepat (istilah F1: gap ke pole).")
    kotak_insight(ins.insight_tim(nama, d["tim"], d["hasil"], d["mobil"]))

    judul_grup("Pembalap tim ini", "Angka dari balapan utama (tanpa sprint) pada musim terpilih. "
               "Kartu berbingkai merah = pembalap dengan poin terbanyak di tim ini.")
    kartu_pembalap(hasil, d["pembalap"])
    sumber("mart.mart_hasil_balapan", "balapan utama")
    judul_grup("Poin per musim", "Merah = musim dengan poin terbanyak. Angka di atas batang = peringkat tim "
               "pada musim itu (1 = juara).")
    data = tim.copy()
    data["PoinTeks"] = data["TotalPoin"].map(angka)
    data["Label"] = data["PeringkatTim"].astype(int).astype(str)
    # perbaikan M05: batang dibedakan warnanya; merah = musim terbaik tim ini, hitam = musim lain
    data["Musim"] = data["TotalPoin"].eq(data["TotalPoin"].max()).map({True: "Musim terbaik", False: "Musim lain"})
    x = alt.X("Tahun:O", title=None, axis=alt.Axis(labelAngle=0))
    y = alt.Y("TotalPoin:Q", axis=sumbu("Total poin"), scale=alt.Scale(domain=[0, max(data["TotalPoin"].max() * 1.15, 1)]))
    batang = alt.Chart(data).mark_bar(size=36, cornerRadiusEnd=3).encode(
        x=x, y=y,
        color=alt.Color("Musim:N", scale=alt.Scale(domain=["Musim terbaik", "Musim lain"], range=[MERAH, HITAM]),
                        title=None),
        tooltip=[alt.Tooltip("Tahun:O", title="Musim"), alt.Tooltip("PoinTeks:N", title="Poin"),
                 alt.Tooltip("Label:N", title="Peringkat")])
    teks = alt.Chart(data).mark_text(dy=-9, color=ABU_TUA, fontWeight="bold").encode(x=x, y=y, text="Label:N")
    tampilkan(batang + teks, 300)
    sumber("mart.mart_poin_tim")
    judul_grup("Bandingkan dengan tim lain", "Pilih satu tim pembanding. Angka dihitung untuk musim yang dipilih di panel kiri.")
    lain = [n for n in sorted(d["tim"]["NamaTim"].unique()) if n != nama]
    if st.session_state.get("tim_banding") not in [TANPA] + lain:
        st.session_state["tim_banding"] = TANPA
    pembanding = st.selectbox("Tim pembanding", [TANPA] + lain, key="tim_banding", label_visibility="collapsed")
    if pembanding != TANPA:
        bandingkan(d, nama, pembanding)
    judul_grup("Hasil per balapan", "Arahkan kursor ke tabel lalu klik ikon kaca pembesar untuk mencari balapan atau pembalap.")
    rinci = hasil.sort_values(["Tanggal", "positionOrder"])[
        ["Tanggal", "NamaBalapan", "NamaPembalap", "positionText", "points", "Status"]].copy()
    st.dataframe(tabel_id(rinci, {"points": 1}, {"Tanggal": lambda t: t.strftime("%d-%m-%Y")}), hide_index=True,
                 width="stretch", height=tinggi_tabel(len(rinci), 360),
                 column_config={"Tanggal": st.column_config.Column("Tanggal", width="small"),
                                "NamaBalapan": "Balapan", "NamaPembalap": "Pembalap",
                                "positionText": st.column_config.TextColumn("Posisi", width="small",
                                                                            help="R = tidak finis, D = diskualifikasi"),
                                "points": st.column_config.Column("Poin", width="small"), "Status": "Status akhir"})
    sumber("mart.mart_hasil_balapan")
    unduh(rinci, f"mypit_hasil_{nama.lower().replace(' ', '_')}.csv", "unduh_detail")
    st.page_link(HALAMAN_RINGKASAN, label="Kembali ke Ringkasan", icon=":material/arrow_back:")


HALAMAN_RINGKASAN = st.Page(halaman_ringkasan, title="Ringkasan", icon=":material/dashboard:", default=True)
HALAMAN_TREN = st.Page(halaman_tren, title="Tren poin", icon=":material/show_chart:")
HALAMAN_KEANDALAN = st.Page(halaman_keandalan, title="Keandalan", icon=":material/build:")
HALAMAN_KECEPATAN = st.Page(halaman_kecepatan, title="Kecepatan vs hasil", icon=":material/speed:")
HALAMAN_DETAIL = st.Page(halaman_detail, title="Detail tim", icon=":material/groups:")

PANDUAN = """
**Cara memakai**
- **Halaman**: pilih di menu panel kiri. *Ringkasan* memuat semua jawaban singkat; halaman lain berisi rinciannya.
- **Musim**: klik satu tahun untuk melihat musim itu saja, atau *Semua* untuk 2021–2025. Pilihan berwarna merah = sedang dipilih.
- **Sorot tim**: pilih tim di daftar, atau **klik** garis/batang/titik tim pada grafik. **Klik dua kali** pada grafik untuk membatalkan.
- **Arahkan kursor** ke grafik untuk melihat angka, dan ke ikon ⓘ untuk definisi angka di kartu.
- **Kartu = KPI.** Kode *x.y*: *x* = nomor analisis (1 Tren poin, 2 Keandalan, 3 Kecepatan vs hasil), *y* = urutan. Halaman analisis memuat 4 KPI; *Ringkasan* memuat KPI x.1 dan x.2; *Detail tim* memuat KPI yang sama untuk satu tim.
- **Insight dan rekomendasi**: kalimat otomatis dari angka yang sedang tampil, berpola *apa yang terjadi → mengapa → dampak → rekomendasi*. Sisi depan kartu = insight; **arahkan kursor ke kartu** (atau sentuh di layar sentuh) agar kartu berbalik dan menampilkan rekomendasi. Kalimat ikut berubah bila filter diubah.
- **Sumber data** di bawah grafik = asal angka; arahkan kursor ke ikon ⓘ di sebelahnya untuk melihat nama tabel data mart. **Unduh data (CSV)** menyimpan data yang sedang tampil.
- **Tombol pilihan di atas grafik** (misalnya *Total poin / Peringkat tim*) mengganti tampilan grafik tanpa mengubah filter.
- **Juara tiap musim** (Ringkasan): bingkai merah menandai musim yang sedang ditampilkan; bila *Semua* dipilih, semua musim berbingkai merah.
- **Perebutan juara** (Tren poin, tab kedua): pilih musim dan jumlah pembalap; klik legenda untuk menonjolkan satu pembalap.
- **Bandingkan dengan tim lain** (Detail tim): pilih tim pembanding untuk melihat enam ukuran berdampingan.
- **Warna**: merah hanya untuk hal yang perlu diperhatikan (tim yang disorot, tim teratas, mobil rusak); hitam = data utama; abu-abu = data lain sebagai pembanding.

**Istilah**
- **Musim**: satu tahun kejuaraan F1 (22–24 balapan).
- **Poin**: nilai yang didapat dari posisi finis. Total poin menentukan juara.
- **Sprint**: balapan pendek di beberapa akhir pekan yang juga memberi poin.
- **Podium**: finis di posisi 1, 2, atau 3.
- **Peringkat**: posisi di klasemen; peringkat 1 = juara. Media F1 menulisnya P1, P2, dan seterusnya.
- **Tidak finis**: hasil yang **tidak diklasifikasikan** di hasil resmi, karena mobil berhenti sebelum menempuh jarak minimum.
- **Mobil rusak (teknis)**: tidak finis karena masalah mesin, girboks, rem, hidrolik, dan sejenisnya.
- **Insiden**: tidak finis karena tabrakan atau kecelakaan.
- **Lainnya**: penyebab selain mobil rusak dan insiden: mundur tanpa rincian, mengundurkan diri, didiskualifikasi, pembalap sakit, bobot mobil kurang, atau ban bocor.
- **Kualifikasi**: sesi menentukan urutan start berdasarkan waktu satu lap tercepat.
- **Pole**: waktu tercepat di kualifikasi.
- **Selisih ke waktu tercepat** (istilah F1: *gap ke pole*): selisih waktu kualifikasi terbaik sebuah mobil terhadap waktu tercepat, dalam persen. Makin kecil = makin cepat.
- **Kecepatan vs poin (korelasi)**: kekuatan hubungan antara kecepatan mobil dan poinnya, skala 0 sampai 1. Makin dekat ke 1, makin konsisten mobil yang lebih cepat juga meraih poin lebih banyak (nilai korelasi aslinya bertanda minus karena selisih waktu yang kecil berpasangan dengan poin yang besar; tanda itu **bukan** berarti buruk). Hubungan **bukan** berarti sebab-akibat.
- **Mobil**: satu tim pada satu musim (setiap musim tim memakai mobil baru).
- **Grup tim**: tim yang berganti nama digabung: Alfa Romeo → Sauber; AlphaTauri dan RB F1 Team → Racing Bulls.
- **Pembanding**: bila satu musim dipilih, kartu KPI menampilkan perbandingan dengan musim sebelumnya. "Membaik" berarti lebih baik bagi tim (misalnya tidak finis lebih jarang, mobil lebih cepat).
"""


def _md_ke_html(teks):
    """Ubah tebal/miring gaya markdown (**x**, *x*) menjadi HTML setelah teks di-escape."""
    teks = escape(teks)
    teks = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", teks)
    return re.sub(r"\*(.+?)\*", r"<i>\1</i>", teks)


def _bagian_panduan(judul):
    """Ambil butir '- **Judul**: isi' dari satu bagian PANDUAN (Cara memakai / Istilah)."""
    bagian = PANDUAN.split(f"**{judul}**", 1)[1].split("\n\n**", 1)[0]
    butir = []
    for baris in bagian.strip().splitlines():
        m = re.match(r"^- \*\*(.+?)\*\*[:.]?\s*(.*)$", baris.strip())
        if m:
            butir.append((m.group(1).rstrip(":."), m.group(2)))
    return butir


WARNA_ISTILAH = {"Mobil rusak (teknis)": MERAH, "Insiden": HITAM, "Lainnya": KONTEKS}


@st.dialog("Panduan dan istilah", width="medium")
def dialog_panduan():
    """Panduan sebagai jendela popup (komentar SUS R05, R19): dua tab, butir berupa kartu kecil agar mudah dipindai."""
    st.markdown(f'<div class="mp-pd-head">{ikon_svg("lampu", 26)}<div><div class="t">Panduan MyPit</div>'
                '<div class="s">Cara memakai dashboard dan arti istilah Formula 1</div></div></div>',
                unsafe_allow_html=True)
    tab_cara, tab_istilah = st.tabs(["Cara memakai", "Istilah F1"])
    with tab_cara:
        kartu_ = "".join(f'<div class="mp-pd-it"><span class="no">{i}</span><div><span class="j">{escape(j)}</span>'
                         f'<span class="tx">{_md_ke_html(t[:1].upper() + t[1:])}</span></div></div>'
                         for i, (j, t) in enumerate(_bagian_panduan("Cara memakai"), 1))
        st.markdown(f'<div class="mp-pd-grid">{kartu_}</div>', unsafe_allow_html=True)
    with tab_istilah:
        kartu_ = "".join(
            f'<div class="mp-pd-it istilah"><div><span class="j">'
            + (f'<i class="dot" style="background:{WARNA_ISTILAH[j]}"></i>' if j in WARNA_ISTILAH else "")
            + f'{escape(j)}</span><span class="tx">{_md_ke_html(t[:1].upper() + t[1:])}</span></div></div>'
            for j, t in _bagian_panduan("Istilah"))
        st.markdown(f'<div class="mp-pd-grid">{kartu_}</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------- utama
def cegah_terjemahan():
    """Streamlit menandai halaman berbahasa Inggris, sehingga Chrome menawarkan terjemahan otomatis yang merusak istilah
    (mis. 'Red Bull' menjadi 'Banteng Merah') dan dapat menampilkan angka lama. Skrip ini menandai halaman sebagai
    bahasa Indonesia dan 'jangan diterjemahkan'. Bila gagal, dashboard tetap berjalan."""
    try:
        import streamlit.components.v1 as components
        components.html("""<script>
        try {
          const d = window.parent.document;
          d.documentElement.lang = "id";
          d.documentElement.setAttribute("translate", "no");
          if (!d.querySelector('meta[name="google"]')) {
            const m = d.createElement("meta"); m.name = "google"; m.content = "notranslate"; d.head.appendChild(m);
          }
        } catch (e) {}
        </script>""", height=0)
    except Exception:
        pass


def saring(data, tahun):
    return {k: (v[v["Tahun"].isin(tahun)] if "Tahun" in v.columns else v) for k, v in data.items()}


SEMUA_MUSIM = "Semua"


def atur_ulang(semua_tahun):
    st.session_state["musim_pilih"] = SEMUA_MUSIM
    st.session_state["tim_aktif"] = SEMUA


def jaga_musim():
    """Klik ulang tahun yang sedang dipilih akan mengosongkan pilihan; kembalikan ke Semua."""
    if st.session_state.get("musim_pilih") is None:
        st.session_state["musim_pilih"] = SEMUA_MUSIM


def simpan_tim():
    st.session_state["tim_aktif"] = st.session_state["tim_widget"]


def simpan_tim_detail():
    st.session_state["tim_aktif"] = st.session_state["tim_widget_detail"]


def main():
    cegah_terjemahan()
    try:
        atur_koneksi()
        data = muat_data(ambil_password(), pg.KONFIG["host"])
    except pg.AutentikasiGagal:
        st.error("Login ke database ditolak. Periksa password dashboard_reader di .streamlit/secrets.toml.")
        st.stop()
    except (pg.KoneksiGagal, pg.ProgramTidakAda) as e:
        st.error(f"Database tidak dapat dihubungi: {e}")
        st.stop()

    # Ikon terpisah dipakai saat panel kiri ditutup: logo utama berhuruf putih sehingga tidak terbaca di latar terang.
    st.logo(str(FOLDER / "assets" / "logo_mypit.svg"), size="large",
            icon_image=str(FOLDER / "assets" / "logo_mypit_terang.svg"))   # panel kiri ditutup: tulisan MyPit utuh
    nav = st.navigation({"Halaman": [HALAMAN_RINGKASAN, HALAMAN_TREN, HALAMAN_KEANDALAN, HALAMAN_KECEPATAN,
                                     HALAMAN_DETAIL]})

    semua_tahun = sorted(data["tim"]["Tahun"].unique().tolist())
    st.session_state.setdefault("musim_pilih", SEMUA_MUSIM)
    st.session_state.setdefault("tim_aktif", SEMUA)

    with st.sidebar:
        st.markdown('<div class="mp-label">Filter</div>', unsafe_allow_html=True)
        musim = st.pills("Musim", [SEMUA_MUSIM] + semua_tahun, selection_mode="single", key="musim_pilih",
                         on_change=jaga_musim,
                         help="Klik satu tahun untuk melihat musim itu saja. Klik Semua untuk 2021–2025. Merah = sedang dipilih.")
        tahun = list(semua_tahun) if musim in (None, SEMUA_MUSIM) else [musim]
        st.caption("Klik satu tahun untuk melihat musim itu saja; kartu KPI lalu membandingkannya dengan musim sebelumnya.")
        opsi = [SEMUA] + sorted(data["tim"].loc[data["tim"]["Tahun"].isin(tahun), "NamaTim"].unique().tolist())
        st.session_state["opsi_tim"] = opsi
        if st.session_state.get("tim_aktif") not in opsi:
            st.session_state["tim_aktif"] = SEMUA
        tim_detail = None
        if nav.title == "Detail tim" and len(opsi) > 1:
            urutan = peringkat(data["tim"][data["tim"]["Tahun"].isin(tahun)], "NamaTim")["NamaTim"].tolist()
            tim_detail = st.session_state["tim_aktif"] if st.session_state["tim_aktif"] != SEMUA else urutan[0]
            st.session_state["tim_widget_detail"] = tim_detail   # kotak "Pilih tim" ada di halaman Detail tim
        elif nav.title != "Ringkasan":
            st.session_state["tim_widget"] = st.session_state["tim_aktif"]
            st.selectbox("Sorot tim", opsi, key="tim_widget", on_change=simpan_tim,
                         help="Tim yang dipilih ditandai merah. Bisa juga dengan mengklik tim pada grafik.")
        st.button("Tampilkan semua musim dan tim", icon=":material/restart_alt:", on_click=atur_ulang,
                  args=(semua_tahun,), help="Kembalikan semua pilihan ke awal: semua musim, tanpa tim yang disorot.")
        st.markdown('<div class="mp-label">Bantuan</div>', unsafe_allow_html=True)
        # komentar SUS R05, R19: panduan terlalu sempit di panel kiri -> dibuka sebagai jendela popup
        if st.button("Panduan dan istilah", icon=":material/help:", key="buka_panduan"):
            dialog_panduan()
        # waktu pembaruan data dipindah dari kepala halaman ke panel kiri (permintaan peneliti)
        sukses = data["riwayat"].loc[data["riwayat"]["status"] == "SUKSES", "selesai"]
        diperbarui = sukses.max().strftime("%d-%m-%Y %H:%M") if len(sukses) else "-"
        st.markdown(f'<div class="mp-diperbarui">Data diperbarui<br><b>{diperbarui}</b><br>'
                    'Sumber: data mart MyPit (PostgreSQL)</div>', unsafe_allow_html=True)

    if st.session_state.pop("buka_detail", False):
        st.switch_page(HALAMAN_DETAIL)
    if not tahun:
        st.warning("Pilih minimal satu musim di panel kiri.", icon=":material/warning:")
        st.stop()

    d = saring(data, tahun)
    tim_pilih = None if st.session_state["tim_aktif"] == SEMUA else st.session_state["tim_aktif"]
    grup_ke_tim = d["tim"].sort_values("Tahun").groupby("GrupTim")["NamaTim"].last().to_dict()
    CTX.update(data=data, d=d, tahun=tahun, tim=tim_pilih, tim_detail=tim_detail, grup_ke_tim=grup_ke_tim,
               grup_tim=(d["tim"].loc[d["tim"]["NamaTim"] == tim_pilih, "GrupTim"].iloc[0]
                         if tim_pilih and (d["tim"]["NamaTim"] == tim_pilih).any() else None))
    nav.run()


main()
