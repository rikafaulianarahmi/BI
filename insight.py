"""Insight otomatis dashboard MyPit: apa yang terjadi, mengapa, dampak, dan rekomendasi dari data mart.

Tidak bergantung pada Streamlit, sehingga dapat diuji terpisah.
"""
import pandas as pd


# ---------------------------------------------------------------- format angka gaya Indonesia
def angka(x, des=1):
    """3244.5 -> '3.244,5' ; bila des=1, ',0' di belakang dihilangkan (833.0 -> '833')."""
    if x is None or pd.isna(x):
        return "-"
    teks = f"{x:,.{des}f}".replace(",", "#").replace(".", ",").replace("#", ".")
    return teks[:-2] if des == 1 and teks.endswith(",0") else teks


def persen(x, des=1):
    """0.1198 -> '12,0%'"""
    return "-" if x is None or pd.isna(x) else f"{x * 100:.{des}f}".replace(".", ",") + "%"


def minus(teks):
    """Tanda minus tipografis agar terbaca jelas: '-0,93' -> '−0,93'."""
    return str(teks).replace("-", "−")


def rentang_musim(tahun):
    t = sorted(int(x) for x in tahun)
    if not t:
        return "-"
    return str(t[0]) if len(t) == 1 else f"{t[0]}–{t[-1]}"


STATUS_ID = {
    "Accident": "Kecelakaan", "Collision": "Tabrakan", "Collision damage": "Rusak akibat tabrakan", "Damage": "Kerusakan",
    "Spun off": "Tergelincir keluar lintasan", "Disqualified": "Didiskualifikasi", "Underweight": "Bobot mobil kurang",
    "Illness": "Pembalap sakit", "Puncture": "Ban bocor", "Retired": "Mundur (tanpa rincian)", "Withdrew": "Mengundurkan diri",
    "Brakes": "Rem", "Cooling system": "Sistem pendingin", "Differential": "Diferensial", "Driveshaft": "Poros penggerak",
    "Electrical": "Kelistrikan", "Engine": "Mesin", "Fuel leak": "Bahan bakar bocor", "Fuel pump": "Pompa bahan bakar",
    "Fuel system": "Sistem bahan bakar", "Gearbox": "Girboks", "Handling": "Pengendalian mobil", "Hydraulics": "Hidrolik",
    "Mechanical": "Mekanis", "Oil leak": "Oli bocor", "Overheating": "Kepanasan", "Power Unit": "Unit tenaga (mesin hibrida)",
    "Power loss": "Kehilangan tenaga", "Radiator": "Radiator", "Rear wing": "Sayap belakang", "Steering": "Kemudi",
    "Suspension": "Suspensi", "Technical": "Masalah teknis", "Throttle": "Pedal gas", "Turbo": "Turbo",
    "Undertray": "Lantai mobil", "Water leak": "Air pendingin bocor", "Water pressure": "Tekanan air pendingin",
    "Water pump": "Pompa air", "Wheel nut": "Mur roda",
}


def status_id(status):
    """'Collision' -> 'Tabrakan (Collision)'. Istilah resmi tetap ditampilkan dalam kurung."""
    arti = STATUS_ID.get(status)
    return f"{arti} ({status})" if arti and arti != status else status


KATA_KORELASI = {"hubungan kuat": "kuat", "hubungan sedang": "sedang", "hubungan lemah": "lemah"}


# ---------------------------------------------------------------- perhitungan dasar KPI
def peringkat(df, kolom_nama, kolom_poin="TotalPoin"):
    return (df.groupby(kolom_nama, as_index=False)[kolom_poin].sum()
              .sort_values(kolom_poin, ascending=False, ignore_index=True))


def korelasi_peringkat(mobil):
    """Korelasi Spearman (peringkat 'min') antara gap ke pole dan total poin per mobil."""
    if len(mobil) < 3:
        return None
    return mobil["GapRataPersen"].rank(method="min").corr(mobil["TotalPoin"].rank(method="min"))


def kekuatan_korelasi(k):
    """Kekuatan hubungan (0-1, tanpa tanda); arahnya dijelaskan dengan kalimat (perbaikan M06)."""
    return "-" if k is None or pd.isna(k) else angka(abs(k), 2)


