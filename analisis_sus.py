"""Analisis SUS dashboard MyPit: skor per responden, statistik deskriptif, uji-t berpasangan, Wilcoxon, dan grafik.

Pemakaian: python analisis_sus.py [--sesi1 FILE --sesi2 FILE]  (bawaan: ekspor Google Form di folder evaluasi)
Hasil: evaluasi/skor_sus.csv dan evaluasi/gambar_sus_per_responden.png
"""
import argparse
import glob
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

KOLOM_KODE = "Kode Responden (contoh: R01, R02, dst.)"


def cari(folder, sesi):
    pola = [f"*Sesi_{sesi}*.xlsx", f"*Sesi {sesi}*.xlsx", f"*sesi{sesi}*.xlsx"]
    hasil = sorted({f for p in pola for f in glob.glob(str(Path(folder) / p))})
    if len(hasil) != 1:
        raise SystemExit(f"File sesi {sesi} tidak ditemukan atau lebih dari satu di folder {folder}: {hasil}")
    return hasil[0]


def skor_sus(path):
    """Rumus Brooke: ganjil = jawaban - 1, genap = 5 - jawaban, jumlah x 2,5."""
    d = pd.read_excel(path)
    butir = {}
    for c in d.columns:
        m = re.match(r"^(\d+)\.\s", str(c))
        if m and 1 <= int(m.group(1)) <= 10:
            butir[int(m.group(1))] = c
    assert sorted(butir) == list(range(1, 11)), f"10 pernyataan SUS tidak lengkap di {path}"
    jawab = d[[butir[i] for i in range(1, 11)]].astype(int)
    assert jawab.isin([1, 2, 3, 4, 5]).all().all(), "Ada jawaban di luar 1-5"
    kontribusi = [(jawab.iloc[:, i] - 1) if i % 2 == 0 else (5 - jawab.iloc[:, i]) for i in range(10)]
    skor = sum(kontribusi) * 2.5
    kode = d[KOLOM_KODE].astype(str).str.strip().str.upper()
    assert kode.is_unique, "Ada kode responden ganda"
    rata_butir = jawab.mean().round(2).values
    return pd.Series(skor.values, index=kode, name=Path(path).name).sort_index(), rata_butir


def ringkas(s):
    n = len(s)
    t = stats.t.ppf(0.975, n - 1)
    se = s.std(ddof=1) / np.sqrt(n)
    return {"Rata-rata": s.mean(), "Simpangan baku": s.std(ddof=1), "Median": s.median(),
            "Minimum": s.min(), "Maksimum": s.max(),
            "IK95% bawah": s.mean() - t * se, "IK95% atas": s.mean() + t * se,
            "Dapat diterima (> 70)": int((s > 70).sum()),
            "Marginal (50-70)": int(((s >= 50) & (s <= 70)).sum()),
            "Tidak dapat diterima (< 50)": int((s < 50).sum())}