def ket_korelasi(k):
    if k is None or pd.isna(k):
        return "data belum cukup"
    if k <= -0.7:
        return "hubungan kuat"
    if k <= -0.4:
        return "hubungan sedang"
    return "hubungan lemah" if k < 0 else "tidak searah"


def kpi_keandalan(hasil):
    """(tidak finis, tidak finis karena mobil rusak) sebagai proporsi dari seluruh hasil balapan utama."""
    n = len(hasil)
    if n == 0:
        return None, None
    return (hasil["TidakDiklasifikasikan"].sum() / n,
            ((hasil["TidakDiklasifikasikan"] == 1) & (hasil["GagalTeknis"] == 1)).sum() / n)


def kpi_insiden(hasil):
    n = len(hasil)
    if n == 0:
        return None
    return ((hasil["TidakDiklasifikasikan"] == 1) & (hasil["Insiden"] == 1)).sum() / n


def _juara_per_musim(tim):
    j = tim[tim["PeringkatTim"] == 1].sort_values("Tahun")
    return list(zip(j["Tahun"].astype(int), j["NamaTim"]))


def _ringkas_juara(pasangan):
    """[(2021,'Mercedes'),(2022,'Red Bull'),(2023,'Red Bull')] -> 'Mercedes (2021), Red Bull (2022–2023)'."""
    kelompok = []
    for th, nama in pasangan:
        if kelompok and kelompok[-1][0] == nama and kelompok[-1][2] == th - 1:
            kelompok[-1][2] = th
        else:
            kelompok.append([nama, th, th])
    return ", ".join(f"{n} ({a})" if a == b else f"{n} ({a}–{b})" for n, a, b in kelompok)


# ---------------------------------------------------------------- insight per analisis
def insight_tren(tim, pembalap):
    """Analisis 1 - siapa paling unggul dan bagaimana perubahannya."""
    if tim.empty:
        return None
    pt = peringkat(tim, "NamaTim")
    pemimpin, poin = pt["NamaTim"].iloc[0], pt["TotalPoin"].iloc[0]
    terjadi = f"{pemimpin} mengumpulkan poin terbanyak ({angka(poin)} poin)"
    if len(pt) > 1:
        terjadi += f", unggul {angka(poin - pt['TotalPoin'].iloc[1])} dari {pt['NamaTim'].iloc[1]}"
    tahun = sorted(tim["Tahun"].unique())
    if len(tahun) > 1:
        juara = _juara_per_musim(tim)
        n_ganti = sum(1 for i in range(1, len(juara)) if juara[i][1] != juara[i - 1][1])
        terjadi += f". Juara tim {'berganti ' + str(n_ganti) + ' kali' if n_ganti else 'tidak berganti'}: {_ringkas_juara(juara)}."
    else:
        terjadi += "."

    # mengapa: seberapa besar poin tim pemimpin bergantung pada satu pembalap
    p_tim = pembalap[pembalap["Tim"] == pemimpin]
    if not p_tim.empty and poin:
        top = peringkat(p_tim, "NamaPembalap")
        andil = top["TotalPoin"].iloc[0] / poin
        mengapa = (f"{top['NamaPembalap'].iloc[0]} menyumbang {persen(andil, 0)} poin {pemimpin}; "
                   f"keunggulan tim sangat ditentukan oleh satu pembalap." if andil >= 0.65 else
                   f"{top['NamaPembalap'].iloc[0]} menyumbang {persen(andil, 0)} poin {pemimpin}; "
                   f"poin tim terbagi cukup merata di antara pembalapnya.")
    else:
        mengapa = "Rincian poin per pembalap tidak tersedia untuk tim ini."

    # dampak: tim yang paling naik dan paling turun peringkatnya antara musim pertama dan terakhir yang dipilih
    if len(tahun) > 1:
        awal = tim[tim["Tahun"] == tahun[0]].groupby("GrupTim")["PeringkatTim"].min()
        akhir = tim[tim["Tahun"] == tahun[-1]].groupby("GrupTim")["PeringkatTim"].min()
        ubah = (awal - akhir).dropna()           # positif = naik peringkat
        if len(ubah):
            naik, turun = ubah.idxmax(), ubah.idxmin()
            dampak = (f"Dari {tahun[0]} ke {tahun[-1]}, {naik} naik {int(ubah.max())} peringkat "
                      f"(peringkat {int(awal[naik])} → {int(akhir[naik])}), sedangkan {turun} turun {int(-ubah.min())} peringkat "
                      f"(peringkat {int(awal[turun])} → {int(akhir[turun])}). Total poin beberapa musim menutupi tren terbaru, "
                      f"sehingga tidak cukup sebagai dasar keputusan musim berikutnya.") if ubah.max() > 0 and ubah.min() < 0 else \
                     "Urutan tim relatif stabil antara musim pertama dan terakhir yang dipilih."
            juara_akhir = juara[-1][1] if juara else pemimpin
            rekomendasi = (f"Team Principal menilai pesaing dari tren musim terakhir dan menjadikan {juara_akhir} acuan benchmark; "
                           f"Commercial and Partnerships memakai tren ini dalam pembahasan kerja sama"
                           + (f", termasuk memantau {naik} yang sedang naik." if naik != juara_akhir else "."))
        else:
            dampak, rekomendasi = "Data peringkat tidak lengkap.", "Lengkapi data peringkat tim."
    else:
        dampak = "Hanya satu musim dipilih, sehingga perubahan antarmusim belum terlihat."
        rekomendasi = "Pilih Semua di panel kiri untuk melihat tim yang sedang naik atau turun."
    return {"terjadi": terjadi, "mengapa": mengapa, "dampak": dampak, "rekomendasi": rekomendasi,
            "untuk": "Team Principal · Commercial and Partnerships"}