def gambar(v1, v2, keluar):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    plt.rcParams.update({"font.family": "Times New Roman", "font.size": 10})
    abu, merah, teks, sekunder = "#8C8C96", "#E10600", "#15151E", "#6B6B76"   # warna dashboard MyPit
    urut = sorted(v1.index, key=lambda k: (v1[k], k))
    fig, ax = plt.subplots(figsize=(6.3, 4.9), dpi=300)
    ax.axvspan(0, 50, color="#F1F1F4", zorder=0)
    ax.axvline(70, color=sekunder, lw=1, ls=(0, (4, 3)), zorder=1)
    ax.axvline(v1.mean(), color=abu, lw=1.4, zorder=1)
    ax.axvline(v2.mean(), color=merah, lw=1.4, zorder=1)
    for i, k in enumerate(urut):
        ax.plot([v1[k], v2[k]], [i, i], color="#C9C9CF", lw=2, zorder=2, solid_capstyle="round")
        ax.scatter(v1[k], i, s=34, facecolor="white", edgecolor=abu, lw=1.6, zorder=3)
        ax.scatter(v2[k], i, s=34, color=merah, edgecolor="white", lw=1, zorder=4)
    ax.set_yticks(range(len(urut)))
    ax.set_yticklabels(urut, color=teks, fontsize=8.5)
    ax.set_xlim(40, 102)
    ax.set_ylim(-0.7, len(urut) - 0.3)
    ax.set_xlabel("Skor SUS (0–100)", color=teks)
    for sisi in ["top", "right", "left"]:
        ax.spines[sisi].set_visible(False)
    ax.spines["bottom"].set_color("#C9C9CF")
    ax.tick_params(axis="y", length=0)
    ax.tick_params(axis="x", colors=teks)
    ax.grid(axis="x", color="#ECECEF", lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    koma = lambda x: f"{x:.1f}".replace(".", ",")
    legenda = [
        Line2D([], [], marker="o", ls="", markerfacecolor="white", markeredgecolor=abu, markeredgewidth=1.6,
               markersize=6, label="Skor versi 1"),
        Line2D([], [], marker="o", ls="", color=merah, markersize=6, label="Skor versi 2"),
        Patch(facecolor="#F1F1F4", label="Tidak dapat diterima (< 50)"),
        Line2D([], [], color=abu, lw=1.4, label=f"Rata-rata versi 1 ({koma(v1.mean())})"),
        Line2D([], [], color=merah, lw=1.4, label=f"Rata-rata versi 2 ({koma(v2.mean())})"),
        Line2D([], [], color=sekunder, lw=1, ls=(0, (4, 3)), label="Batas dapat diterima (70)"),
    ]
    ax.legend(handles=legenda, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3, frameon=False,
              fontsize=8.5, columnspacing=1.2, handlelength=1.8)
    fig.tight_layout()
    fig.savefig(keluar, dpi=300, facecolor="white")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--folder", default="evaluasi")
    p.add_argument("--sesi1")
    p.add_argument("--sesi2")
    a = p.parse_args()
    f1 = a.sesi1 or cari(a.folder, 1)
    f2 = a.sesi2 or cari(a.folder, 2)
    v1, butir1 = skor_sus(f1)
    v2, butir2 = skor_sus(f2)
    assert list(v1.index) == list(v2.index), "Kode responden sesi 1 dan sesi 2 tidak sama"

    print(f"Sesi 1: {f1}\nSesi 2: {f2}\nResponden berpasangan: {len(v1)}\n")
    tabel = pd.DataFrame({"Versi 1": ringkas(v1), "Versi 2": ringkas(v2)})
    print("Ringkasan skor SUS (Tabel 37):")
    print(tabel.round(1).to_string(), "\n")

    selisih = v2 - v1
    n = len(selisih)
    se = selisih.std(ddof=1) / np.sqrt(n)
    tkrit = stats.t.ppf(0.975, n - 1)
    uji_t = stats.ttest_rel(v2, v1)
    wil = stats.wilcoxon(v2, v1)
    sha = stats.shapiro(selisih)
    print(f"Selisih rata-rata v2 - v1 : {selisih.mean():.2f} (IK95% {selisih.mean() - tkrit * se:.2f} s.d. "
          f"{selisih.mean() + tkrit * se:.2f})")
    print(f"Naik / turun / tetap      : {(selisih > 0).sum()} / {(selisih < 0).sum()} / {(selisih == 0).sum()}")
    print(f"Shapiro-Wilk selisih      : W = {sha.statistic:.3f}, p = {sha.pvalue:.3f}")
    print(f"Uji-t berpasangan         : t({n - 1}) = {uji_t.statistic:.2f}, p = {uji_t.pvalue:.3f}")
    print(f"Ukuran efek dz            : {selisih.mean() / selisih.std(ddof=1):.2f}")
    print(f"Wilcoxon bertanda         : W = {wil.statistic:.0f}, p = {wil.pvalue:.3f}\n")
    print("Rata-rata jawaban per pernyataan (1-10):")
    print(pd.DataFrame({"Versi 1": butir1, "Versi 2": butir2}, index=range(1, 11)).to_string(), "\n")

    folder = Path(a.folder)
    folder.mkdir(exist_ok=True)
    pd.DataFrame({"SUS_v1": v1, "SUS_v2": v2, "selisih": selisih}).to_csv(folder / "skor_sus.csv",
                                                                         encoding="utf-8-sig")
    gambar(v1, v2, folder / "gambar_sus_per_responden.png")
    print(f"Tersimpan: {folder / 'skor_sus.csv'} dan {folder / 'gambar_sus_per_responden.png'}")


if __name__ == "__main__":
    main()