def insight_keandalan(hasil, tim_sorot=None):
    """Analisis 2 - seberapa sering tidak finis dan karena apa."""
    if hasil.empty:
        return None
    h = hasil[hasil["NamaTim"] == tim_sorot] if tim_sorot else hasil
    siapa = tim_sorot or "semua tim"
    if h.empty:
        return None
    tf, tk = kpi_keandalan(h)
    ins = kpi_insiden(h)
    n_tf = int(h["TidakDiklasifikasikan"].sum())
    terjadi = (f"{persen(tf)} hasil balapan {siapa} berakhir tidak finis ({angka(n_tf, 0)} dari {angka(len(h), 0)} hasil): "
               f"{persen(tk)} karena mobil rusak dan {persen(ins)} karena insiden.")
    teknis = h[(h["TidakDiklasifikasikan"] == 1) & (h["GagalTeknis"] == 1)]
    if len(teknis):
        hitung = teknis["Status"].value_counts()
        mengapa = (f"Penyebab teknis terbanyak adalah {status_id(hitung.index[0])}: {int(hitung.iloc[0])} kali dari "
                   f"{len(teknis)} kerusakan mobil.")
    else:
        mengapa = "Tidak ada hasil tidak finis karena kerusakan mobil pada pilihan ini."
    rata = ((hasil["TidakDiklasifikasikan"] == 1) & (hasil["GagalTeknis"] == 1)).mean()
    if tim_sorot:
        posisi = "di atas" if tk > rata else ("di bawah" if tk < rata else "sama dengan")
        mengapa += f" Proporsi mobil rusak {tim_sorot} ({persen(tk)}) {posisi} rata-rata semua tim ({persen(rata)})."
    elif h["Tahun"].nunique() > 1:
        # musim dengan proporsi mobil rusak tertinggi (laporan subbab 4.4)
        rusak = (h["TidakDiklasifikasikan"] == 1) & (h["GagalTeknis"] == 1)
        per_musim = pd.DataFrame({"tf": h.groupby("Tahun")["TidakDiklasifikasikan"].mean(),
                                  "tk": rusak.groupby(h["Tahun"]).mean()})
        th = int(per_musim["tk"].idxmax())
        mengapa += (f" Musim terburuk adalah {th} ({persen(per_musim.loc[th, 'tf'])} tidak finis dan "
                    f"{persen(per_musim.loc[th, 'tk'])} karena mobil rusak)"
                    + (", kemungkinan karena tim masih beradaptasi dengan regulasi teknis baru yang berlaku pada musim itu."
                       if th == 2022 else "."))
    if ins is not None and tk is not None and ins > tk:
        mengapa += f" Insiden ({persen(ins)}) justru lebih sering daripada kerusakan mobil ({persen(tk)})."
    if len(teknis):
        dampak = (f"Setiap hasil tidak finis bernilai 0 poin pada balapan itu. {len(teknis)} kerusakan mobil adalah "
                  f"peluang poin yang hilang dan paling mungkin dicegah oleh tim sendiri, berbeda dengan insiden.")
    else:
        dampak = (f"Semua hasil tidak finis {siapa} pada pilihan ini berasal dari insiden atau penyebab lain, "
                  f"bukan dari kerusakan mobil.")
    if tim_sorot and tk <= rata:
        rekomendasi = (f"Keandalan mobil {tim_sorot} sudah tidak di atas rata-rata; Race Operations memfokuskan perbaikan "
                       f"pada pengurangan insiden ({persen(ins)} hasil), misalnya lewat evaluasi kontak di lap awal.")
    else:
        komponen = STATUS_ID.get(hitung.index[0], hitung.index[0]).lower() if len(teknis) else "mobil"
        rekomendasi = (f"Technical Director memprioritaskan uji ketahanan {komponen}, terutama menjelang perubahan regulasi; "
                       f"Race Operations meninjau insiden yang berulang melalui halaman Detail tim.")
    return {"terjadi": terjadi, "mengapa": mengapa, "dampak": dampak, "rekomendasi": rekomendasi,
            "untuk": "Technical Director · Race Operations"}


def insight_kecepatan(mobil):
    """Analisis 3 - apakah mobil cepat selalu meraih poin banyak."""
    if len(mobil) < 3:
        return None
    k = korelasi_peringkat(mobil)
    n = len(mobil)
    dekat = int((mobil["SelisihPeringkat"].abs() <= 1).sum())
    arah = ("makin cepat mobilnya, makin banyak poinnya" if k <= -0.4 else
            "kecepatan kurang menentukan poin" if k < 0 else "mobil cepat belum tentu meraih poin lebih banyak")
    terjadi = (f"Hubungan kecepatan dan poin: {ket_korelasi(k).replace('hubungan ', '')} ({kekuatan_korelasi(k)} dari 1); "
               f"{arah}. "
               f"{dekat} dari {n} mobil ({persen(dekat / n, 0)}) memiliki peringkat poin yang sama atau hanya "
               f"berbeda satu posisi dari peringkat kecepatannya.")
    mengapa = ("Penjelasan yang paling mungkin: mobil yang cepat di kualifikasi mendapat posisi start lebih depan sehingga "
               "lebih mudah meraih poin. Angka ini menunjukkan hubungan, bukan bukti sebab-akibat.")
    buruk = mobil.sort_values(["SelisihPeringkat", "TotalPoin"]).iloc[0]
    baik = mobil.sort_values(["SelisihPeringkat", "TotalPoin"], ascending=[False, False]).iloc[0]
    if buruk["SelisihPeringkat"] < 0:
        dampak = (f"Kecepatan yang tidak menjadi poin paling besar terjadi pada {buruk['NamaTim']} {int(buruk['Tahun'])}: "
                  f"tercepat ke-{int(buruk['PeringkatKecepatan'])} tetapi peringkat poin ke-{int(buruk['PeringkatPoin'])}.")
    else:
        dampak = "Tidak ada mobil yang hasilnya lebih buruk dari kecepatannya."
    if baik["SelisihPeringkat"] > 0:
        dampak += (f" Sebaliknya, {baik['NamaTim']} {int(baik['Tahun'])} meraih peringkat poin ke-{int(baik['PeringkatPoin'])} "
                   f"walau hanya tercepat ke-{int(baik['PeringkatKecepatan'])}.")
    rekomendasi = (f"Race Operations mengkaji strategi balapan dan keandalan {buruk['NamaTim']} {int(buruk['Tahun'])} "
                   f"sebagai contoh kecepatan yang tidak terkonversi; Technical Director tetap menjadikan kecepatan "
                   f"kualifikasi sebagai prioritas pengembangan karena hubungannya dengan poin "
                   f"{KATA_KORELASI.get(ket_korelasi(k), 'belum jelas')}.")
    return {"terjadi": terjadi, "mengapa": mengapa, "dampak": dampak, "rekomendasi": rekomendasi,
            "untuk": "Technical Director · Race Operations"}


def insight_tim(nama, tim_semua, hasil_semua, mobil_semua):
    """Detail satu tim dibandingkan rata-rata semua tim pada musim terpilih."""
    tim = tim_semua[tim_semua["NamaTim"] == nama].sort_values("Tahun")
    if tim.empty:
        return None
    terbaik = tim.sort_values(["PeringkatTim", "TotalPoin"], ascending=[True, False]).iloc[0]
    if len(tim) == 1:
        terjadi = (f"Pada musim {int(terbaik['Tahun'])}, {nama} berada di peringkat {int(terbaik['PeringkatTim'])} dengan "
                   f"{angka(terbaik['TotalPoin'])} poin dan {angka(terbaik['Kemenangan'], 0)} kemenangan.")
    else:
        terjadi = (f"Musim terbaik {nama} adalah {int(terbaik['Tahun'])} (peringkat {int(terbaik['PeringkatTim'])}, "
                   f"{angka(terbaik['TotalPoin'])} poin).")
    if len(tim) > 1:
        a, b = tim.iloc[0], tim.iloc[-1]
        arah = "naik" if b["PeringkatTim"] < a["PeringkatTim"] else ("turun" if b["PeringkatTim"] > a["PeringkatTim"] else "tetap")
        terjadi += f" Peringkat {arah} dari peringkat {int(a['PeringkatTim'])} ({int(a['Tahun'])}) ke peringkat {int(b['PeringkatTim'])} ({int(b['Tahun'])})."
    h = hasil_semua[hasil_semua["NamaTim"] == nama]
    _, tk = kpi_keandalan(h)
    _, tk_rata = kpi_keandalan(hasil_semua)
    m = mobil_semua[mobil_semua["NamaTim"] == nama]
    gap, gap_rata = (m["GapRataPersen"].mean() / 100 if len(m) else None), mobil_semua["GapRataPersen"].mean() / 100
    lemah = []
    if tk is not None and tk_rata is not None and tk > tk_rata * 1.05:
        lemah.append(f"mobil rusak {persen(tk)} (rata-rata {persen(tk_rata)})")
    if gap is not None and gap > gap_rata * 1.05:
        lemah.append(f"selisih ke waktu tercepat {persen(gap, 2)} (rata-rata {persen(gap_rata, 2)})")
    if lemah:
        mengapa = f"Dibanding rata-rata semua tim, {nama} tertinggal pada " + " dan ".join(lemah) + "."
        rekomendasi = (f"Technical Director {nama} memprioritaskan "
                       + ("keandalan mobil" if any(x.startswith("mobil") for x in lemah) else "")
                       + (" dan " if len(lemah) == 2 else "")
                       + ("kecepatan kualifikasi" if any(x.startswith("selisih") for x in lemah) else "") + ".")
    else:
        mengapa = (f"{nama} tidak lebih buruk dari rata-rata semua tim pada keandalan (mobil rusak {persen(tk)}) "
                   f"dan kecepatan (selisih ke waktu tercepat {persen(gap, 2)}).")
        pemimpin = peringkat(tim_semua, "NamaTim")["NamaTim"].iloc[0]
        if pemimpin == nama:
            rekomendasi = f"Team Principal {nama} mempertahankan keunggulan ini dan memantau tim yang mendekat."
        else:
            mp = mobil_semua[mobil_semua["NamaTim"] == pemimpin]
            gap_p = mp["GapRataPersen"].mean() / 100 if len(mp) else None
            selisih = (tim_semua[tim_semua["NamaTim"] == pemimpin]["TotalPoin"].sum() - tim["TotalPoin"].sum())
            rekomendasi = (f"Untuk menutup selisih {angka(selisih)} poin dengan {pemimpin}, Technical Director {nama} "
                           f"menargetkan kecepatan kualifikasi setara tim teratas (selisih ke waktu tercepat {persen(gap, 2)} berbanding "
                           f"{persen(gap_p, 2)} milik {pemimpin}).")
    pt = peringkat(tim_semua, "NamaTim")
    posisi = pt.index[pt["NamaTim"] == nama]
    andil = tim["TotalPoin"].sum() / pt["TotalPoin"].sum() if pt["TotalPoin"].sum() else None
    dampak = (f"{nama} meraih {persen(andil)} dari seluruh poin pada periode terpilih dan berada di urutan "
              f"ke-{posisi[0] + 1} dari {len(pt)} tim.") if len(posisi) else "Posisi tim pada periode ini tidak tersedia."
    return {"terjadi": terjadi, "mengapa": mengapa, "dampak": dampak, "rekomendasi": rekomendasi,
            "untuk": "Team Principal · Commercial and Partnerships · Technical Director"}
